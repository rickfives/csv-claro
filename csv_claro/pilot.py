"""Ensayo local de pedido y entrega. No integra PayPal ni cobra dinero."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from .core import export_xlsx, inspect

PRICE_CENTS = 900
CURRENCY = "EUR"
MERCHANT = "SANDBOX-DEMO-ONLY"
TTL_SECONDS = 24 * 60 * 60
MAX_EVENT = 32_768
ID = re.compile(r"[A-Za-z0-9_-]{9,100}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
AMOUNT = re.compile(r"[0-9]{1,6}\.[0-9]{2}")

class InvalidCSV(ValueError):
    def __init__(self, report: dict):
        super().__init__("El CSV no pasó la revisión antes del cobro.")
        self.report = report

@dataclass(frozen=True)
class Order:
    id: str
    token: str

def digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()

def local_signature(payload: bytes, key: bytes) -> str:
    """Firma ficticia que solo se usa en este ensayo; no es una firma PayPal."""
    return hmac.digest(key, payload, "sha256").hex()

class PilotOrders:
    """Pedidos persistentes para el ensayo, aislados de cualquier pasarela real."""

    def __init__(self, path: Path, key: bytes, *, now: Callable[[], float] = time.time):
        if len(key) < 32:
            raise ValueError("Se necesita una clave de ensayo aleatoria.")
        self.path, self.key, self.now = path, key, now
        with self.db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS demo_orders (
                id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, expires_at INTEGER NOT NULL,
                cents INTEGER NOT NULL, currency TEXT NOT NULL, merchant TEXT NOT NULL,
                capture TEXT UNIQUE, workbook BLOB
            )""")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=5)
        try:
            c.execute("PRAGMA secure_delete=ON")
            with c:
                yield c
        finally:
            c.close()

    def prepare(self, csv: bytes) -> Order:
        report = inspect(csv)
        if not report.valid:
            raise InvalidCSV(report.summary())
        workbook = export_xlsx(report)
        order = Order("DEMO-" + secrets.token_hex(16), secrets.token_urlsafe(32))
        with self.db() as c:
            c.execute("""
                INSERT INTO demo_orders
                    (id, token_hash, expires_at, cents, currency, merchant, workbook)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (order.id, digest(order.token), int(self.now()) + TTL_SECONDS,
                  PRICE_CENTS, CURRENCY, MERCHANT, workbook))
        return order

    def apply_demo_notice(self, payload: bytes, signature: str) -> str:
        # Validación previa a la lectura JSON. Nunca conectar este camino a producción.
        if len(payload) > MAX_EVENT or not isinstance(signature, str) or not re.fullmatch(r"[a-f0-9]{64}", signature):
            return "firma_no_valida"
        if not hmac.compare_digest(local_signature(payload, self.key), signature):
            return "firma_no_valida"
        try:
            notice = json.loads(payload)
            if not isinstance(notice, dict):
                return "aviso_no_valido"
            if notice.get("event_type") != "PAYMENT.CAPTURE.COMPLETED":
                return "ignorado"
            resource = notice["resource"]
            if resource["status"] != "COMPLETED" or resource["final_capture"] is not True:
                return "ignorado"
            order_id = resource["supplementary_data"]["related_ids"]["order_id"]
            capture = resource["id"]
            amount = resource["amount"]["value"]
            currency = resource["amount"]["currency_code"]
            merchant = resource["payee"]["merchant_id"]
            if (not ID.fullmatch(order_id) or not order_id.startswith("DEMO-")
                    or not ID.fullmatch(capture) or not capture.startswith("DEMO-")
                    or not AMOUNT.fullmatch(amount)):
                return "aviso_no_valido"
            cents = int(Decimal(amount) * 100)
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, RecursionError):
            return "aviso_no_valido"

        now = int(self.now())
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT expires_at, cents, currency, merchant, capture FROM demo_orders WHERE id=?",
                (order_id,),
            ).fetchone()
            if row is None:
                return "pedido_desconocido"
            expiry, expected_amount, expected_currency, expected_merchant, prior = row
            if expiry <= now:
                return "caducado"
            if (cents, currency, merchant) != (expected_amount, expected_currency, expected_merchant):
                return "no_coincide"
            if prior is not None:
                return "duplicado" if prior == capture else "captura_en_conflicto"
            found = c.execute("SELECT id FROM demo_orders WHERE capture=?", (capture,)).fetchone()
            if found:
                return "captura_en_conflicto"
            c.execute("UPDATE demo_orders SET capture=? WHERE id=?", (capture, order_id))
            return "entregado"

    def download(self, order_id: str, token: str) -> bytes | None:
        if not ID.fullmatch(order_id) or not TOKEN.fullmatch(token):
            return None
        with self.db() as c:
            row = c.execute(
                "SELECT token_hash, expires_at, capture, workbook FROM demo_orders WHERE id=?",
                (order_id,),
            ).fetchone()
            if row is None or not hmac.compare_digest(digest(token), row[0]):
                return None
            if row[1] <= int(self.now()) or row[2] is None:
                return None
            return row[3]

    def expire_files(self) -> int:
        with self.db() as c:
            return c.execute(
                "UPDATE demo_orders SET workbook=NULL WHERE expires_at<=? AND workbook IS NOT NULL",
                (int(self.now()),),
            ).rowcount

def fake_notice(order: Order, **overrides) -> bytes:
    """Genera un aviso inventado con la forma de una captura de sandbox."""
    notice = {
        "event_type": "PAYMENT.CAPTURE.COMPLETED",
        "resource": {
            "id": "DEMO-" + secrets.token_hex(16),
            "status": "COMPLETED",
            "final_capture": True,
            "amount": {"value": "9.00", "currency_code": CURRENCY},
            "payee": {"merchant_id": MERCHANT},
            "supplementary_data": {"related_ids": {"order_id": order.id}},
        },
    }
    notice.update(overrides)
    return json.dumps(notice, separators=(",", ":"), ensure_ascii=True).encode("ascii")

def main() -> None:
    sample = b"codigo;descripcion;precio\n00042;Cable trenzado;1.250,50\n"
    key = secrets.token_bytes(32)
    with TemporaryDirectory(prefix="csv-claro-ensayo-") as directory:
        path = Path(directory) / "demo.sqlite"
        pending = PilotOrders(path, key)
        order = pending.prepare(sample)
        if pending.download(order.id, order.token) is not None:
            raise RuntimeError("El archivo se abrió antes de la confirmación.")
        event = fake_notice(order)
        signature = local_signature(event, key)
        # Otro proceso podría recuperar la orden de la misma base sin mantener la sesión viva.
        resumed = PilotOrders(path, key)
        if resumed.apply_demo_notice(event, signature) != "entregado":
            raise RuntimeError("La confirmación ficticia no habilitó el archivo.")
        if resumed.apply_demo_notice(event, signature) != "duplicado":
            raise RuntimeError("El aviso repetido no se reconoció como duplicado.")
        if resumed.download(order.id, order.token) is None:
            raise RuntimeError("El Excel no está disponible tras confirmar el pago ficticio.")
        print("Ensayo correcto: CSV validado, pago ficticio confirmado y Excel disponible sin duplicar el pedido.")
        print("Sin llamadas de red, cuentas de pago ni dinero real.")

if __name__ == "__main__":
    main()
