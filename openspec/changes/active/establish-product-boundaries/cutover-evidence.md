# Evidencia para retirar la raiz historica (2026-10-30)

## Copias recuperables

El commit `30454d8` del repositorio original contiene todos los archivos
versionados de las carpetas candidatas a retiro. Antes del borrado se comprobo
que ninguna tenia cambios ni archivos nuevos sin versionar:

| Carpeta antigua | Archivos versionados | Cambios o nuevos |
|---|---:|---:|
| `apps/` | 356 | 0 |
| `config/` | 5 | 0 |
| `automation/` | 39 | 0 |
| `fixtures/` | 1 | 0 |
| `web-admin/` | 238 | 0 |
| `pos-client/` | 31 | 0 |
| `.github/` | 1 | 0 |
| `.agents/` | 0 | 0 |

Los seis proyectos extraidos tienen commits locales iniciales y no tienen
remotos: API `ec9d41e`, ERP `356db6a`, POS `d377232`, Firmador `7b535c7`,
Admin `8a2c8eb`, Automation `5b5ccac`. Cada uno conserva su propio `.git`.
Los archivos `.env.local`, `node_modules`, cache npm, sesiones WhatsApp y
respaldos de n8n quedan ignorados por sus repositorios.

El codigo de `apps/`, `config/` y `fixtures/` se traslado al backend extraido.
Queda una diferencia intencional en `apps/core/tenant.py`: acepta requests sin
atributo `headers`, necesaria para seis pruebas unitarias que fallaban tambien
en la raiz. Los tres frontends extraidos contienen los archivos fuente del
frontend antiguo, con configuracion de producto propia. El POS antiguo tiene
su guia preservada en `facturaof1-pos/docs/legacy-pos-guide.md`.

En Automation se trasladaron 21 documentos y specs, el gateway con
autorizacion de mensajes y registro de atencion humana, y su contrato Redis.
El README y ejemplos antiguos quedan en `of1-automation/docs/`. Los dos
respaldos n8n se preservaron en `of1-automation/backups/`, ignorado por Git.

Los artefactos locales ignorados por Git tambien se comprobaron por SHA-256:
137 archivos de `web-admin/dist/`, 3 de `pos-client/dist/`, el APK de
depuracion de Firmador y los 2 respaldos n8n tienen copias identicas en
`.local-rollback/` o `backups/` dentro del producto correspondiente. Las demas
entradas ignoradas de la raiz antigua son cache Python, Gradle o el entorno
virtual; este ultimo ya se movio al backend y su interprete paso `manage.py
check`.

## Verificacion de reemplazos

- Backend extraido: `manage.py check`, `makemigrations --check --dry-run` y 48
  pruebas sin base de datos pasaron. `migrate --plan` fue solo de lectura.
- ERP web: 49 pruebas y build pasaron.
- Admin web: 49 pruebas y build pasaron.
- Firmador web: 49 pruebas y build pasaron.
- POS Electron: build Vite paso; empaquetado Electron pendiente.
- Automation: prueba de identidad del gateway, `docker compose config --quiet`
  y build de la imagen WhatsApp gateway pasaron; flujo n8n/WhatsApp real pendiente.
- Compose API local y staging: `docker compose config --quiet` paso desde la
  nueva carpeta `facturaof1-back/deployments/`.

Las tres imagenes UI y la imagen API se construyeron despues de la limpieza.
Los cuatro contenedores iniciaron por separado y reportaron `healthy`.
El API y las tres UIs respondieron HTTP 200 en los puertos locales 18000,
5176, 5177 y 5178. CORS y `SELECT 1` pasaron. No se aplicaron migraciones
ni se tocaron volumenes. El flujo real de Automation y la aplicacion de
migraciones siguen pendientes de staging.
`migrate --plan` en el contenedor mostro 19 migraciones pendientes en la base
configurada por el `.env` principal. No deben aplicarse sin respaldo y una
ventana de migracion controlada.

## Retiro local completado

Tras estas verificaciones se eliminaron de la raiz `apps/`, `config/`,
`automation/`, `fixtures/`, `web-admin/`, `pos-client/`, `.github/` y `.agents/`.
Los archivos sueltos del despliegue anterior tambien se copiaron al backend y
se compararon por SHA-256 antes de retirarlos. La raiz conserva solo los seis
proyectos independientes, `.env`, `.env.example`, `.gitignore`, `README.md` y
su historial Git. No se publico ningun repositorio ni se aplicaron migraciones.
