# Ensayo de migraciones para Cloud Run

Fecha de revisión: 2026-11-26. Proyecto GCP: `neon-cooler-492817-q6`.

## Evidencia observada

- La rama Neon `cloudrun-migration-test` es hija de `production` y usa la base `neondb` mediante conexión directa. Se verificó que el endpoint de prueba es distinto del endpoint del secreto de producción.
- Antes del ensayo, ambas bases tenían 149 migraciones registradas, 9 usuarios y 4 empresas.
- La imagen del backend correspondiente al commit `2ba49c607da16468c8b238d9dadc015ab29bfd75` aplicó 19 migraciones en la rama de prueba sin errores. Después: prueba 168 migraciones y producción 149.
- En la rama de prueba se crearon `usuarios_empresamembresia` y `usuarios_accesoplataforma`. El backfill `empresas.0011` completó el RUC del proveedor en 3 empresas de la copia; producción conservó esas 3 filas sin completar.
- En la VM `svr-of1solutions` sigue activo el contenedor `facturaof1-back`, además de n8n, WhatsApp Gateway, PostgreSQL y Redis de Automation. El código del backend de la VM no contiene los campos nuevos indicados abajo.
- Las cuatro columnas nuevas son `NOT NULL` y quedaron sin default en PostgreSQL en el primer ensayo. Un insert desde el ORM anterior que omita esas columnas puede fallar aunque los modelos nuevos tengan `default` en Python.

## Compatibilidad de la rama `fix/cloudrun-legacy-insert-defaults`

Las migraciones del commit `71fb41cb2390824e70d25ec5f1d2193bc683d254` establecen un default de base de datos, en la misma migración que agrega la columna, para las escrituras del backend anterior:

| Tabla | Columna | Default PostgreSQL |
| --- | --- | --- |
| `empresas_empresa` | `inventario_permite_stock_negativo` | `TRUE` |
| `automation_webhook_events` | `contract_version` | `'v1'` |
| `automation_webhook_events` | `dispatch_en_curso` | `FALSE` |
| `facturacion_comprobanteelectronico` | `procesamiento_en_curso` | `FALSE` |

`empresas.0010` reafirma el default tras alterar la definición del campo. Los cambios se limitan a PostgreSQL; otros motores conservan el comportamiento de Django. No cambian los modelos ni las migraciones ya aplicadas en producción.

## Validación de la versión corregida

- Verificado localmente: compilación sintáctica de los cinco archivos modificados y `git diff --check`.
- La rama está publicada en `llalloman/facturaof1-back`. GitHub Actions Backend CI completó correctamente para `71fb41c` (run `45899890527`). Cloud Build no se activó porque su disparador escucha `main`.
- Se restableció `cloudrun-migration-test` desde `production` y se comprobó que volvía a 149 migraciones. Se construyó en Cloud Shell la imagen local `facturaof1-back:migration-defaults-71fb41c` desde esa rama y `migrate --plan` mostró las 19 operaciones esperadas.
- Antes de ejecutar `migrate --noinput`, un guard comprobó la base `neondb`, el endpoint directo específico de la rama de prueba, su diferencia respecto del endpoint de producción y las 149 migraciones iniciales. Las 19 migraciones terminaron `OK`.
- Después del ensayo: rama de prueba 168 migraciones y producción 149. `information_schema.columns` confirmó las cuatro columnas `NOT NULL` con defaults PostgreSQL `true`, `'v1'::character varying`, `false` y `false`, respectivamente.
- Un `INSERT` directo en `automation_webhook_events`, omitiendo `contract_version` y `dispatch_en_curso` como el modelo anterior, devolvió `v1` y `False`. Se hizo `ROLLBACK`; el evento de prueba no quedó guardado.
- `_user_dict` del backend nuevo se ejecutó contra la rama migrada en una conexión de solo lectura y construyó los datos del usuario activo seleccionado, sin error de tablas ausentes. Ese usuario tenía 0 accesos de plataforma y 0 membresías.
- Se hizo `POST /api/auth/login/` con el cliente HTTP de Django, la imagen local corregida y un usuario sintético creado en una transacción de la rama de prueba. Respondió HTTP 200, emitió `access` y `refresh` y devolvió 1 membresía y 1 acceso de plataforma. El usuario, el acceso, la membresía y la actualización de `last_login` se revirtieron al final de la transacción. No se mostraron tokens ni se usaron contraseñas reales.
- No se ha creado ni desplegado una nueva revisión de Cloud Run, aplicado migraciones a producción, cambiado tráfico ni detenido la VM por este ajuste.

## Estado de Cloud Run observado el 2026-11-26

