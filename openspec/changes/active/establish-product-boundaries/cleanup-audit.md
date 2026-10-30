# Auditoria de depuracion del checkout (2026-10-30)

Esta auditoria registra el inventario inicial. El resultado final y la
verificacion de las carpetas retiradas estan en `cutover-evidence.md`.

## Alcance y estado

Este inventario compara la raiz historica con las seis carpetas extraidas para
el despliegue independiente. Los conteos de archivos de texto normalizan BOM y
finales de linea; los directorios Android se compararon por bytes. No se
aplicaron migraciones ni se borraron datos o fuentes durante esta auditoria.

## Limpieza local realizada

Se eliminaron elementos ignorados por Git y regenerables: `.venv/`,
`web-admin/node_modules/`, `pos-client/node_modules/`, 121 carpetas
`__pycache__/` que contenian exclusivamente `.pyc`, 40 registros
`hs_err_pid*.log`/`replay_pid*.log` y dos registros `.vite-dev*.log` de
`web-admin/`. El ahorro estimado por el inventario previo es de unos 1,06 GB.
Tambien se retiraron los proyectos Android duplicados de `facturaof1-web/` y
`of1-admin-web/` (unos 77,2 MB), sus scripts y dependencias Capacitor, y la
ruta nativa del helper PDF; los builds web de FacturaOF1 y OF1 Admin pasaron
despues del cambio. Los 17 documentos unicos de `docs/` se copiaron con
verificacion SHA-256 a `facturaof1-back/docs/` y se elimino la carpeta de la
raiz. La guia antigua del POS se copio a
`facturaof1-pos/docs/legacy-pos-guide.md` sin eliminar aun `pos-client/`.
No se tocaron `.env`, `venv/`, `dist/` de la raiz, fuentes heredadas,
el Android de Firmador, volumenes ni contenedores Docker. No se aplicaron
migraciones. Las dependencias eliminadas se regeneran
con `npm ci` en cada proyecto historico si se requiere volver a compilarlos.

Al inicio, la raiz era el unico repositorio con commits para gran parte del
codigo. Las seis carpetas extraidas tenian `.git` propio pero aun no tenian
primer commit ni remoto. El API extraido arranco con el `.env` principal y
respondio `/api/health/` en `127.0.0.1:18000`; la conexion a la base se probo
con `SELECT 1`. Esto no acredita equivalencia funcional del codigo ni del
esquema. Las imagenes de las UIs siguen pendientes por el error de confianza
del certificado de Docker Hub al descargar Nginx.

## Comparacion de fuentes

| Origen | Destino | Resultado | Decision |
|---|---|---|---|
| `apps/` y `config/` de la raiz | `facturaof1-back/` | Los 5 faltantes y los archivos Python de dominio/configuracion divergentes se copiaron y verificaron; queda una diferencia deliberada en `apps/core/tenant.py` que corrige los tests unitarios | El codigo fuente esta reconciliado; conservar la raiz hasta retirar su CI y asegurar los nuevos repositorios |
| `web-admin/` | Cada una de las tres UIs extraidas | Sin faltantes frente al origen; entre las tres UIs, 157 de 162 archivos `src` son identicos | Extraer modulos de verdad antes de retirar el frontend original |
| `pos-client/` | `facturaof1-pos/` | 30 de 31 archivos equivalentes; cambia el README | Conservar origen hasta que el POS extraido tenga commit y build propio |
| `automation/` | `of1-automation/` | 24 de 39 archivos historicos no aparecen en el nuevo proyecto; predominan documentacion, OpenSpec y respaldos | Migrar o archivar lo unico antes de eliminar el origen |

En la extraccion inicial faltaban `apps/automation/commercial_context.py`,
`apps/automation/conversation_service.py`, las migraciones
`0005_conversation_handoff.py` y
`0006_commerciallead_bot_resumed_at_and_more.py`, y
`apps/firmas/migrations/0015_firmacuponelectronico_public_to_ai.py`.
Estos archivos ya estan en el backend extraido. Las dos ramas de Automation
convergen en `0010_merge_conversation_handoff_and_webhook.py`, sin operaciones
de datos. `manage.py check` y `makemigrations --check --dry-run` pasaron, y
la suite sin base de datos paso 48 tests. Antes de corregir el acceso opcional
a `request.headers` en el backend extraido, seis tests fallaban tambien en la
raiz original. `migrate --plan` se ejecuto solo para lectura; no se aplico
ninguna migracion. El estado de las migraciones depende de la configuracion
de base activa en cada ejecucion y se debe volver a comprobar en staging.

## Carpetas y archivos a depurar

| Elemento | Hallazgo | Siguiente accion |
|---|---|---|
| `web-admin/android/`, `facturaof1-web/android/`, `of1-admin-web/android/`, `facturaof1-firmador/android/` | Los archivos fuente Android de las tres copias extraidas eran identicos; solo diferian dos archivos generados. Todos declaraban `com.of1solutions.firmador` | Se eliminaron los Android de ERP y Admin; se conservan Firmador y el origen temporal |
| `facturaof1-web/src/` y `of1-admin-web/src/` | Conservan casi todas las paginas y servicios de Firmador y de los otros productos. Las rutas visibles se filtran con `productTarget`, pero el codigo no esta aislado | Separar imports, paginas y servicios por propietario; verificar builds y rutas antes de borrar archivos |
| `web-admin/node_modules/`, `pos-client/node_modules/` | Aproximadamente 485,5 y 545,4 MB de dependencias reinstalables | Eliminados en la limpieza local; `npm ci` los recrea |
| `web-admin/dist/`, `pos-client/dist/` | Artefactos generados, unos 5,1 y 0,3 MB | Regenerables; borrar despues de guardar cualquier artefacto de rollback requerido |
| `venv/`, `.venv/` de la raiz | Unos 168 y 10,7 MB. Tres verificadores usaban `venv/Scripts/python.exe`; no se encontro referencia de ejecucion a `.venv/` | Se elimino `.venv/`; `venv/` y los verificadores se movieron al backend |
| `hs_err_pid*.log`, `replay_pid*.log` de la raiz | 40 registros de fallos de JVM, 12,7 MB, sin seguimiento Git | Eliminados en la limpieza local |
| `apps/`, `config/`, `web-admin/`, `pos-client/`, `automation/` de la raiz | Aportaban archivos unicos, CI o verificadores | Ya se reconciliaron y retiraron; ver `cutover-evidence.md` |
| `docs/` de la raiz | 17 documentos ausentes de la extraccion inicial | Trasladados y verificados en `facturaof1-back/docs/`; carpeta de raiz eliminada |
| `.env`, volumenes Docker y datos locales | Configuracion y estado operativo | Preservar; no forman parte de la limpieza automatica |

Los scripts y dependencias Capacitor se retiraron de ERP y Admin junto con las
copias Android. `src/utils/downloadFile.ts` usa descarga de navegador en esos
dos productos; Firmador conserva su flujo nativo.

## Orden para retirar el legado

1. Verificar en staging el backend reconciliado y el grafo de migraciones
   antes de ejecutar cambios sobre la base principal.
2. Separar el codigo de cada UI, migrar la documentacion unica de Automation y
   verificar builds, rutas y flujos de cada producto.
3. Crear el primer commit de cada repositorio extraido y configurar los remotos
   aprobados; conservar artefactos de rollback.
4. Actualizar CI, scripts de verificacion y documentacion que aun apuntan a la
   raiz; validar los Compose y los servicios en staging.
5. Retirar las fuentes heredadas cuando su reemplazo este probado. Los
   directorios generados y registros locales se pueden limpiar por separado.
