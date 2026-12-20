# Inventario integral de mejoras — FacturaOF1 y OF1

**Corte:** 20 de diciembre de 2026. **Alcance:** siete repositorios locales: `facturaof1-back`, `facturaof1-web`, `facturaof1-pos`, `facturaof1-firmador`, `facturaof1-firmas`, `of1-admin-web` y `of1-automation`. Revisión estática de código, especificaciones, CI y pantallas tributarias locales con datos simulados. No se consultaron clientes ni se realizaron operaciones en producción. Una ruta o un test existente no demuestra funcionamiento de punta a punta.

## Cómo leer el inventario

- **P0:** puede causar un resultado fiscal, financiero o de seguridad incorrecto; resolver o contener antes de presentar esa función como lista.
- **P1:** afecta integridad operativa o experiencia frecuente; siguiente ciclo de trabajo.
- **P2:** mejora de escala, diseño o mantenimiento.
- **Confirmado:** comportamiento o ausencia observable en el código. **Por validar:** requiere caso real anonimizado, pruebas integradas o revisión profesional. **Implementado sin evidencia integral:** existe código, pero falta demostrar el flujo completo.

## Mapa del producto y fuentes de verdad

| Superficie | Función | Fuente de verdad prevista | Evidencia local |
| --- | --- | --- | --- |
| Backend Django | Empresas, usuarios, documentos fiscales, ventas, inventario, cobros, bancos, contabilidad, nómina, firmas y automatización | PostgreSQL del API | `apps/`, `config/urls.py`, `openspec/specs/backend-source-of-truth.md` |
| ERP web | Operación y administración de la empresa | API central | `facturaof1-web/src/pages/` y `src/services/` |
| POS Electron | Venta en caja, caché y cola sin conexión | SQLite transitorio; API para venta definitiva | `facturaof1-pos/electron/main.cjs`, `src/services/syncService.ts` |
| Firmador web | Firma PDF y gestión de certificados | API central | `facturaof1-firmador/README.md`, `apps/firmador/` |
| Firmas web | Solicitud pública de certificados | API central | `facturaof1-firmas/README.md`, `apps/firmas/` |
| Admin OF1 | Gestión corporativa | API central | `of1-admin-web/README.md` |
| Automation | n8n, WhatsApp y eventos | API autenticada; base propia solo para n8n | `of1-automation/AGENTS.md`, `n8n/workflows/` |

El repositorio ya define contratos de integridad para inventario, POS y tesorería en `openspec/specs/`. Son criterios de aceptación, no evidencia de que todos los escenarios se ejecutaron.

## Inventario priorizado de mejoras

