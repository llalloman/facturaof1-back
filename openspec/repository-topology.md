# Topologia oficial de repositorios

La separacion de productos incluye separacion de repositorios. La arquitectura
objetivo utiliza siete repositorios independientes:

| Repositorio | Responsabilidad | Dependencia principal |
|---|---|---|
| `facturaof1-back` | API central, ERP, autenticacion y multiempresa | Base de datos central |
| `facturaof1-web` | Frontend ERP FacturaOF1, incluyendo POS web | `facturaof1-back` |
| `facturaof1-pos` | POS de escritorio y sincronizacion offline | `facturaof1-back` |
| `facturaof1-firmas` | Solicitudes, venta y seguimiento de firmas | `facturaof1-back` |
| `facturaof1-firmador` | Frontend y experiencia de Firmador | `facturaof1-back` |
| `of1-automation` | n8n, gateway WhatsApp y workflows | API/eventos autenticados |
| `of1-admin-web` | Administracion corporativa OF1 Solutions | `facturaof1-back` |

## Reglas

- `facturaof1-back` es el unico propietario de la fuente de verdad operativa.
- Los frontends no mantienen una base operativa propia ni acceden directamente
  a PostgreSQL; consultan y cambian datos por medio del API central.
- Las sesiones administrativas no se comparten implicitamente entre
  productos. Automation conserva su PostgreSQL tecnico independiente.
- `facturaof1-firmas` gestiona solicitudes comerciales, precios, promociones,
  cupones, pagos y seguimiento; no firma documentos directamente.
- Firmador consume los endpoints de firma, pero no replica su fuente de verdad.
- Automation conserva estado tecnico, reintentos y entregas, no datos fiscales.
- POS mantiene una cola offline; la confirmacion definitiva ocurre en el API.
- El POS web es un modulo de `facturaof1-web`; `facturaof1-pos` es solamente el
  cliente Electron de escritorio y ambos consumen el mismo backend.
- Cada repositorio tendra CI, versionado, artefactos, variables y rollback propios.
- Los contratos API y eventos se versionan desde el backend; ningun producto
  importa archivos internos de otro repositorio.
- Cada UI web tiene su propio Dockerfile y `docker-compose.yml`; sus imagenes
  se construyen y levantan sin iniciar las otras UIs. Cada imagen recibe la
  URL del API por `VITE_API_URL` en tiempo de build.
- El API tiene su propio Dockerfile y `docker-compose.yml`. En desarrollo local
  este Compose puede levantar PostgreSQL y Redis aislados; en despliegues
  compartidos, el API usa la base central configurada por entorno.
- Los Compose de cada producto no ejecutan Compose de otros repositorios ni
  aplican migraciones automaticamente al iniciar el API.
- `facturaof1-pos` es el cliente Electron de escritorio; no requiere un
  contenedor web.

## Estado actual

El checkout contiene siete carpetas de codigo extraidas: `facturaof1-back`,
`facturaof1-web`, `facturaof1-pos`, `facturaof1-firmador`, `of1-admin-web`,
`facturaof1-firmas` y `of1-automation`. `facturaof1-firmas` contiene el
formulario publico, pagos de retorno y administracion de solicitudes, precios,
promociones y cupones. Su Compose independiente publica la UI en
`localhost:5179` y consume el API central mediante `VITE_API_URL`. El backend
sigue siendo dueño de solicitudes, pagos y permisos. Cada carpeta tiene un
remoto `origin` hacia el repositorio publico de su mismo nombre en `llalloman`.
El primer push de codigo sigue pendiente.

Los repositorios API y UI web contienen Dockerfile y Compose independientes.
El build de imagen, el arranque, el health check y la respuesta HTTP locales
pasaron para el API y las UIs independientes; Firmas responde en
`http://localhost:5179` y el API permite CORS desde ese origen. Esto acredita
el despliegue local; el flujo funcional completo y el staging siguen sus
propios controles. Los Compose locales y el runbook de desarrollo estan en
`deployments/README.md` y en los README de cada repositorio.
La imagen del gateway de Automation tambien se construyo. La base seleccionada
por el `.env` principal tiene 19 migraciones pendientes segun `migrate --plan`;
no se aplicaron durante esta verificacion.

El commit original `30454d8` conserva el codigo historico. La publicacion,
la verificacion de staging de migraciones y el corte de despliegue siguen
pendientes. La evidencia local para retirar
las carpetas antiguas esta en
`openspec/changes/active/establish-product-boundaries/cutover-evidence.md`.

El inventario de archivos redundantes, diferencias de codigo y condiciones
para retirar el legado esta en
`openspec/changes/active/establish-product-boundaries/cleanup-audit.md`.
