"""Perfil de importación proveedores-v1 y exportación XLSX determinista."""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Final

from openpyxl import Workbook

MAX_BYTES: Final = 1_048_576
MAX_ROWS: Final = 5_000
MAX_ERRORS: Final = 100
COLUMNS: Final = ("codigo", "descripcion", "precio_eur")
DELIMITERS: Final = {"punto_y_coma": ";", "coma": ",", "tabulador": "\t"}
ENCODINGS: Final = {"utf8": "utf-8-sig", "cp1252": "cp1252"}
ALIASES: Final = {
    "codigo": "codigo", "sku": "codigo",
    "descripcion": "descripcion", "producto": "descripcion",
    "precio": "precio_eur", "precio_eur": "precio_eur",
}
PRICE = re.compile(r"(?:[0-9]{1,9}|[0-9]{1,3}(?:\.[0-9]{3}){1,2})(?:,[0-9]{1,2})?")
FORBIDDEN = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F\uFFFE\uFFFF]")

@dataclass(frozen=True)
class Problem:
    row: int | None
    column: str | None
    code: str
    message: str

@dataclass(frozen=True)
class Entry:
    code: str
    description: str
    price: Decimal

@dataclass
class Report:
    rows: int
    records: list[Entry]
    issues: list[Problem]
    truncated: bool = False

    @property
    def valid(self) -> bool:
        return not self.issues and not self.truncated

    def summary(self) -> dict:
        return {
            "perfil": "proveedores-v1",
            "valido": self.valid,
            "filas": self.rows,
            "filas_validas": len(self.records),
            "errores": [asdict(issue) for issue in self.issues],
            "limite_de_errores": self.truncated,
        }

def failure(row: int | None, code: str, message: str) -> Report:
    return Report(0, [], [Problem(row, None, code, message)])

def header_key(text: str) -> str:
    key = unicodedata.normalize("NFKD", text.strip().casefold())
    key = "".join(c for c in key if not unicodedata.combining(c))
    return re.sub(r"\s+", "_", key)

def price_from_es(text: str) -> Decimal | None:
    candidate = re.sub(r"\s*(?:€|EUR)$", "", text.strip(), flags=re.IGNORECASE).strip()
    if not PRICE.fullmatch(candidate):
        return None
    return Decimal(candidate.replace(".", "").replace(",", ".")).quantize(Decimal("0.01"))

def inspect(raw: bytes, *, delimiter: str = "punto_y_coma", encoding: str = "utf8") -> Report:
    if delimiter not in DELIMITERS or encoding not in ENCODINGS:
        raise ValueError("Configuración de entrada no válida.")
    if len(raw) > MAX_BYTES:
        return failure(None, "archivo_grande", "Máximo: 1 MiB por archivo.")
    try:
        decoded = raw.decode(ENCODINGS[encoding])
    except UnicodeDecodeError:
        return failure(None, "codificacion", "No se puede leer con esa codificación.")
    # No se cambia el límite global de csv: la API puede atender varias peticiones.
    reader = csv.reader(io.StringIO(decoded, newline=""), delimiter=DELIMITERS[delimiter], strict=True)
    records: list[Entry] = []
    issues: list[Problem] = []
    seen: set[str] = set()
    rows = 0

    def add(row: int, column: str | None, code: str, message: str) -> None:
        if len(issues) < MAX_ERRORS:
            issues.append(Problem(row, column, code, message))

    try:
        original = next(reader, [])
        cols = [ALIASES.get(header_key(value)) for value in original]
        if len(cols) != len(COLUMNS) or set(cols) != set(COLUMNS):
            return failure(1, "cabecera", "Se esperan tres columnas únicas: codigo, descripcion y precio_eur.")
        for values in reader:
            if not values or all(not value.strip() for value in values):
                continue
            rows += 1
            if rows > MAX_ROWS:
                add(reader.line_num, None, "demasiadas_filas", "Máximo: 5.000 filas de datos.")
                return Report(rows, records, issues, True)
            if len(values) != len(COLUMNS):
                add(reader.line_num, None, "columnas", "La fila no contiene tres celdas.")
            else:
                code, description, amount = (values[cols.index(c)].strip() for c in COLUMNS)
                valid_code = bool(code and len(code) <= 100 and not re.search(r"[\r\n\t]", code) and not FORBIDDEN.search(code))
                valid_description = bool(description and len(description) <= 500 and not FORBIDDEN.search(description))
                price = price_from_es(amount)
                duplicate_key = unicodedata.normalize("NFKC", code).casefold()
                duplicate = valid_code and duplicate_key in seen
                if valid_code:
                    seen.add(duplicate_key)
                if not valid_code:
                    add(reader.line_num, "codigo", "codigo_invalido", "Código ausente o no válido (máximo 100 caracteres).")
                elif duplicate:
                    add(reader.line_num, "codigo", "duplicado", "Ese código ya aparece en una fila anterior.")
                if not valid_description:
                    add(reader.line_num, "descripcion", "descripcion_invalida", "Descripción ausente o no válida (máximo 500 caracteres).")
                if price is None:
                    add(reader.line_num, "precio_eur", "precio_invalido", "Usa un importe en euros no negativo, como 1.250,50.")
                if valid_code and not duplicate and valid_description and price is not None:
                    records.append(Entry(code, description, price))
            if len(issues) >= MAX_ERRORS:
                return Report(rows, records, issues, True)
    except csv.Error:
        add(max(1, reader.line_num), None, "sintaxis_csv", "El CSV no se puede analizar: revisa las comillas y el tamaño de las celdas.")

    if rows == 0 and not issues:
        add(1, None, "sin_datos", "El fichero no contiene filas de datos.")
    return Report(rows, records, issues)

def export_xlsx(report: Report) -> bytes:
    if not report.valid:
        raise ValueError("Corrige el CSV antes de exportar.")
    book = Workbook()
    sheet = book.active
    sheet.title = "Proveedores"
    sheet.append(COLUMNS)
    for i, record in enumerate(report.records, start=2):
        for j, value in ((1, record.code), (2, record.description)):
            cell = sheet.cell(i, j, value)
            # Incluso si empieza por =, +, - o @, se guarda como texto literal.
            cell.data_type = "s"
            cell.number_format = "@"
        sheet.cell(i, 3, record.price).number_format = '#,##0.00 "€"'
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for letter, width in (("A", 22), ("B", 48), ("C", 18)):
        sheet.column_dimensions[letter].width = width
    buffer = io.BytesIO()
    book.save(buffer)
    book.close()
    return buffer.getvalue()