| ID | Prioridad | Dominio y mejora | Estado y evidencia | Criterio de cierre |
| --- | --- | --- | --- | --- |
| F01 | P0 | Perfil tributario versionado por empresa y período: obligaciones, régimen, periodicidad, actividades, excepciones y fuente del RUC. | **Confirmado:** `apps/declaraciones/services.py:calcular_calendario` genera 104 y 103 todos los meses para toda empresa; `apps/empresas/models.py` solo guarda banderas RIMPE/agente sin historial. La UI ya advierte que es proyección. | Negocio popular, emprendedor RIMPE, régimen general y cambios de régimen producen solo obligaciones que constan en su RUC vigente. |
| F02 | P0 | Conciliar 104/103 contra comprobantes de compra y venta autorizados, notas, retenciones recibidas y saldos. | **Confirmado:** `apps/declaraciones/services.py:calcular_form104` usa órdenes de compra recibidas/parciales como compras y fija retenciones IVA recibidas en cero. | Totales y casilleros coinciden con un juego anonimizado revisado por contador; cada importe muestra su fuente. |
| F03 | P0 | Registrar presentación y pago de IVA como hechos separados y verificar excepciones. | **Confirmado:** `apps/declaraciones/views.py:marcar_presentada` admite referencia SRI opcional y no registra pago. | El estado de cumplimiento refleja evidencia de recepción y pago, o una excepción documentada. |
| F04 | P0 | ATS versionado y validado contra ficha y XSD oficiales. | **Confirmado:** generador anterior se deshabilitó; endpoint responde 422. | XML y ZIP pasan validador aplicable y cotejo de totales antes de ofrecer descarga. |
| F05 | P0 | Motor de tarifas y códigos SRI con vigencia por fecha, documento y actividad. | **Confirmado:** `apps/facturacion/serializers.py`, `services/factura_service.py` y modelos agrupan 0/12/15 y usan 15 como fallback; no hay tabla fiscal versionada. | Casos históricos y actuales calculan tarifa/código correctos sin fallback silencioso; tasa y norma quedan en el snapshot. |
| F06 | P0 | Homologar por versión la generación XML y todos los tipos de comprobante con la ficha SRI vigente. | **Por validar:** `SRIService` genera factura, NC, ND, guía y retención; la página oficial anuncia ficha 2.34 (julio 2026). El campo `RUC Proveedor` **ya se agrega** a `infoAdicional`, así que no se debe catalogar como ausente. | Matriz de versión XSD, casos válidos/rechazados y respuestas del ambiente de certificación SRI por tipo. |
| F07 | P0 | Revisar anulación y correcciones según tipo, fecha, receptor y respuesta SRI. | **Por validar:** `apps/facturacion/views.py:anular` emite NC para factura autorizada y bloquea consumidor final; `anulacion_service.py` cambia estado local a `ANULADO`. Faltan pruebas frente a cada supuesto normativo y distinción clara entre anulación SRI y corrección mediante NC. | Casos de plazo, consumidor final, NC/ND/retención, aceptación del receptor y conciliación del estado SRI quedan documentados. |
| F08 | P0 | Contexto POS seguro: seleccionar empresa, caja, operador, bodega, establecimiento y punto desde API, con permisos. | **Confirmado:** `facturaof1-pos/src/pages/ConfigScreen.tsx` acepta IDs escritos y URL manual. La API de sync valida varios vínculos en `apps/ventas/serializers.py`; falta evitar configuración errónea en origen. | El operador solo puede escoger contextos autorizados; dos terminales y un cambio de empresa no mezclan ventas. |
| F09 | P0 | Entorno aislado y matriz de pruebas de procesos críticos. | **Confirmado:** existe `deployments/backend-staging/docker-compose.yml`, pero el usuario indica que no hay staging operativo. CI backend ejecuta una selección pequeña de tests; CI POS solo construye. | Entorno aislado con datos anonimizados, SRI de certificación, Postgres/Redis y flujos repetibles antes de cada liberación fiscal. |
| F10 | P0 | Política integral de datos personales, acceso, conservación y proveedores. | **Por validar:** firmas/firmador registran consentimientos y el firmador tiene retención de archivos; no se verificó un inventario transversal de tratamientos, contratos y solicitudes de titulares. | Mapa de datos por producto, base jurídica, encargados, retención, eliminación y respuesta a incidentes revisados con asesoría legal. |
| F11 | P0 | Automatizar recepción de XML de proveedores por correo con buzón/alias por empresa y conciliar contra compras. | **Parcial:** importador XML/ZIP existe; se añadieron límites de tamaño, bloqueo de XML no autorizado y aclaración visual. No existe flujo de correo en `of1-automation/n8n/workflows/`. | Conector autenticado, asociación fiable de empresa, idempotencia, procedencia, consentimiento, revocación y casos discrepantes; validar antes de activar. |
| F12 | P1 | Validar identidad y vigencia tributaria de terceros. | **Parcial:** cédula y RUC natural ya tienen comprobación local en entradas principales. `consultar_ruc` usa endpoint de catastro SRI sin contrato registrado; Registro Civil requiere convenio. | Separar `formato válido` de `consultado en fuente oficial`, fuente/fecha, fallos y protección de datos. |
| F13 | P0 | Cobro de planes y renovaciones mediante pasarela antes de otorgar acceso. | **Contención:** se bloqueó cambio/renovación de planes pagados sin transacción; cliente ve historial de pagos. PayPhone solo tiene checkout de firmas; `registrar_pago_suscripcion_aprobado` no tiene caller. PagoPlux no consta en código local. | Intención, checkout, callback verificado, idempotencia, conciliación y reversos probados en ambiente aislado con PayPhone/PagoPlux. |
| O01 | P1 | Conciliación de inventario desde movimientos, lotes, recepción, devolución y costo. | **Implementado sin evidencia integral:** hay ledger, valoración y pruebas unitarias; `openspec/specs/inventory-integrity.md` exige escenarios de concurrencia y reconciliación aún no ejecutados aquí. | Proyección igual a ledger; recepción, venta, transferencia y devolución son atómicas e idempotentes. |
| O02 | P1 | Flujo completo cotización → pedido → venta/factura → cobro → tesorería → contabilidad. | **Por validar:** módulos y rutas existen, pero `docs/PLAN_OPERATIVO_90_DIAS.md` y `openspec/specs/treasury.md` describen integración futura. | Una operación se sigue con el mismo identificador y sin doble efecto en stock, cartera o contabilidad. |
| O03 | P1 | Compra → recepción → documento recibido → CxP → pago → inventario/contabilidad. | **Por validar:** importador XML y conversión a CxP existen; 104 no usa esa fuente. | Tres vías de conciliación entre orden, recepción y comprobante; impuestos y pagos coinciden. |
| O04 | P1 | Clasificar y resolver rechazos, indisponibilidad y reintentos SRI con evidencia. | **Implementado sin evidencia integral:** `apps/facturacion/tasks.py` registra estados/reintentos; falta recorrer errores reales y recuperación. | No hay duplicación de secuencial ni factura; operador ve causa, siguiente acción y resultado final. |
| O05 | P1 | POS sin conexión: conflictos, cola fallida, facturación pendiente y recuperación. | **Implementado sin evidencia integral:** UUID y transacción local en `electron/main.cjs`, cola y reintentos en `syncService.ts`; sin pruebas automatizadas de dos terminales o caída a mitad del flujo. | Escenarios de `openspec/specs/pos-offline-sync.md` pasan con red intermitente y reenvíos. |
| O06 | P1 | Cierre de caja, banco, pagos en línea, CxC/CxP y asiento contable conciliados. | **Por validar:** hay módulos y parte de idempotencia de pagos; `openspec/specs/treasury.md` declara tesorería integral como capacidad futura. | Un mismo cobro o pago aparece una vez en caja/banco y una vez en contabilidad; cierres no se reescriben. |
| O07 | P1 | Nómina por año, tipo de trabajador, región y rubro con reglas verificadas. | **Implementado sin evidencia integral:** `apps/nomina/models.py` tiene `ParametroNomina` por empresa/año, pero fallback de SBU 460 y fórmulas generales; no se demostraron todos los casos laborales. | Parámetros vigentes aprobados, cálculo de IESS/IR/décimos/vacaciones y casos especiales cotejados con roles de prueba. |
| O08 | P1 | Roles y separación de funciones en acciones sensibles. | **Por validar:** hay permisos de tenant y módulos; revisar en API quién puede anular, descontar, aprobar compra, pagar, conciliar, cambiar tarifas y descargar datos. | Pruebas negativas por rol y empresa en cada mutación, con auditoría del actor. |
| O09 | P1 | Firmador: múltiples firmantes y firmas, validación externa y conservación. | **Plan activo:** `openspec/changes/active/firmador-multiple-signatures/`; no asumir aceptación por portales externos. | PDF de prueba conserva firmas previas, valida integridad y confianza, con identidad y consentimiento. |
| O10 | P1 | Automatización: revisar plantilla, activar solo flujos auditados, límites y transferencia humana. | **Implementado sin evidencia integral:** contratos API, idempotencia y handoff documentados; solo unas plantillas y un test de identidad de gateway son visibles. | Replay de webhooks, mensajes duplicados, caída de API, handoff humano y baja confianza sin respuestas automáticas indebidas. |
| C01 | P1 | Catálogos de clientes, proveedores y productos: unicidad, identificación, impuestos, precios y vigencia. | **Por validar:** existen modelos, formularios y validadores; el porcentaje IVA del producto y el fallback de factura requieren pruebas por fecha y tipo de contribuyente. | No se duplican terceros; cambios de precio o tarifa no alteran comprobantes históricos; importación y edición preservan aislamiento por empresa. |
| C02 | P1 | Cotizaciones y pedidos: versiones, aprobación, descuentos, reserva y conversión sin recaptura. | **Por validar:** módulos y pantallas existen; los documentos de proceso describen aún varios pasos pendientes. | Una cotización aprobada genera un pedido y una venta trazables con importes idénticos o diferencias explicadas. |
| C03 | P1 | Suscripciones, límites y habilitación por producto. | **Por validar:** `apps/suscripciones/models.py` contiene planes, cuotas y módulos; confirmar comportamiento en vencimiento, renovación, cambio de plan y operación fiscal en curso. | El límite se aplica en API sin interrumpir documentos ya emitidos o su consulta; admin y empresa ven el mismo estado. |
| C04 | P1 | Onboarding de empresa y certificado: preparación fiscal separada de operación comercial. | **Implementado parcialmente:** `docs/PLAN_MIGRACION_READINESS_FISCAL.md` define la separación; `services/fiscal_context.py` conserva fallback a establecimiento/punto antiguos. | Operación no fiscal funciona sin certificado; emisión se bloquea con causa exacta; migración de puntos preserva secuenciales. |
| C05 | P2 | Reportes y tableros con definiciones uniformes y cifras conciliables. | **Por validar:** ERP web tiene reportes, dashboards y consultas de ventas; falta catálogo de métricas con período, zona horaria y fuente. | Cada indicador cuadra con sus movimientos y exportación, incluso con notas, anulaciones, pagos parciales y cambio de año. |
| U01 | P1 | Sistema de diseño compartido para estados, formularios, tablas, errores y accesibilidad. | **Confirmado:** ERP, POS, firmador, firmas y admin son frontends separados; no se observa librería visual común. Revisión visual de tributación mostró calendario extenso y jerarquía confusa. | Componentes y patrones comunes con pruebas de teclado, contraste, móvil, carga, vacío y error. |
| U02 | P1 | Pantallas orientadas al estado de un proceso, no solo a listas de módulos. | **Por validar:** facturación, compra, SRI y firmas atraviesan múltiples pantallas. | Cada proceso muestra etapa, responsable, bloqueo, evidencia y acción siguiente sin perder contexto. |
| U03 | P2 | Rendimiento de tablas y navegación: paginación, filtros persistentes y carga progresiva. | **Confirmado parcialmente:** se corrigieron páginas truncadas en inventario web; falta inventario de tablas restantes y medición con volumen real anonimizado. | Tiempos y tamaño de respuesta medidos en datasets representativos; ninguna tabla confunde error con vacío. |
| G01 | P1 | Unificar documentación vigente, estado real y decisiones de producto. | **Confirmado:** `docs/HOMOLOGACION_SRI.md` y `docs/PLAN_OPERATIVO_90_DIAS.md` contienen pasos y estimaciones no verificadas; `docs/ROLLOUT_SEGURO_CONTROL.md` presupone staging. | Cada documento indica fecha, dueño, versión SRI, evidencia y estado; guías históricas se marcan como tales. |
| G02 | P1 | Pipeline de liberación con pruebas integradas, migración, respaldo y reversión. | **Confirmado:** CI backend corre checks y subconjunto de tests; POS solo build; hay runbooks de despliegue. | Gates por producto y proceso; prueba de restauración y smoke test documentados antes de activar cambios. |
| G03 | P2 | Observabilidad y operación: indicadores de autorización, cola, stock, pagos, latencia y errores. | **Por validar:** existen logs y documentos de control; falta inventario de métricas y alertas operativas reales. | Tablero con SLO, alertas accionables, dueño y runbook por incidente. |

