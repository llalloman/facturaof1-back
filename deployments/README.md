# Independent product deployments

## Local development with independent Compose projects

The extracted API and web product repositories each own their Compose file.
Start the API from its repository:

```powershell
cd facturaof1-back
docker compose up -d --build back
docker compose ps
Invoke-RestMethod http://localhost:18000/api/health/
```

By default the API container reads the checkout's primary `../.env` file,
including its database and Redis settings. The API is bound to loopback at
`127.0.0.1:18000`. Do not run the `migrate` service against this primary
configuration unless a migration window is intended; startup does not migrate.

To use only the isolated local PostgreSQL/Redis instead, select the safe
development environment explicitly before starting the API:

```powershell
$env:BACKEND_RUNTIME_ENV_FILE = ".env.docker.example"
docker compose up -d --build db redis
docker compose --profile tools run --build --rm migrate
docker compose up -d --build back
```

Start each web product separately, from its own repository directory:

```powershell
cd facturaof1-web
docker compose --env-file ..\.env up -d --build
# Published at http://localhost:5176

cd ..\of1-admin-web
docker compose --env-file ..\.env up -d --build
# Published at http://localhost:5177

cd ..\facturaof1-firmador
docker compose --env-file ..\.env up -d --build
# Published at http://localhost:5178

cd ..\facturaof1-firmas
docker compose --env-file ..\.env up -d --build
# Published at http://localhost:5179
```

The independent Automation stack uses the same root `.env` for Compose
interpolation. It starts its own PostgreSQL, Redis, n8n and WhatsApp gateway:

```powershell
cd ..\of1-automation
docker compose --env-file ..\.env up -d --build
docker compose --env-file ..\.env ps
# n8n: http://localhost:5678 ; gateway health: http://localhost:8081/health
```

Its n8n encryption key must match the existing n8n data volume. The gateway
reports `ready:false` until a WhatsApp session is linked. Do not run the
backend migration service as part of this startup.

The root `.env` now supplies `VITE_API_URL=http://localhost:18000/api` to each
frontend build. Compose passes only that selected build argument into the
frontend; it does not copy the API secrets into the web artifact. Inspect and
stop each project from its repository with `docker compose ps` and
`docker compose down`. Stop the API with `docker compose down`; omit `-v` to
preserve its local database and media volumes.

Compose configuration checks do not prove that images build or services run.
Record image-build, health endpoint, and published UI HTTP checks as separate
runtime evidence. These local defaults are for development only, not production.

Each product Compose now lives beside its product source and builds that
product's own Dockerfile. All web UIs consume the central FacturaOF1 API. The
target topology is defined in `openspec/repository-topology.md`. Starting the
API does not run migrations, but using the local UI can create or change
business data in whichever database the primary `.env` selects. Use the
isolated environment example when testing changes that must not reach the
shared database.

## Products

- `facturaof1-web`: FacturaOF1 product artifact.
- `facturaof1-firmador`: independent OF1 Firmador product artifact.
- `facturaof1-firmas`: independent UI for signature requests, payment follow-up,
  pricing and commercial administration.
- `of1-admin-web`: OF1 Solutions administration artifact.
- `facturaof1-pos`: independent Electron desktop artifact; it is not required to
  run in Docker for production distribution.
- `of1-automation`: independent n8n + WhatsApp Gateway project under
  `of1-automation/docker-compose.yml`. Historical docs and ignored n8n backups
  were preserved in that project before removing the old root directory.
- `backend-staging`: optional isolated PostgreSQL/Redis/API stack for
  integration validation; it never consumes the production `.env`.

## Safe rollout

Build and run one product compose at a time. Use a staging API URL first, then
deploy the artifact beside the current frontend. The original root Git commit
`30454d8` preserves the legacy source, and local rollback artifacts are kept
in the extracted projects. Image and runtime checks remain deployment gates.

Each web artifact receives its API URL at build time through `VITE_API_URL`.
The optional `VITE_FACTURAOF1_URL`, `VITE_OF1_ADMIN_URL`, and
`VITE_FIRMADOR_URL` variables configure informational cross-product links;
they do not share cookies, tokens, or active-company state.
The API remains the authority for authentication, tenant scope, permissions,
inventory, invoices, and financial effects.

Before a production cutover, retain the three built directories in an approved
release store and verify their manifest:

```powershell
.\deployments\retain-frontend-artifacts.ps1 `
  -SourceRoot <artifacts> `
  -DestinationRoot <release-store> `
  -ReleaseId <release-id>
.\deployments\verify-frontend-release.ps1 `
  -ReleasePath <release-store>\<release-id>
```

The retention script refuses to overwrite an existing release and records
SHA-256 hashes plus the declared product target and API URL from
`build-info.json`. The verification script is read-only and is the gate before
using that release as rollback.

## Reproducible verification

From the repository root, run:

```powershell
.\deployments\verify-independent-frontends.ps1
```

The script runs tests and production builds from the three extracted web UI
folders, builds the extracted POS Electron client, and validates each new API/UI
Compose file with `docker compose config`. It does not start, stop, migrate, or
remove any container or volume.

For backend checks that do not require a database, run:

```powershell
.\deployments\verify-backend-safe.ps1
```

This runs Django system/migration-drift checks, Python compilation, and the
database-free unit suite. PostgreSQL integration tests and migrations remain
restricted to the staging runbook.

To inspect the currently deployed production schema and OF1 tenant without any
write path, run:

```powershell
.\deployments\verify-production-readonly.ps1 -Of1Ruc <ruc-of1>
```

The optional `-RunFiscalAudit` adds the historical fiscal-context audit. The
script does not call `migrate`, backfill commands, or any write endpoint.

El backend exige `DJANGO_TEST_DB_NAME` para ejecutar cualquier suite Django
con base de datos, como protección contra usar accidentalmente la conexión de
producción.
