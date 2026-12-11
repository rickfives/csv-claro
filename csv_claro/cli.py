"""Usa el mismo validador que la API, sin arrancar ningún servidor."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import DELIMITERS, ENCODINGS, MAX_BYTES, export_xlsx, inspect

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="csv-claro")
    parser.add_argument("accion", choices=("validar", "convertir"))
    parser.add_argument("entrada", type=Path)
    parser.add_argument("-o", "--salida", type=Path)
    parser.add_argument("--delimitador", choices=DELIMITERS, default="punto_y_coma")
    parser.add_argument("--codificacion", choices=ENCODINGS, default="utf8")
    args = parser.parse_args(argv)
    if args.accion == "convertir" and (args.salida is None or args.salida.suffix.lower() != ".xlsx"):
        parser.error("Para convertir, indica una salida .xlsx con -o.")
    try:
        with args.entrada.open("rb") as f:
            report = inspect(f.read(MAX_BYTES + 1), delimiter=args.delimitador, encoding=args.codificacion)
        if args.accion == "validar" or not report.valid:
            print(json.dumps(report.summary(), ensure_ascii=True, indent=2))
            return 0 if report.valid else 2
        contents = export_xlsx(report)
        with args.salida.open("xb") as f:
            f.write(contents)
        print(f"Excel creado: {len(report.records)} filas.")
        return 0
    except FileExistsError:
        print("La salida ya existe; no se ha sobrescrito.", file=sys.stderr)
        return 1
    except OSError:
        print("No se pudo leer o escribir el archivo. Revisa la ruta y los permisos.", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