## Flujos para la matriz de pruebas

1. **Alta de empresa:** RUC, régimen y obligaciones verificadas → suscripción/roles → establecimiento/punto → certificado → prueba de emisión.
2. **Venta web y POS:** cotización/pedido → descuentos → caja abierta → bodega/lote → venta → factura XML/firma/SRI → RIDE/correo → CxC/cobro → contabilidad.
3. **Corrección fiscal:** rechazo o devolución → NC/ND o anulación legalmente aplicable → respuesta SRI → reverso de inventario, caja/cartera y asiento.
4. **Compra:** orden → recepción → documento autorizado recibido → conciliación → CxP → retención/pago → crédito tributario → ATS/104/103.
5. **Declaración:** perfil RUC vigente → agenda → conciliación → cálculo → revisión → presentación y pago/evidencia → rectificativa.
6. **POS sin conexión:** dos terminales, inventario obsoleto, red caída/repuesta, reintento y SRI indisponible; comprobar una sola venta/factura/cobro/salida.
7. **Nómina:** alta, cambios, horas, décimos, vacaciones, IESS, IR, rol, pago, asiento y salida.
8. **Firmas:** solicitud pública → consentimiento/documentos → pago → emisión/entrega; firmador PDF individual, repetido y secuencial; conservación/eliminación.
9. **Automatización:** inbound → identidad/idempotencia → contexto → respuesta autorizada o asesor → outbound → auditoría y privacidad.

