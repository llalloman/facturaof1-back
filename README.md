# FacturaOF1 API

Este repositorio contiene el backend Django compartido por FacturaOF1 Web,
OF1 Admin, Firmador, POS y Automation. Es el propietario de la autenticacion,
los datos operativos y las migraciones. Los otros productos consumen sus
contratos HTTP.

## Arranque local con el entorno principal

El archivo de configuracion principal esta en `../.env`. El contenedor API
publica `127.0.0.1:18000` y no ejecuta migraciones al arrancar.

```powershell
docker compose --env-file ..\.env up -d --build back
docker compose ps
Invoke-RestMethod http://127.0.0.1:18000/api/health/
```

Para detener el API sin borrar datos: `docker compose down`. No uses `down -v`
si necesitas conservar los volumenes locales.

## Entorno local aislado

`deployments/backend-staging/docker-compose.yml` incluye PostgreSQL, Redis y
el API para pruebas aisladas. Sus comandos estan en
[deployments/backend-staging/README.md](deployments/backend-staging/README.md).
Las migraciones se revisan con `migrate --plan` y se aplican solo en la base de
pruebas aprobada.

## Verificacion

```powershell
.\deployments\verify-backend-safe.ps1
```

Este script ejecuta `manage.py check`, comprueba que los modelos no requieran
nuevas migraciones y corre 48 pruebas sin base de datos. Las pruebas de
integracion con PostgreSQL se ejecutan mediante el runbook de staging.

## Organizacion

- `apps/`: dominios Django y migraciones.
- `config/`: configuracion, URL y arranque del API.
- `deployments/`: Compose de staging, verificadores y retencion de artefactos.
- `openspec/`: contratos y decisiones de producto.
- `docs/`: documentacion historica y tecnica, excluida de la imagen Docker.
- `tools/legacy-root/`: scripts manuales historicos, excluidos de la imagen.

El historial de separacion y los limites de cada producto estan en
[openspec/repository-topology.md](openspec/repository-topology.md).
La publicacion de los siete repositorios y los cinco triggers de Cloud Run se
describe en [docs/CLOUD_RUN_CICD.md](docs/CLOUD_RUN_CICD.md).