| Servicio | Revisión con 100 % de tráfico | Candidata con 0 % |
| --- | --- | --- |
| `facturaof1-back` | `facturaof1-back-00007-mpn` | `facturaof1-back-00009-wib` |
| `facturaof1-web` | `facturaof1-web-00003-cbt` | `facturaof1-web-00006-daj` |
| `facturaof1-firmador` | `facturaof1-firmador-00001-dlw` | `facturaof1-firmador-00002-xit` |
| `facturaof1-firmas` | `facturaof1-firmas-00001-n4b` | `facturaof1-firmas-00002-woh` |
| `of1-admin-web` | `of1-admin-web-00001-qgl` | `of1-admin-web-00002-nok` |

La candidata del backend usa todavía la imagen `sha256:34874a97539afef60b34acb51f15361b88702304f4b99135c3230bbcf9415921`, construida antes del commit `71fb41c`. No se debe usar esa imagen para migrar producción porque no contiene los defaults PostgreSQL añadidos. Los cuatro frontends no tienen un binding `allUsers` con `roles/run.invoker`; actualmente requieren identidad de Google Cloud y no son accesibles directamente por un navegador público. El backend debe conservar su autenticación de Cloud Run; los frontends usan sus identidades de servicio para invocarlo mediante proxy.

## Comprobaciones aún pendientes

- Verificar el login y la navegación con un navegador contra una revisión candidata de Cloud Run, usando una cuenta autorizada para prueba. El ensayo HTTP local sí cubrió contraseña, emisión de tokens y permisos poblados; no cubrió proxy, IAM, cookies, enlaces entre frontends ni experiencia visual.
- Probar flujos representativos de facturación y Automation sin enviar correos reales, webhooks externos ni comprobantes al SRI.
- Confirmar en el despliegue final que el artefacto de migración proviene de `71fb41c` o de un commit descendiente que conserva estos cambios. Un `migrate` con la imagen anterior dejaría las columnas sin defaults.

## Condiciones antes de actualizar producción

1. Tomar un punto de recuperación de Neon producción y registrar las 149 migraciones y las 3 empresas con RUC de proveedor vacío antes de cualquier actualización. Un cambio en producción requiere una ventana coordinada con la VM.
2. Revisar el efecto comercial de `empresas.0011` sobre las 3 empresas y aprobarlo expresamente.
3. Preparar las comprobaciones de login y procesos de Automation, y el procedimiento de reversión. El esquema de PostgreSQL no se revierte simplemente cambiando el tráfico de Cloud Run.
4. Coordinar la rotación de la credencial de producción si la contraseña expuesta al mostrar la primera URL de la rama de prueba era la heredada del padre. La rotación de la rama de prueba no cambia la de `production`.
5. Obtener autorización explícita antes de migrar Neon producción, cambiar tráfico, detener el backend de la VM o modificar infraestructura facturable.

## Orden propuesto para el paso a Cloud Run

1. Publicar esta rama de corrección y llevarla a `main` solamente cuando se autorice el build y despliegue automático de una nueva candidata del backend. El `cloudbuild.run.yaml` no ejecuta migraciones y usa `--no-traffic`.
2. Comprobar que la candidata nueva contiene los cambios del commit `71fb41c` y mantiene 0 % de tráfico. No usar para producción el digest anterior mencionado arriba.
3. Registrar el estado de Neon producción y crear un punto de recuperación antes de migrar. Ejecutar las migraciones desde la imagen nueva, con conexión directa a la base de producción, únicamente dentro de una ventana aprobada. La migración `empresas.0011` completará el RUC de proveedor en tres empresas según la observación previa.
4. Comprobar 168 migraciones, tablas de usuarios y defaults en producción; revisar login, escrituras y logs del backend antiguo en la VM mientras sigue atendiendo. Confirmar también los procesos de n8n y WhatsApp Gateway, que permanecen en la VM.
5. Probar las candidatas de Cloud Run con identidad y flujos reales controlados; después decidir la habilitación pública **solo de los frontends** y el cambio gradual de tráfico. El backend permanece privado y el proxy usa invocación entre servicios.
6. Apagar el backend antiguo de la VM únicamente después de comprobar la operación de Cloud Run. Mantener Automation y su persistencia en la VM. La recuperación de Neon requiere un procedimiento coordinado: restaurar un punto anterior puede descartar escrituras posteriores y no se sustituye por un simple cambio de revisión.

Referencias: [migraciones de Django 4.2](https://docs.djangoproject.com/en/4.2/topics/migrations/), [operaciones de migración y defaults](https://docs.djangoproject.com/en/4.2/ref/migration-operations/), [ramas de Neon](https://neon.com/docs/manage/branches).