En cada flujo: usuario autorizado/no autorizado, otra empresa, error y reintento, concurrencia, datos incompletos, móvil, teclado y conciliación final.

## Secuencia de trabajo propuesta

1. **Contención y evidencia:** habilitar entorno aislado ya descrito en Compose; congelar matriz SRI aplicable; completar casos fiscales y financieros con datos anonimizados. Mantener ATS deshabilitado hasta validación.
2. **Núcleo fiscal:** perfil tributario, tarifas/versiones, compras y retenciones recibidas, 104/103, presentación/pago y ATS. Homologar emisión y correcciones contra SRI.
3. **Integridad operativa:** POS/contexto, inventario, compra/venta y conciliación de tesorería/contabilidad. Agregar pruebas de concurrencia e idempotencia.
4. **Experiencia:** rediseñar vistas de procesos prioritarios con sistema de componentes y revisión accesible en escritorio/móvil.
5. **Gobierno:** CI por flujos, documentación vigente, métricas, respaldo/restauración, privacidad y liberación gradual.

Cada cambio material debe seguir `openspec/constitution.md`: propuesta aprobada y escenarios antes de implementar, pruebas API/permisos/integridad/usuario, y evidencia de respaldo, despliegue y recuperación para producción.

## Referencias oficiales consultadas

