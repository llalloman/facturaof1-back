# Tareas y criterios de aceptación

## Perfil y calendario

- [ ] Crear perfil versionado por empresa, importable/revisable desde el certificado RUC, con vigencia, obligaciones, periodicidad y evidencia.
- [ ] Configurar reglas tributarias versionadas y cotejarlas con fuentes SRI vigentes antes de liberar cada versión.
- [ ] Caso: negocio popular sin obligación mensual de IVA no recibe doce formularios 104 vencidos.
- [ ] Caso: emprendedor RIMPE con IVA semestral recibe solo períodos semestrales aplicables.
- [ ] Caso: agente de retención y no agente reciben agendas distintas según sus obligaciones verificadas.
- [ ] Caso: cambio de régimen a mitad de año conserva el calendario histórico y aplica la nueva versión desde su vigencia.
- [ ] Caso: perfil no verificado bloquea estados de vencimiento afirmativos y explica qué falta.

## Cálculos y presentación

- [ ] Conciliar Form 104 y 103 con comprobantes autorizados y casos reales anonimizados, incluidas tarifas históricas, notas y retenciones recibidas.
- [ ] Guardar la fuente y versión de cada cifra; bloquear presentación cuando falten datos obligatorios.
- [ ] Registrar evidencia de presentación y pago en estados distintos y soportar rectificativas.
- [ ] Caso: recalcular un registro presentado devuelve conflicto sin modificar sus datos ni estado.
- [ ] Caso: una orden de compra sin comprobante tributario autorizado no se trata automáticamente como crédito de IVA.

## ATS

- [ ] Implementar generador según ficha y XSD oficiales vigentes, con versión explícita y validación estructural.
- [ ] Caso: XML y ZIP de los períodos de prueba pasan validador oficial y cotejo de totales.
- [ ] Caso: faltan datos o esquema vigente: no se ofrece un archivo para presentar.

## UI y operación

- [ ] Revisar escritorio y móvil con usuarios de prueba en entorno aislado: facturación, inventario, tributación y configuración.
- [ ] Validar permisos por empresa, errores, estados vacíos, accesibilidad, navegación y flujos de punta a punta.
- [ ] Crear entorno aislado con datos anonimizados, sin credenciales ni operaciones de producción.
- [ ] Antes de desplegar: respaldo, ensayo de migración, cotejo tributario, monitoreo y reversión documentados.
