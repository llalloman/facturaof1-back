# Ensayo de migraciones para Cloud Run

Fecha de revisión: 2026-11-26. Proyecto GCP: `neon-cooler-492817-q6`.

## Evidencia observada

- La rama Neon `cloudrun-migration-test` es hija de `production` y usa la base `neondb` mediante conexión directa. Se verificó que el endpoint de prueba es distinto del endpoint del secreto de producción.
- Antes del ensayo, ambas bases tenían 149 migraciones registradas, 9 usuarios y 4 empresas.
- La imagen del backend correspondiente al commit `2ba49c607da16468c8b238d9dadc015ab29bfd75` aplicó 19 migraciones en la rama de prueba sin errores. Después: prueba 168 migraciones y producción 149.
- En la rama de prueba se crearon `usuarios_empresamembresia` y `usuarios_accesoplataforma`. El backfill `empresas.0011` completó el RUC del proveedor en 3 empresas de la copia; producción conservó esas 3 filas sin completar.
- En la VM `svr-of1solutions` sigue activo el contenedor `facturaof1-back`, además de n8n, WhatsApp Gateway, PostgreSQL y Redis de Automation. El código del backend de la VM no contiene los campos nuevos indicados abajo.
- Las cuatro columnas nuevas son `NOT NULL` y quedaron sin default en PostgreSQL en el primer ensayo. Un insert desde el ORM anterior que omita esas columnas puede fallar aunque los modelos nuevos tengan `default` en Python.

## Compatibilidad preparada en el código local

Las migraciones locales ahora establecen un default de base de datos, en la misma migración que agrega la columna, para las escrituras del backend anterior:

| Tabla | Columna | Default PostgreSQL |
| --- | --- | --- |
| `empresas_empresa` | `inventario_permite_stock_negativo` | `TRUE` |
| `automation_webhook_events` | `contract_version` | `'v1'` |
| `automation_webhook_events` | `dispatch_en_curso` | `FALSE` |
| `facturacion_comprobanteelectronico` | `procesamiento_en_curso` | `FALSE` |

`empresas.0010` reafirma el default tras alterar la definición del campo. Los cambios se limitan a PostgreSQL; otros motores conservan el comportamiento de Django. No cambian los modelos ni las migraciones ya aplicadas en producción.

## Estado de validación y siguiente ensayo

- Verificado localmente: compilación sintáctica de los cinco archivos modificados y `git diff --check`.
- Pendiente: ensayar esta versión modificada desde el estado de 149 migraciones en una rama Neon aislada, comprobar los cuatro defaults en `information_schema.columns` y ejercer un insert compatible con el modelo antiguo dentro de una transacción reversible.
- La rama `cloudrun-migration-test` ya aplicó las versiones anteriores de esas migraciones; ejecutar `migrate` otra vez allí **no** validaría el cambio. Se requiere restablecer esa rama desde su padre o crear una nueva rama temporal desde `production`.
- Pendiente: validar la construcción de respuesta de login con un usuario de prueba, los permisos multiempresa y los flujos representativos sin enviar correo real ni comprobantes al SRI.
- No se ha hecho push, creado una imagen nueva, desplegado una revisión nueva ni aplicado migraciones a producción por estos ajustes.

## Condiciones antes de actualizar producción

1. Repetir el ensayo con el código corregido y verificar que el backend antiguo de la VM pueda seguir escribiendo.
2. Revisar el efecto comercial de `empresas.0011` sobre las 3 empresas y aprobarlo expresamente.
3. Preparar respaldo, ventana de cambio, comprobaciones de login y procesos de Automation, y procedimiento de reversión. El esquema de PostgreSQL no se revierte simplemente cambiando el tráfico de Cloud Run.
4. Coordinar la rotación de la credencial de producción si la contraseña expuesta al mostrar la primera URL de la rama de prueba era la heredada del padre. La rotación de la rama de prueba no cambia la de `production`.
5. Obtener autorización explícita antes de migrar Neon producción, cambiar tráfico, detener el backend de la VM o modificar infraestructura facturable.

Referencias: [migraciones de Django 4.2](https://docs.djangoproject.com/en/4.2/topics/migrations/), [operaciones de migración y defaults](https://docs.djangoproject.com/en/4.2/ref/migration-operations/), [ramas de Neon](https://neon.com/docs/manage/branches).
