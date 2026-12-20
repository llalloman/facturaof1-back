# Cobros de planes y firmas

Los dos productos ofrecen PayPhone y PagoPlux. El backend activa un plan o registra la venta de una firma solo después de confirmar el cobro. Las notificaciones repetidas se procesan una sola vez.

## Variables del backend

```dotenv
PAYPHONE_PLANS_ENABLED=true
PAYPHONE_PLAN_TAX_RATE=15
PAGOPLUX_PLANS_ENABLED=true
PAGOPLUX_SIGNATURES_ENABLED=true
PAGOPLUX_ENVIRONMENT=prod
PAGOPLUX_REMAIL=correo-del-comercio-en-pagoplux
PAGOPLUX_RENAME=nombre-exacto-del-comercio
PAGOPLUX_API_KEY=id-cliente-de-la-clave-api
PAGOPLUX_API_SECRET=clave-secreta-de-la-clave-api
```

PayPhone reutiliza `PAYPHONE_TOKEN`, `PAYPHONE_CONFIRM_URL` y `PAYPHONE_CURRENCY` de firmas. `PAYPHONE_STORE_ID` es opcional si el comercio tiene una sola tienda predeterminada: cuando se omite, no se envía `storeId` a la Cajita. Si el comercio tiene varias tiendas, configura el StoreID de la sucursal que debe recibir los cobros. `PAYPHONE_PLAN_TAX_RATE` es el IVA incluido en el precio final de los planes; se usa para desglosar el total enviado a PayPhone. Ajústalo si cambia la tarifa del producto.

La clave y el secreto PagoPlux deben configurarse **solo en el entorno del backend**. El navegador recibe el correo y nombre público del comercio, nunca la clave. Mantén las banderas en `false` hasta configurar el comercio, ejecutar las migraciones y hacer un cobro de prueba.

## PagoPlux

Configura un solo **URL Hook** en el comercio:

```text
https://TU_API/api/suscripciones/pagoplux/webhook/
```

Método `POST`, JSON y autenticación Basic con el ID Cliente y Clave Secreta de la credencial elegida en PagoPlux. La referencia se envía en `PayboxExtras` y también dentro de la descripción (`REF:`). El servidor comprueba referencia, proveedor, importe y transacción antes de aplicar el pago.

## Despliegue y comprobación

1. Despliega las migraciones de `firmas`, `pagos` y `suscripciones` junto con el backend y las dos interfaces.
2. Define las variables anteriores en el entorno de producción; no subas el archivo `.env` a Git.
3. Configura el URL Hook público y comprueba que responde `403` sin credenciales Basic.
4. Haz un cobro pequeño por cada pasarela y producto. Confirma en la aplicación que aparece **una** suscripción o **una** venta de firma y que el segundo webhook no genera otra.
5. Comprueba una cancelación y un importe incorrecto; ninguno debe activar el servicio.

El catálogo guarda el precio base con IVA. La transferencia de firmas usa ese importe. PayPhone y PagoPlux calculan, por cada intento nuevo, un cargo de procesamiento y el IVA de ese cargo; la cotización visible antes de pagar indica el total que recibe la pasarela. Se conserva el importe de los intentos históricos para conciliación.

Las migraciones `firmas 0018`, `suscripciones 0014` y `suscripciones 0015` no modifican la base: se conservan como nodos de compatibilidad porque ya fueron publicadas. El desglose se guarda en `PagoOnline`, que ya existe en producción. En firmas, la venta interna añade una línea de cargo de procesamiento para que su total coincida con el pago recibido. Los intentos de planes pendientes creados con el esquema anterior pueden requerir conciliación por soporte antes de iniciar otro pago. El catálogo existente en la base de datos es la fuente de los precios base; los valores actuales de referencia son firmas 7/15 días $8,38, 30 días $9,43, 1 año $21,99, 2 años $33,51, 3 años $45,02, 4 años $55,49 y 5 años $64,92; planes Básico $13,60/$136,10, Profesional $26,17/$261,73 y Empresarial $52,34/$523,47.

Las tarifas configurables son `PAYPHONE_CARD_FEE_PERCENT=5`, `PAGOPLUX_CARD_FEE_PERCENT=3.90` y `PAYMENT_PROCESSING_FEE_VAT_PERCENT=15`. Comprueba las tarifas reales contratadas antes de cobrar; el servidor calcula la comisión sobre el total de la transacción y redondea hacia arriba al centavo.

**Revisión jurídica pendiente:** la Ley Orgánica de Defensa del Consumidor (art. 50) y la resolución JPRFM-2026-048-T (art. 9) exigen el mismo precio para pago al contado y con tarjeta. Desglosar la comisión no elimina por sí solo esa obligación. No se ha validado jurídicamente este esquema.
