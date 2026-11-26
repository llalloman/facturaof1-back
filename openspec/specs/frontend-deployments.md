# Frontend products and deployments

## Requirement: Independent repositories

The product frontends and Automation SHALL be maintained as independent
repositories, not only as Docker services in one repository. The backend SHALL
remain a separate repository and the only operational source of truth.

The repositories are `facturaof1-back`, `facturaof1-web`, `facturaof1-pos`,
`facturaof1-firmador`, `facturaof1-firmas`, `of1-automation`, and
`of1-admin-web`.

`facturaof1-web` incluye el POS web. `facturaof1-pos` contiene únicamente el
cliente Electron de escritorio y su sincronización offline; no se crea un
repositorio POS web separado.

### Scenario: Product repository changes

- WHEN a frontend product changes
- THEN its repository SHALL build and test without importing source files from
  another product repository
- AND it SHALL consume the backend through versioned API contracts.

## Requirement: Independent frontend builds

The project SHALL produce independent frontend builds and containers for:

- FacturaOF1.
- POS web dentro de FacturaOF1.
- OF1 Firmador.
- OF1 Solutions Admin.
- POS Electron, distributed as an independent desktop product rather than a
  required web container.
- Automation operations, if a dedicated UI is introduced.

The four web products now have product-specific source folders, Dockerfiles,
and Compose files. The legacy root frontend and Compose remain rollback
artifacts until the extracted Git roots have reviewed initial commits/remotes
and the new images pass build/runtime checks.

### Scenario: Deploy one product

- WHEN the OF1 Solutions Admin frontend is built or deployed
- THEN the FacturaOF1 and Firmador frontend artifacts SHALL remain unchanged
- AND the build SHALL use product-specific environment configuration.

## Requirement: Independently operable API and UI Compose projects

The central API and each web UI SHALL have a Dockerfile and Compose project
that can be built, started, inspected, and stopped independently. Starting or
stopping one web UI SHALL NOT start or stop another UI or the API. Each UI
artifact SHALL receive the shared API URL through `VITE_API_URL`.

The API Compose project SHALL provide a safe isolated local database option
and SHALL allow the designated primary environment file to configure its
central database and Redis connection. Database migrations SHALL be an
explicit operator command, not an automatic side effect of starting the API
container. The API port SHALL bind to loopback for local use. Frontend builds
may read `VITE_API_URL` from the designated environment file, but SHALL NOT
receive the complete API environment or its secrets.

The checked-in local-only API environment example SHALL use
`SRI_AMBIENTE=PRUEBAS`; operators select it explicitly when they want to use
the isolated local database instead of the primary environment file.

### Scenario: Start one product UI

- WHEN a developer starts a product Compose project
- THEN only that UI container SHALL be started by that project
- AND its browser requests SHALL target the configured central API URL
- AND the UI SHALL be checkable through its published HTTP port.

### Scenario: Start local API

- WHEN a developer explicitly selects the local-only environment example and
  starts the API Compose project
- THEN the API SHALL use its isolated local PostgreSQL and Redis services
- AND migrations SHALL run only after the explicit migration command
- AND the health endpoint SHALL report a successful HTTP response after startup.

### Scenario: Validate independent release projects

- WHEN a repository Compose configuration is checked
- THEN Compose syntax validation SHALL be recorded separately from image build,
  container runtime health, and browser/API integration evidence.

## Requirement: Product navigation

Each product frontend SHALL have an explicit allowlist of routes and modules.
Hiding a route in the menu SHALL not grant or revoke access; the API remains the
authorization authority.
