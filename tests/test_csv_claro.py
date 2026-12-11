import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from csv_claro.api import app
from csv_claro.cli import main
from csv_claro.core import MAX_BYTES, MAX_ROWS, export_xlsx, inspect

BASE = Path(__file__).resolve().parents[1]
HEADER = "codigo;descripcion;precio\n"
CSV = {"content-type": "text/csv"}

def sample(text: str) -> bytes:
    return (HEADER + text).encode("utf-8")

def codes(report):
    return [i.code for i in report.issues]

def test_official_demo_exports_real_workbook():
    report = inspect((BASE / "ejemplos/proveedores.csv").read_bytes())
    assert report.valid and report.rows == 3
    with io.BytesIO(export_xlsx(report)) as f:
        sheet = load_workbook(f).active
        assert sheet["A2"].value == "00042" and sheet["A2"].data_type == "s"
        assert sheet["C2"].value == 1250.5 and sheet["C2"].data_type == "n"
        assert sheet["A3"].value == "00007"

def test_literal_formula_is_not_executed():
    report = inspect(sample('=2+2;"=HYPERLINK(""https://example.test"")";1\n'))
    assert report.valid
    sheet = load_workbook(io.BytesIO(export_xlsx(report))).active
    assert sheet["A2"].value == "=2+2" and sheet["A2"].data_type == "s"
    assert sheet["B2"].value.startswith("=") and sheet["B2"].data_type == "s"

def test_duplicate_checks_case_and_keeps_distinct_zeros():
    report = inspect(sample("ABC;uno;1\nabc;dos;1\n0001;tres;1\n1;cuatro;1\n"))
    assert codes(report) == ["duplicado"] and len(report.records) == 3
    assert report.issues[0].row == 3
    with pytest.raises(ValueError):
        export_xlsx(report)

@pytest.mark.parametrize("price", ["12.50", "-10,50", "1.25,99", "USD 22", "1,234", "NaN", "1e2"])
def test_ambiguous_or_out_of_scope_prices_are_rejected(price):
    assert codes(inspect(sample(f"0001;tornillo;{price}\n"))) == ["precio_invalido"]

def test_comma_delimiter_and_bom():
    report = inspect('SKU,producto,precio\n0005,Taza,"20,40"\n'.encode("utf-8-sig"), delimiter="coma")
    assert report.valid and str(report.records[0].price) == "20.40"

def test_cp1252_must_be_explicit():
    data = (HEADER + "0005;Lápiz;10 €\n").encode("cp1252")
    assert codes(inspect(data)) == ["codificacion"]
    assert inspect(data, encoding="cp1252").valid

def test_missing_extra_duplicate_headers_and_empty():
    for hdr in ("codigo;descripcion\n", "codigo;descripcion;precio;extra\n", "codigo;sku;precio\n"):
        assert codes(inspect(hdr.encode())) == ["cabecera"]
    assert codes(inspect(HEADER.encode())) == ["sin_datos"]

def test_malformed_csv_and_row_width():
    assert codes(inspect(sample('001;"incompleto;1\n'))) == ["sintaxis_csv"]
    assert codes(inspect(sample("001;1\n"))) == ["columnas"]

def test_newlines_in_description_and_physical_row_number():
    report = inspect(sample('1;"varias\nlíneas";1\n1;otra;1\n'))
    assert codes(report) == ["duplicado"] and report.issues[0].row == 4

def test_csv_limits():
    assert codes(inspect(b"x" * (MAX_BYTES + 1))) == ["archivo_grande"]
    many = sample("".join(f"{i};etiqueta;1\n" for i in range(MAX_ROWS + 1)))
    assert codes(inspect(many)) == ["demasiadas_filas"]

def test_invalid_fields_and_error_limit():
    report = inspect(sample(";vacía;incorrecto\n" * 100))
    assert not report.valid and report.truncated and len(report.issues) == 100

def test_cli_does_not_overwrite(tmp_path):
    infile, outfile = tmp_path / "input.csv", tmp_path / "out.xlsx"
    infile.write_bytes(sample("001;tornillo;2\n"))
    assert main(["convertir", str(infile), "-o", str(outfile)]) == 0
    original = outfile.read_bytes()
    assert main(["convertir", str(infile), "-o", str(outfile)]) == 1
    assert outfile.read_bytes() == original
    infile.write_bytes(sample("001;bad;NAN\n"))
    assert main(["validar", str(infile)]) == 2

def test_api_health_and_xlsx():
    with TestClient(app) as c:
        assert c.get("/health").json() == {"ok": True}
        raw = sample("007;tornillo;2,30\n")
        report = c.post("/v1/validate", headers=CSV, content=raw)
        assert report.status_code == 200 and report.json()["valido"]
        xlsx = c.post("/v1/xlsx", headers=CSV, content=raw)
        assert xlsx.status_code == 200 and xlsx.headers["cache-control"] == "no-store"
        assert xlsx.headers["content-disposition"].endswith('"proveedores.xlsx"')
        assert load_workbook(io.BytesIO(xlsx.content)).active["A2"].value == "007"

def test_api_invalid_and_no_raw_echo():
    with TestClient(app) as c:
        raw = sample("007;Un dato que no debe salir;incorrecto\n")
        report = c.post("/v1/validate", headers=CSV, content=raw)
        assert report.status_code == 200 and not report.json()["valido"]
        xlsx = c.post("/v1/xlsx", headers=CSV, content=raw)
        assert xlsx.status_code == 422 and "Un dato" not in xlsx.text
        assert c.post("/v1/validate", content=raw).status_code == 415
        assert c.post("/v1/validate", headers=CSV, content=b"x" * (MAX_BYTES + 1)).status_code == 413
        assert c.post("/v1/validate", headers=CSV, content=iter([b"x" * MAX_BYTES, b"x"])).status_code == 413

def test_api_docs_require_csv_and_query_is_validated():
    with TestClient(app) as c:
        docs = c.get("/openapi.json").json()
        assert "text/csv" in docs["paths"]["/v1/validate"]["post"]["requestBody"]["content"]
        assert c.post("/v1/validate?delimiter=pipe", headers=CSV, content=sample("007;x;2\n")).status_code == 422
