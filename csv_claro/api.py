"""HTTP API local. No incluye cuentas, autenticación ni cobro."""
from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from .core import MAX_BYTES, export_xlsx, inspect

Delimiter = Literal["punto_y_coma", "coma", "tabulador"]
Encoding = Literal["utf8", "cp1252"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
INPUT_TYPES = {"text/csv", "text/tab-separated-values"}
CSV_BODY = {"requestBody": {"required": True, "content": {
    "text/csv": {"schema": {"type": "string", "format": "binary"}},
    "text/tab-separated-values": {"schema": {"type": "string", "format": "binary"}},
}}}

app = FastAPI(title="CSV Claro", version="0.1.0")

@app.middleware("http")
async def no_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response

async def read_csv(request: Request) -> bytes | Response:
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media not in INPUT_TYPES:
        return JSONResponse({"error": "tipo_no_soportado"}, status_code=415)
    length = request.headers.get("content-length")
    if length is not None:
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            return JSONResponse({"error": "longitud_invalida"}, status_code=400)
        if int(length) > MAX_BYTES:
            return JSONResponse({"error": "archivo_grande"}, status_code=413)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            return JSONResponse({"error": "archivo_grande"}, status_code=413)
        data.extend(chunk)
    return bytes(data)

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/v1/validate", openapi_extra=CSV_BODY)
async def validate(request: Request, delimiter: Delimiter = "punto_y_coma", encoding: Encoding = "utf8"):
    data = await read_csv(request)
    if isinstance(data, Response):
        return data
    report = await run_in_threadpool(inspect, data, delimiter=delimiter, encoding=encoding)
    return report.summary()

@app.post("/v1/xlsx", openapi_extra=CSV_BODY, responses={
    200: {"content": {XLSX: {"schema": {"type": "string", "format": "binary"}}}},
    422: {"description": "El CSV contiene errores y no se genera un Excel parcial."},
})
async def xlsx(request: Request, delimiter: Delimiter = "punto_y_coma", encoding: Encoding = "utf8"):
    data = await read_csv(request)
    if isinstance(data, Response):
        return data
    report = await run_in_threadpool(inspect, data, delimiter=delimiter, encoding=encoding)
    if not report.valid:
        return JSONResponse(report.summary(), status_code=422)
    contents = await run_in_threadpool(export_xlsx, report)
    return Response(content=contents, media_type=XLSX, headers={
        "Content-Disposition": 'attachment; filename="proveedores.xlsx"',
        "X-Content-Type-Options": "nosniff",
    })
