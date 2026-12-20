# Criterios de aceptación

## Estado actual

- Validación local de cédula y RUC natural incorporada en clientes, proveedores, empresa, registro, onboarding, consulta de RUC y solicitud de firmas. Prueba unitaria pura ejecutada.
- Cambio y renovación de planes pagados bloqueados hasta que exista una transacción aprobada; historial de pagos visible en la web. No hay checkout de planes aún.
- Importador XML/ZIP limitado por tamaño y cantidad; conversión a CxP bloqueada para XML expresamente no autorizado o que requiera revisión. La interfaz aclara que el estado se lee del archivo.
- Sin conector de correo, convenio SRI para descarga, servicio Registro Civil, adaptador PagoPlux ni pruebas integradas. Ver `design.md`.

- [ ] Cédula válida/errónea por módulo 10; RUC natural válido/erróneo; RUC de sociedad con formato válido no se rechaza por módulo 11 histórico.
- [ ] Edición parcial conserva tipo de identificación y valida el valor resultante; pasaporte y consumidor final siguen reglas propias.
- [ ] Consulta Registro Civil/SRI solo si existe habilitación oficial; guardar fuente, fecha y alcance del dato, sin usar scraping ni CAPTCHA automatizado.
- [ ] Importación XML/ZIP de recibidos rechaza duplicados, empresa distinta, XML no autorizado y archivos excesivos; concilia compra y retención.
- [ ] Cambio de plan pagado crea intención de cobro; no cancela el plan anterior hasta pago confirmado.
- [ ] Callback PayPhone/PagoPlux autenticado y repetido aplica una vez la suscripción; monto, moneda, empresa y referencia deben coincidir.
- [ ] Pago fallido/pendiente, devolución y reverso no otorgan ni mantienen acceso pagado indebidamente.
- [ ] Cliente puede ver plan, historial de pagos y elegir método; datos de tarjeta nunca atraviesan el backend OF1.
