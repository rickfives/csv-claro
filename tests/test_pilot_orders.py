import io
import json
import secrets

import pytest
from openpyxl import load_workbook

from csv_claro.pilot import InvalidCSV, PilotOrders, TTL_SECONDS, fake_notice, local_signature

RAW = b"codigo;descripcion;precio\n00042;Cable trenzado;1.250,50\n"

@pytest.fixture
def setup_order(tmp_path):
    key = secrets.token_bytes(32)
    path = tmp_path / "demo.sqlite"
    service = PilotOrders(path, key)
    return service, key, path

def test_invalid_csv_does_not_create_order(setup_order):
    service, _, _ = setup_order
    with pytest.raises(InvalidCSV) as exc:
        service.prepare(b"wrong")
    assert not exc.value.report["valido"]
    with service.db() as c:
        assert c.execute("SELECT COUNT(*) FROM demo_orders").fetchone()[0] == 0

def test_delivers_after_confirmation_and_replays_safe(setup_order):
    service, key, path = setup_order
    order = service.prepare(RAW)
    assert service.download(order.id, order.token) is None
    data = fake_notice(order)
    signed = local_signature(data, key)
    restored = PilotOrders(path, key)
    assert restored.apply_demo_notice(data, signed) == "entregado"
    assert restored.apply_demo_notice(data, signed) == "duplicado"
    assert restored.download(order.id, secrets.token_urlsafe(32)) is None
    out = restored.download(order.id, order.token)
    assert load_workbook(io.BytesIO(out)).active["A2"].value == "00042"
    assert restored.apply_demo_notice(fake_notice(order), "f" * 64) == "firma_no_valida"

@pytest.mark.parametrize("field,value", [
    ("amount", {"value": "0.01", "currency_code": "EUR"}),
    ("amount", {"value": "9.00", "currency_code": "USD"}),
    ("payee", {"merchant_id": "DEMO-ANOTHER"}),
])
def test_wrong_amount_currency_or_recipient_does_not_release(setup_order, field, value):
    service, key, _ = setup_order
    order = service.prepare(RAW)
    body = json.loads(fake_notice(order))
    body["resource"][field] = value
    data = json.dumps(body).encode()
    assert service.apply_demo_notice(data, local_signature(data, key)) == "no_coincide"
    assert service.download(order.id, order.token) is None

def test_pending_and_reused_capture_are_not_delivered(setup_order):
    service, key, _ = setup_order
    order = service.prepare(RAW)
    second = service.prepare(RAW)
    data = fake_notice(order, event_type="PAYMENT.CAPTURE.PENDING")
    assert service.apply_demo_notice(data, local_signature(data, key)) == "ignorado"
    data = fake_notice(order)
    assert service.apply_demo_notice(data, local_signature(data, key)) == "entregado"
    payload = json.loads(data)
    payload["resource"]["supplementary_data"]["related_ids"]["order_id"] = second.id
    data = json.dumps(payload).encode()
    assert service.apply_demo_notice(data, local_signature(data, key)) == "captura_en_conflicto"
    assert service.download(second.id, second.token) is None

def test_expired_delivery_removed(tmp_path):
    now = [1000]
    key = secrets.token_bytes(32)
    service = PilotOrders(tmp_path / "demo.sqlite", key, now=lambda: now[0])
    order = service.prepare(RAW)
    event = fake_notice(order)
    assert service.apply_demo_notice(event, local_signature(event, key)) == "entregado"
    now[0] += TTL_SECONDS
    assert service.download(order.id, order.token) is None
    assert service.expire_files() == 1
    assert service.expire_files() == 0
