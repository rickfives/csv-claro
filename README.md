# CSV Claro

Convierte el CSV de un proveedor en un Excel limpio **sin que se pierdan los ceros iniciales del código**. Revisa antes las columnas, los duplicados y los importes españoles (por ejemplo, `1.250,50`).

**Versión 0.1.0:** un único perfil de lista de proveedores en euros. No procesa facturas ni lleva contabilidad. No requiere IA, claves, registro ni pagos.

**[Demo gratis en el navegador](https://csv-claro.nihongodakeno.chatgpt.site)**: prueba un ejemplo o convierte tu CSV sin subirlo ni instalar nada.

**[Pedir acceso al piloto de la API alojada](https://github.com/rickfives/csv-claro/issues/new?template=piloto-api.yml)**: caso de uso y disposición a pagar, sin cobro ni compromiso. No compartas datos privados en la solicitud pública.

## Probarlo

Requiere Python 3.11 o posterior. Descarga o clona este repositorio y ejecuta estos comandos desde su carpeta:

```sh
python -m pip install -e .
csv-claro validar ejemplos/proveedores.csv
csv-claro convertir ejemplos/proveedores.csv -o proveedores.xlsx
```

Si el comando no está en el PATH, usa `python -m csv_claro.cli` en lugar de `csv-claro`. `ejemplos/errores.csv` es un ejemplo ficticio con un código duplicado y un importe que no sigue el formato español.

## Formato aceptado

| Columna | Qué admite |
| --- | --- |
| `codigo` | Código de hasta 100 caracteres. Conserva ceros y mayúsculas; comprueba duplicados sin distinguir mayúsculas. También acepta la cabecera `SKU`. |
| `descripcion` | Descripción de hasta 500 caracteres. Se exporta como texto, nunca como fórmula. También acepta `producto`. |
| `precio_eur` | Importe no negativo en euros, como `1250`, `1250,50` o `1.250,50 €`. También acepta la cabecera `precio`. |

Por defecto espera UTF-8 (con o sin BOM) y punto y coma. Usa `--delimitador coma` o `--delimitador tabulador` cuando el fichero lo requiera, y `--codificacion cp1252` para algunos CSV antiguos de Windows. Si el separador es la coma, pon entre comillas los importes que contienen comas. No se admiten columnas extra. Las filas vacías se ignoran.

Límites: 1 MiB, 5.000 filas de datos y hasta 100 avisos. Los errores incluyen la línea física del CSV (la última de la celda si ocupa varias), la columna y el motivo, sin copiar el contenido privado de la celda. La exportación es íntegra o no se genera; no sobrescribe un fichero existente.

## API local

```sh
python -m pip install -e ".[api]"
python -m uvicorn csv_claro.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Abre <http://127.0.0.1:8000/docs> para probar la API, o envía el CSV como cuerpo de la petición (no como formulario multipart):

```sh
curl -H "Content-Type: text/csv" --data-binary @ejemplos/proveedores.csv http://127.0.0.1:8000/v1/validate
curl --fail -H "Content-Type: text/csv" --data-binary @ejemplos/proveedores.csv http://127.0.0.1:8000/v1/xlsx --output proveedores.xlsx
```

En PowerShell usa `curl.exe`; si tu versión interpreta mal el símbolo arroba, escribe `"@ejemplos/proveedores.csv"`. En ambos endpoints puedes añadir `?delimiter=coma&encoding=cp1252` si procede.

- `GET /health`: comprueba si responde.
- `POST /v1/validate`: JSON con el resultado, incluso para un CSV no válido.
- `POST /v1/xlsx`: Excel si el CSV pasa las comprobaciones; si no, HTTP 422 con los motivos. Entradas que superan 1 MiB reciben HTTP 413.
- CLI: salida 0 si todo va bien, 2 si el CSV no es válido y 1 si falla la lectura o escritura.

## Validación también en GitHub Actions

Para datos de prueba o no sensibles en tu propio repositorio, añade este paso después de descargar el código e instalar CSV Claro:

```yaml
- name: Validar el CSV de ejemplo
  run: python -m csv_claro.cli validar ejemplos/proveedores.csv
```

No subas listados sensibles a GitHub para probar el programa. Usa la CLI en tu ordenador. El servidor de demostración **no incluye autenticación** y no se debe exponer a Internet. Revisa el Excel antes de importarlo a un sistema de gestión.

## Pruebas y licencia

```sh
python -m pip install -e ".[api,test]"
python -m pytest -q
```

Código bajo la licencia [MIT](LICENSE). CSV Claro no integra ningún proveedor de pago ni aloja archivos.

## Ensayo de entrega automática

Ejecuta `python -m csv_claro.pilot` para probar un pedido ficticio de principio a fin, sin conexión ni dinero. El [estado del ensayo y los pasos para PayPal](docs/entrega.md) explican qué falta antes de aceptar pedidos reales.
