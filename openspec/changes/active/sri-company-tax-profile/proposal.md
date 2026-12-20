# Perfil tributario por empresa y cumplimiento SRI

## Problema

El módulo actual crea una agenda mensual de formularios 104 y 103 para toda empresa. No conoce las obligaciones vigentes del RUC, periodicidad, excepciones ni cambios de régimen. Los cálculos 104/103 son parciales y el ATS generado no cumplía la ficha técnica. Presentarlos como declaraciones listas para enviar puede inducir errores fiscales.

## Objetivo

Hacer que cada empresa vea solo obligaciones verificadas para su RUC y período; calcular con evidencia trazable; generar ATS únicamente después de validar el XML contra el esquema oficial vigente. Mantener las declaraciones presentadas inmutables en sus datos calculados.

## Alcance

- Régimen, actividades, condición de agente de retención y obligaciones del RUC, con vigencia temporal y evidencia de verificación.
- Periodicidades mensual, semestral, anual, exenta y por evento cuando corresponda; calendario y vencimientos derivados de cada obligación, incluido noveno dígito y excepciones oficiales.
- Formulario 104 con ventas, compras respaldadas por comprobantes autorizados, notas, crédito tributario y retenciones recibidas, separados por tarifa y período de vigencia.
- Formulario 103 con retenciones emitidas y casilleros del período; validación de códigos y porcentajes vigentes.
- ATS conforme a ficha técnica y XSD oficiales de la versión aplicable; validación y archivo de evidencia antes de descarga.
- Flujo de presentación y pago con comprobante de recepción, estado, rectificativas e historial.
- UI que distinga cálculo preliminar, obligación verificada, presentada y pagada.

## Estado y límites

Este documento es una propuesta para revisión. La mitigación local inmediata deshabilita la descarga ATS inválida, advierte que la agenda y los cálculos son preliminares y evita recalcular registros marcados como presentados. No se ha desplegado ni probado con datos de producción. No existe staging disponible; la validación funcional requiere un entorno aislado con datos anonimizados y casos representativos.

## Fuentes oficiales de referencia

- SRI, obligaciones y régimen RIMPE: https://www.sri.gob.ec/web/intersri/rimpe
- SRI, IVA y periodicidad: https://www.sri.gob.ec/impuesto-al-valor-agregado-iva
- SRI, certificado de RUC y obligaciones: https://www.sri.gob.ec/o/sri-portlet-biblioteca-alfresco-internet/descargar/960ce2a0-c184-4b6a-a66c-1aa41b43377c/Gu%C3%ADa%20para%20el%20contribuyente-Actualizaci%C3%B3n%20de%20RUC%20en%20l%C3%ADnea.pdf
- SRI, ficha ATS y recursos: https://www.sri.gob.ec/web/intersri/formularios-e-instructivos1
- SRI, circular NAC-DGECCGC25-00000006 sobre tarifa general: https://www.sri.gob.ec/o/sri-portlet-biblioteca-alfresco-internet/descargar?id=236482f4-6125-42fd-b073-62c99d08233d&nombre=NAC-DGECCGC25-00000006.pdf
