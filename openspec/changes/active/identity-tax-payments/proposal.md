# Identidad, documentos recibidos y cobro de planes

## Problema

Clientes y proveedores aceptan cédulas/RUC por longitud sin verificar el dígito de cédulas ecuatorianas. Suscripciones permiten activar un plan de pago desde la interfaz del cliente y renovar por tiempo sin una confirmación de cobro. El importador de XML/ZIP recibido existe, pero no hay descarga automática autenticada del SRI ni un contrato de PagoPlux en este repositorio.

## Resultado objetivo

- Validación local de formato y módulo 10 para cédula; RUC natural validado por su cédula base. No rechazar RUC de sociedades por el algoritmo histórico módulo 11, ya que SRI advierte que no hay algoritmo general vigente para todos ellos.
- Consulta oficial de datos de identidad y RUC únicamente mediante servicio habilitado, convenio, credenciales y base jurídica correspondiente.
- Documentos recibidos obtenidos por importación XML/ZIP o integración oficial contratada, con trazabilidad y conciliación; no automatizar CAPTCHA ni almacenar claves del SRI del cliente.
- Cambio y renovación de planes pagados únicamente tras confirmación del proveedor, idempotente y verificable. PagoPlux y PayPhone como adaptadores de pago; tarjeta capturada por el proveedor, no por OF1.

## Mitigación inmediata autorizada por el objetivo del usuario

Cerrar el cambio gratuito de plan de pago y la renovación sin pago. Mantener la gestión y visualización de planes, y explicar cuándo un pago está pendiente. Añadir validación local de cédulas/RUC naturales en entradas nuevas. Las integraciones externas se habilitarán tras disponer de especificación oficial de API, credenciales de pruebas y entorno aislado.

## Referencias

- INEC, módulo 10 para cédula: https://www.ecuadorencifras.gob.ec/documentos/web-inec/Bibliotecas/Libros/Metod_para_transformar_registros_admin_en_registros_estad.pdf
- SRI, RUC de sociedades sin algoritmo general: https://www.sri.gob.ec/web/intersri/facturacion-electronica
- SRI, consulta recibidos con captcha en portal: https://www.sri.gob.ec/o/sri-portlet-biblioteca-alfresco-internet/descargar/6162dad8-05c9-46e0-8a94-dabf556aceb5/Gu%C3%ADa%20comprobantes%20electr%C3%B3nicos%20%20-%20Internet.pdf
- Registro Civil, servicio de verificación para personas jurídicas: https://www.registrocivil.gob.ec/consulta-de-datos-y-validacion-de-informacion/
- PagoPlux, recursos oficiales de integración: https://www.plux.ec/recursos/
