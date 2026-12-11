# Cobro y entrega: prueba local

El repositorio **no cobra**, no tiene cuentas de cliente, no recibe webhooks públicos y no se debe exponer a Internet tal como está. El importe de 9,00 € es ficticio, no un precio publicado. El ensayo no usa PayPal Sandbox ni crea transacciones de ningún tipo.

Después de instalar el proyecto, ejecuta:

```sh
python -m csv_claro.pilot
```

El ensayo valida un CSV inventado antes de crear el pedido, guarda el Excel generado sin entregar, simula una confirmación firmada y permite descargarlo solo con el token del pedido. Comprueba que el mismo aviso no desbloquea la entrega dos veces. Las pruebas también cubren importes/monedas/comerciantes incorrectos, avisos pendientes, repetición entre pedidos y caducidad. La base temporal se borra al salir de la demostración. No se guarda el CSV original ni se necesita correo electrónico para este ensayo.

## Qué haría falta para una venta real

1. **Cuenta y entorno de prueba.** Crear una aplicación de prueba de PayPal, verificar el comprador y la cuenta comercial del vendedor y probar una captura real de **sandbox**. Guardar credenciales en variables secretas del servicio, no en el repositorio ni en el chat. No conectar al entorno real sin decisión expresa.
2. **Pedido y pasarela.** Una web HTTPS acepta un CSV con límites de tamaño y cuota. Valida y genera el Excel antes de emitir un pedido de [PayPal Orders](https://developer.paypal.com/api/orders/v2). Confirmar el pago en servidor, no desde la página de retorno. Verificar la firma [con PayPal](https://developer.paypal.com/api/webhooks/v1), y comprobar estado final, importe, moneda, destinatario y relación de la captura con el pedido. La firma de la demo no se reutiliza. Deduplicar por identificador de captura.
3. **Entrega y excepciones.** Dar al comprador un acceso privado y temporal al resultado. Programar eliminación de archivos con una política visible. Registrar solo estados operativos; nunca volcar archivos, tokens ni datos de pago en los logs. Dejar los fallos de entrega, los reembolsos y los contracargos para revisión, sin bloquear los pedidos normales.
4. **Dónde se ejecuta.** No abrir puertos en el PC personal. Si se usa para transformar archivos, el PC recogería trabajos con una conexión saliente y la web mostraría el estado de cola. Para esta transformación ligera hay una alternativa más fiable: hacerla en un servidor aislado sin depender del PC. En cualquier opción, decidir previamente dónde residen los datos, qué se retiene y qué se ofrece a los clientes.

Antes de aceptar documentos de terceros: controlar acceso y cuota, revisar políticas de conservación y borrado, probar pagos y fallos en sandbox y acordar precio y soporte. Hoy no hay alojamiento comercial, usuarios, credenciales ni cobros.
