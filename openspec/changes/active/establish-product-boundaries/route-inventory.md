# Frontend route inventory

## FacturaOF1 / ERP tenant

`/facturacion`, `/documentos-recibidos`, `/inventarios`, `/proveedores`,
`/productos`, `/clientes`, `/ventas`, `/reportes`, `/configuracion`,
`/retenciones`, `/guias-remision`, `/notas-debito`, `/notas-credito`,
`/cartera`, `/declaraciones`, `/cotizaciones`, `/contabilidad`, `/bancos`,
`/nomina`, `/usuarios`, `/pedidos`, `/pedidos/:id`, `/pos`.

## OF1 Solutions platform administration

`/empresas`, `/suscripciones-admin`, `/matriz-permisos`, `/catalogo-modulos`,
`/firmador-admin`, `/automation/leads`.

These routes remain in the corporate console and are filtered by
`productTarget`.

## Solicitudes de Firma

`/solicitar-firma-electronica`, `/solicitar-firma-electronica/pago-confirmado`,
`/solicitar-firma-electronica/pago-cancelado`,
`/solicitar-firma-electronica/pago-error`,
`/firmas-electronicas`, `/firmas-electronicas/precios`,
`/firmas-electronicas/promociones`, `/firmas-electronicas/cupones`.

These routes belong to the independent `facturaof1-firmas` UI. Its frontend
uses the central API; requests, payments, documents and permission checks
remain owned by `facturaof1-back`.

## Firmador

`/firmador`, `/firmador/inicio`, `/firmador/validar`, plus public registration
and payment-result routes. These remain API-backed and must not inherit the
platform administration state implicitly.

## Public/shared

`/login`, `/registro`, `/bienvenida`, `/onboarding`, password recovery,
verification, terms, privacy, and demo.

## Acceptance checks

- A route outside the selected product target must redirect or render the
  product boundary fallback.
- A tenant user must not reach platform routes merely because the route exists
  in the shared bundle.
- Cross-product links must carry only an explicit destination and never copy a
  company context silently.
