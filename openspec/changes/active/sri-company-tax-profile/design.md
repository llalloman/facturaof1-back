# Diseño propuesto

## Fuente de verdad

El perfil tributario versionado de cada empresa es la fuente de verdad interna para generar obligaciones. Cada versión almacena vigencia, régimen, actividades, obligaciones y periodicidad, fecha de verificación, usuario verificador y referencia del certificado RUC. Un cambio crea una nueva versión; no reescribe períodos anteriores. La evidencia sensible se almacena en el servicio privado de documentos, no en URL pública.

Las reglas normativas (tarifas IVA, códigos de retención, vencimientos y formato ATS) también tienen versión y vigencia. Un cálculo conserva la versión de reglas, el perfil y las fuentes de sus cifras. Si falta perfil verificado o regla aplicable, la API devuelve `requiere_configuracion` y no inventa una obligación. La UI conduce a verificar el RUC.

## Flujo

1. Registrar o actualizar el perfil con evidencia del RUC vigente y confirmar obligaciones con un responsable tributario.
2. Generar agenda solo a partir de obligaciones verificadas y reglas vigentes para el período. Distinguir fecha estimada de fecha confirmada cuando corresponda.
3. Conciliar comprobantes autorizados de ventas y compras, retenciones emitidas y recibidas, notas y saldos antes del cálculo.
4. Guardar el cálculo como borrador trazable, con advertencias por fuentes ausentes. No modificar un snapshot presentado.
5. Registrar presentación con referencia verificable del SRI. Registrar pago por separado, contemplando casos en que declaración y pago se realizan en un paso y sus excepciones.
6. Generar ATS con esquema y ficha técnica versionados; validar XML y estructura del ZIP antes de ofrecer la descarga.

## Compatibilidad y despliegue

La API actual mantiene sus rutas, pero el calendario debe pasar de generar 24 obligaciones hipotéticas a devolver únicamente obligaciones verificadas, junto con un estado de configuración. Los clientes deberán adaptarse antes de activar este cambio. Preparar base de datos y archivos de prueba aislados con casos anonimizados. La liberación en producción exige respaldo, migración ensayada, activación gradual, comparación con SRI y plan de reversión.