- SRI, ficha de comprobantes electrónicos, versión 2.34 publicada en julio de 2026: https://www.sri.gob.ec/web/intersri/facturacion-electronica
- SRI, proveedor de software y RUC en información adicional: https://www.sri.gob.ec/detalle-noticias?idnoticia=1318&marquesina=1
- SRI, RIMPE y periodicidades: https://www.sri.gob.ec/web/intersri/rimpe
- SRI, IVA: https://www.sri.gob.ec/impuesto-al-valor-agregado-iva
- SRI, declaración y pago IVA desde junio de 2026 y excepciones: https://www.sri.gob.ec/detalle-noticias?idnoticia=1286&marquesina=1
- SRI, reglas de anulación desde agosto de 2025: https://www.sri.gob.ec/detalle-noticias?idnoticia=1160&marquesina=1
- SRI, ficha ATS: https://www.sri.gob.ec/o/sri-portlet-biblioteca-alfresco-internet/descargar/72d717c2-88ed-47b7-baba-50b87b7198b7/Ficha%20Tecnica%20Transaccional%20Simplificado%20ATS.pdf
- SPDP, obligaciones de responsable y encargado: https://www.spdp.gob.ec/docs/proteccion-de-datos-personales/general/responsable-del-tratamiento/ y https://www.spdp.gob.ec/docs/proteccion-de-datos-personales/general/encargado-del-tratamiento/
- Ministerio del Trabajo, remuneraciones adicionales: https://www.trabajo.gob.ec/26-quienes-estan-obligados-al-pago-y-registro-de-la-decimotercera-decimocuarta-remuneracion/
