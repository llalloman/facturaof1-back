# Diseño de automatización y cobros

## Comprobantes recibidos

Ruta actual: importación manual de XML o ZIP en `DocumentoRecibidoSRI`; clave de acceso única por empresa, XML original y conversión a CxP. El estado de autorización leído del XML no equivale a una consulta en vivo al SRI.

Ruta automatizable sin convenio SRI:

1. Cada empresa configura un buzón o alias exclusivo y autoriza a OF1 a procesar adjuntos de comprobantes. Se registra propietario, dirección, proveedor de correo, fecha de consentimiento y revocación.
2. El conector de correo o n8n recibe mensajes mediante API/IMAP autenticado. Guarda identificador de mensaje, remitente, destinatario, hash y nombre del adjunto en una cola; limita tamaño, tipo y cantidad. No acepta una dirección de destino enviada por el propio remitente como prueba de empresa: la asignación sale del buzón o alias configurado.
3. n8n llama un endpoint autenticado del backend con idempotency key basada en buzón, message-id y hash. El backend es la fuente de verdad: identifica empresa, analiza XML con límites, comprueba receptor, duplicado y estructura, y conserva procedencia. ZIP y XML nunca se procesan como instrucciones de automatización.
4. La bandeja muestra `recibido por correo`, `pendiente de revisión`, `conciliado`, `estado del XML` y, solo cuando se consulte el servicio correspondiente, `verificado con SRI` con fecha. Un XML de otro receptor o no autorizado no se convierte a CxP.
5. Reconciliación con orden, recepción, proveedor, nota de crédito y retención. Casos discrepantes requieren decisión humana. Alertas por correo rechazado, XML ausente, adjunto malicioso, duplicado y cola detenida.

El portal de comprobantes recibidos del SRI exige autenticación y CAPTCHA. Sin convenio o API oficial para descarga masiva no se implementa un robot de portal. Una alternativa futura es un proveedor autorizado con contrato, consentimiento del contribuyente y contrato de datos verificable; otra es ingestión de correo del emisor. No se pide al cliente su clave SRI en OF1.

## Consulta de identidad

El dígito verificador local solo detecta estructuras incorrectas. La existencia, nombre, estado tributario y vigencia requieren una consulta externa. El endpoint actual `consultar_ruc` usa una ruta del catastro SRI y debe tratar sus fallos como `sin verificar`, nunca como validación negativa definitiva. Servicio de Registro Civil: integración solo con convenio, requisitos de protección de datos y credenciales autorizadas. Guardar fuente, hora, respuesta mínima y propósito; no copiar datos innecesarios.

## Pago de planes

La suscripción y el `Pago` de `apps/suscripciones` son la fuente de derechos; `PagoOnline` puede registrar el movimiento financiero. El flujo propuesto:

1. Admin de empresa elige plan y proveedor. Backend crea intención única con empresa, plan, período, precio e impuestos congelados, USD, vencimiento e idempotency key; conserva la suscripción vigente.
2. Adaptador PayPhone o PagoPlux crea sesión en el proveedor y devuelve URL o configuración de checkout. La tarjeta se introduce únicamente en la página/SDK del proveedor.
3. Callback autenticado o consulta servidor a servidor confirma estado, transacción, monto, moneda y referencia. Una transacción se aplica una sola vez bajo bloqueo de base de datos. Retornos del navegador solo muestran estado, no otorgan acceso.
4. Al aprobar, registrar `Pago` y `PagoOnline`, activar nuevo período, cerrar el anterior y emitir recibo/comprobante aplicable. Fallo o expiración mantiene el plan anterior. Reverso o devolución abre revisión y ajusta derechos según política explícita.
5. Historial de cobros y facturas para cliente; conciliación diaria con reportes de pasarela y tesorería.

Se puede reutilizar el adaptador PayPhone de firmas y el modelo `PagoOnline`. `registrar_pago_suscripcion_aprobado` ya existe, pero no tiene caller y no sustituye la verificación de pasarela. El código local no contiene integración PagoPlux ni su contrato; implementarla requiere documentación, entorno de prueba, secretos en gestor seguro y pruebas de callbacks reales. No activar checkout de PagoPlux por inferencia de endpoints.

### Contrato PagoPlux revisado

Los tres PDF locales más recientes de `Downloads` describen dos piezas: el botón Paybox React (script separado para sandbox y producción, configuración de monto, correo del comercio y callback `onAuthorize`) y un webhook REST `POST` con Basic Auth basado en ID cliente y clave secreta del comercio. La especificación adicional del usuario muestra `amount`, `id_transaccion`, `state`, `token` y `extras` en el webhook. `extras` podría transportar el ID opaco de la intención OF1; una guía pública de Paybox 4.5 menciona `PayboxExtras`, pero el PDF React 1.2 entregado no lo documenta. Confirmar con PagoPlux y en sandbox que el valor configurado en el botón llega intacto al webhook y que existe consulta de transacción servidor a servidor antes de otorgar el plan. El manual pide consultar al asesor por las API disponibles. La respuesta de JavaScript y el importe/identificación del webhook no bastan para conceder un plan sin esa comprobación. El `apikey` y `secret` se colocarán en variables de entorno del backend, nunca en el repositorio ni en la UI.

Los buzones por empresa ya existen según el usuario y usan varios proveedores. La primera fase del conector debe inventariar proveedor, método de acceso delegado, dirección y propietario por buzón; adaptar Gmail/Microsoft 365/IMAP al mismo contrato de ingreso y probar con un buzón aislado y XML ficticios antes de conectar mensajes reales.

## Pruebas de aceptación antes de despliegue

- XML válido, duplicado, otro receptor, no autorizado, ZIP grande, XML malformado, dos mensajes con el mismo adjunto y revocación del buzón.
- Cédula con y sin dígito válido, RUC natural y de sociedad, caída del servicio SRI/Registro Civil y actualización de datos históricos.
- Checkout aprobado, pendiente, fallido, duplicado, monto alterado, callback tardío, devolución, dos compras simultáneas y usuario de otra empresa.
- UI en móvil y escritorio, teclado, estados vacíos, fallos y recuperación.
