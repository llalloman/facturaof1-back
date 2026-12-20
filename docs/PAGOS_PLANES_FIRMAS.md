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

El precio de los planes y firmas se guarda como total final con IVA. Los nuevos intentos de PayPhone y PagoPlux cobran el mismo precio publicado, sin recargo por medio de pago. Los pagos históricos conservan su importe original para conciliación.

El catálogo se ajusta una sola vez con las migraciones `firmas 0017` y `suscripciones 0013`: precio anterior / (1 - 0,039 × 1,15), redondeado hacia arriba al centavo. También se ajustan los precios finales de promociones de firmas; los cupones porcentuales conservan su porcentaje. El comando `actualizar_planes` y las interfaces usan los nuevos precios canónicos. Despliega el backend y ejecuta ambas migraciones antes de publicar las interfaces para evitar diferencias temporales entre el precio mostrado y el cobrado. Los intentos de pago ya creados conservan su monto original.

Precios canónicos nuevos de firmas: 7 y 15 días $8,38; 30 días $9,43; 1 año $21,99; 2 años $33,51; 3 años $45,02; 4 años $55,49; 5 años $64,92. Precios nuevos de planes: Básico mensual $13,60 y anual $136,10; Profesional mensual $26,17 y anual $261,73; Empresarial mensual $52,34 y anual $523,47. Los precios personalizados en base de datos se ajustan con la misma fórmula.
