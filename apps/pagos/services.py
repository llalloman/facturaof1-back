import logging
import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.pagos.models import PagoConfiguracion, PagoOnline

logger = logging.getLogger(__name__)


class PagoOnlineApplicationError(Exception):
    pass


def money(value):
    return Decimal(value or 0).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _sanitize_provider_payload(payload):
    data = dict(payload or {})
    data.pop('token', None)
    return data


def _default_empresa():
    empresa_id = str(getattr(settings, 'PAYMENTS_DEFAULT_COMPANY_ID', '') or '').strip()
    from apps.empresas.models import Empresa

    if empresa_id:
        # Un ID configurado es autoritativo; no cambiar de empresa en silencio.
        if not empresa_id.isdigit():
            logger.error('PAYMENTS_DEFAULT_COMPANY_ID no es un ID numerico valido.')
            return None
        return Empresa.objects.filter(pk=empresa_id, activa=True).first()

    # El formulario pÃºblico no pertenece a un tenant. Solo usamos OF1 cuando
    # el nombre identifica exactamente una empresa activa.
    matches = list(
        Empresa.objects.filter(activa=True).filter(
            Q(razon_social__iexact='OF1 Solutions') |
            Q(razon_social__iexact='OF1 Solutions S.A.S.') |
            Q(nombre_comercial__iexact='OF1 Solutions')
        ).distinct().order_by('id')[:2]
    )
    if len(matches) != 1:
        logger.warning('No se pudo identificar una unica empresa OF1 Solutions para cobros de firmas.')
        return None
    return matches[0]


def empresa_para_solicitud_firma(solicitud):
    if getattr(solicitud, 'company_id', None):
        return solicitud.company
    customer = getattr(solicitud, 'customer', None)
    if customer and getattr(customer, 'empresa_id', None):
        return customer.empresa
    return _default_empresa()


def obtener_configuracion(empresa):
    if not empresa:
        raise PagoOnlineApplicationError('No se encontró empresa destino para aplicar el pago.')
    config = PagoConfiguracion.objects.filter(empresa=empresa, activo=True).select_related(
        'empresa',
        'cuenta_payphone',
        'caja_ventas',
        'usuario_ventas',
        'establecimiento_fiscal',
        'punto_emision_fiscal',
    ).first()
    if not config:
        raise PagoOnlineApplicationError('No existe configuración de pagos online para la empresa destino.')
    return config


def validar_cuenta_pago(config, cuenta, label='cuenta bancaria'):
    if not cuenta:
        raise PagoOnlineApplicationError(f'Selecciona la {label} para registrar el cobro.')
    if cuenta.empresa_id != config.empresa_id:
        raise PagoOnlineApplicationError(f'La {label} no pertenece a la empresa del pago.')
    if not cuenta.activa:
        raise PagoOnlineApplicationError(f'La {label} está inactiva.')
    return cuenta


def _tipo_identificacion_cliente(solicitud):
    if solicitud.identification_type == 'RUC':
        return '04'
    if solicitud.identification_type == 'PASAPORTE':
        return '06'
    return '05'


def obtener_o_crear_cliente_firma(empresa, solicitud):
    from apps.clientes.models import Cliente

    razon_social = solicitud.business_name or solicitud.full_name or solicitud.identification
    defaults = {
        'tipo_identificacion': _tipo_identificacion_cliente(solicitud),
        'razon_social': razon_social[:300],
        'email': solicitud.email or '',
        'telefono': solicitud.phone or '',
        'celular': solicitud.phone or '',
        'direccion': solicitud.address or '',
        'activo': True,
    }
    cliente, created = Cliente.objects.get_or_create(
        empresa=empresa,
        identificacion=solicitud.identification,
        defaults=defaults,
    )
    updates = []
    for field, value in defaults.items():
        if value and getattr(cliente, field) != value:
            setattr(cliente, field, value)
            updates.append(field)
    if updates:
        updates.append('fecha_modificacion')
        cliente.save(update_fields=updates)
    if not getattr(solicitud, 'customer_id', None):
        solicitud.customer = cliente
        solicitud.save(update_fields=['customer', 'updated_at'])
    return cliente


def _get_or_create_service_product(empresa, code, name, price, aplica_iva=True):
    from apps.productos.models import Producto

    producto, created = Producto.objects.get_or_create(
        empresa=empresa,
        codigo_principal=code,
        defaults={
            'tipo': Producto.TipoChoices.SERVICIO,
            'nombre': name,
            'descripcion': name,
            'precio': money(price),
            'costo': Decimal('0.00'),
            'aplica_iva': aplica_iva,
            'porcentaje_iva': '4' if aplica_iva else '0',
            'maneja_inventario': False,
            'stock_actual': Decimal('0.00'),
            'stock_minimo': Decimal('0.00'),
            'activo': True,
        },
    )
    changed = False
    if producto.tipo != Producto.TipoChoices.SERVICIO:
        producto.tipo = Producto.TipoChoices.SERVICIO
        changed = True
    if producto.maneja_inventario:
        producto.maneja_inventario = False
        changed = True
    if not producto.activo:
        producto.activo = True
        changed = True
    if changed:
        producto.save(update_fields=['tipo', 'maneja_inventario', 'activo', 'fecha_modificacion'])
    return producto


def producto_firma(config, solicitud):
    from apps.firmas.models import FirmaPrecioElectronica

    price_catalog = getattr(solicitud, 'price_catalog', None)
    if not price_catalog and getattr(solicitud, 'validity', None):
        price_catalog = FirmaPrecioElectronica.objects.filter(validity=solicitud.validity).first()

    if price_catalog and getattr(price_catalog, 'producto_erp_id', None):
        producto = price_catalog.producto_erp
        if producto.empresa_id != config.empresa_id:
            raise PagoOnlineApplicationError('El producto ERP de la vigencia de firma no pertenece a la empresa destino.')
        if not producto.activo:
            raise PagoOnlineApplicationError('El producto ERP de la vigencia de firma está inactivo.')
        return producto
    raise PagoOnlineApplicationError(
        'Configura el producto ERP en la vigencia de firma antes de aplicar el pago.'
    )

def _apertura_caja(config):
    from apps.ventas.models import AperturaCaja, Caja

    if not config.caja_ventas_id:
        raise PagoOnlineApplicationError('Configura la caja para registrar ventas online.')
    if not config.usuario_ventas_id:
        raise PagoOnlineApplicationError('Configura el usuario para registrar ventas online.')
    if config.caja_ventas.empresa_id != config.empresa_id:
        raise PagoOnlineApplicationError('La caja configurada no pertenece a la empresa del pago.')
    # La función se ejecuta dentro de una transacción de aplicación de pago.
    # Bloquear la caja evita dos aperturas activas ante callbacks concurrentes.
    caja = Caja.objects.select_for_update().get(pk=config.caja_ventas_id)
    apertura = AperturaCaja.objects.filter(caja=caja, estado=AperturaCaja.EstadoChoices.ABIERTA).first()
    if apertura:
        return apertura
    return AperturaCaja.objects.create(
        caja=caja,
        usuario=config.usuario_ventas,
        estado=AperturaCaja.EstadoChoices.ABIERTA,
        monto_apertura=Decimal('0.00'),
        observaciones='Apertura automática para pagos online.',
    )


def _linea(producto, cantidad, subtotal, iva, total, precio_unitario=None, descuento=Decimal('0.00')):
    return {
        'producto': producto,
        'cantidad': Decimal(str(cantidad)),
        'precio_unitario': Decimal(str(precio_unitario if precio_unitario is not None else subtotal)).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP),
        'descuento': money(descuento),
        'subtotal': money(subtotal),
        'iva': money(iva),
        'total': money(total),
        'costo_unitario': Decimal('0.000000'),
        'bodega': None,
    }


def _subtotales_por_iva(lineas):
    subtotal_0 = subtotal_12 = subtotal_15 = Decimal('0.00')
    for linea in lineas:
        producto = linea['producto']
        subtotal = money(linea['subtotal'])
        if getattr(producto, 'porcentaje_iva', '') == '4':
            subtotal_15 += subtotal
        elif getattr(producto, 'porcentaje_iva', '') in ('2',):
            subtotal_12 += subtotal
        else:
            subtotal_0 += subtotal
    return money(subtotal_0), money(subtotal_12), money(subtotal_15)


@transaction.atomic
def aplicar_pago_firma_a_ventas(pago_online, firma_payment, *, cuenta_bancaria=None, forma_pago=None, usuario=None):
    from apps.firmas.models import FirmaPagoElectronico
    from apps.ventas.models import DetalleVenta, PagoVenta, Venta
    from apps.ventas.finance import confirmar_pago_venta, registrar_finanzas_venta

    # El callback del proveedor y el reintento administrativo pueden llegar
    # simultáneamente. El pago es la clave de idempotencia de este efecto.
    pago_online = PagoOnline.objects.select_for_update().get(pk=pago_online.pk)
    firma_payment = FirmaPagoElectronico.objects.select_for_update().select_related('request').get(pk=firma_payment.pk)
    if pago_online.applied_at and pago_online.venta_id:
        return pago_online

    solicitud = firma_payment.request
    empresa = pago_online.empresa or empresa_para_solicitud_firma(solicitud)
    if empresa and pago_online.empresa_id != empresa.id:
        pago_online.empresa = empresa
        pago_online.save(update_fields=['empresa', 'updated_at'])
    config = obtener_configuracion(empresa)
    if not config.auto_generar_venta_firmas:
        raise PagoOnlineApplicationError('La generación automática de ventas para firmas está desactivada.')
    cuenta_cobro = cuenta_bancaria or config.cuenta_payphone
    cuenta_label = 'cuenta bancaria seleccionada' if cuenta_bancaria else 'cuenta bancaria PayPhone'
    validar_cuenta_pago(config, cuenta_cobro, cuenta_label)

    cliente = obtener_o_crear_cliente_firma(config.empresa, solicitud)
    apertura = _apertura_caja(config)
    firma_product = producto_firma(config, solicitud)
    from apps.firmas.pricing import split_tax

    final_amount = money(firma_payment.base_amount)
    final_subtotal = money(solicitud.subtotal_without_tax or split_tax(final_amount, solicitud.tax_rate)[0])
    final_tax = money(solicitud.tax_amount or (final_amount - final_subtotal))
    regular_amount = money(solicitud.regular_price or final_amount)
    regular_subtotal, _regular_tax = split_tax(regular_amount, solicitud.tax_rate)
    discount_subtotal = money(max(Decimal('0.00'), regular_subtotal - final_subtotal))
    lineas = [
        _linea(
            firma_product,
            Decimal('1.00'),
            regular_subtotal,
            final_tax,
            final_amount,
            precio_unitario=regular_subtotal,
            descuento=discount_subtotal,
        )
    ]
    if pago_online.processing_fee or pago_online.processing_fee_tax:
        cargo = _get_or_create_service_product(
            config.empresa, 'OF1-CARGO-PASARELA', 'Cargo de procesamiento de pago',
            pago_online.processing_fee, aplica_iva=bool(pago_online.processing_fee_tax),
        )
        lineas.append(_linea(
            cargo, Decimal('1.00'), pago_online.processing_fee,
            pago_online.processing_fee_tax,
            money(pago_online.processing_fee + pago_online.processing_fee_tax),
        ))

    subtotal = money(sum((linea['subtotal'] for linea in lineas), Decimal('0.00')))
    iva = money(sum((linea['iva'] for linea in lineas), Decimal('0.00')))
    descuento = money(sum((linea['descuento'] for linea in lineas), Decimal('0.00')))
    total = money(subtotal - descuento + iva)
    subtotal_0, subtotal_12, subtotal_15 = _subtotales_por_iva(lineas)

    venta = Venta.objects.create(
        empresa=config.empresa,
        numero_venta=f"V-{uuid.uuid4().hex[:8].upper()}",
        caja=config.caja_ventas,
        apertura_caja=apertura,
        usuario=config.usuario_ventas,
        establecimiento_fiscal=config.establecimiento_fiscal,
        punto_emision_fiscal=config.punto_emision_fiscal,
        cliente=cliente,
        tipo_venta=Venta.TipoVentaChoices.MOSTRADOR,
        estado=Venta.EstadoChoices.COMPLETADA,
        subtotal=subtotal,
        descuento=descuento,
        subtotal_0=subtotal_0,
        subtotal_12=subtotal_12,
        subtotal_15=subtotal_15,
        iva=iva,
        total=total,
        genera_factura=False,
        observaciones=(
            f'Venta generada por pago de firma {solicitud.request_number}. '
            f'Método: {pago_online.get_metodo_display()}. '
            f'Precio normal con IVA: ${regular_amount}. '
            f'Descuento antes de IVA: ${discount_subtotal}. '
            f'Ahorro total con IVA: ${money(regular_amount - final_amount)}. '
            f'Recargo transacción registrado en PagoOnline: ${pago_online.processing_fee} + IVA ${pago_online.processing_fee_tax}.'
        ),
        fecha_venta=firma_payment.paid_at or pago_online.confirmed_at or timezone.now(),
    )
    for linea in lineas:
        DetalleVenta.objects.create(venta=venta, **linea)

    pago_venta = PagoVenta.objects.create(
        venta=venta,
        forma_pago=forma_pago or PagoVenta.FormaPagoChoices.TARJETA_CREDITO,
        cuenta_bancaria=cuenta_cobro,
        monto=pago_online.total_amount,
        referencia=pago_online.client_transaction_id,
        estado_pago=PagoVenta.EstadoPagoChoices.PENDIENTE,
        fecha_pago=firma_payment.paid_at or pago_online.confirmed_at or timezone.now(),
    )
    registrar_finanzas_venta(venta)
    movimiento = confirmar_pago_venta(
        pago_venta,
        cuenta=cuenta_cobro,
        fecha_pago=firma_payment.paid_at or pago_online.confirmed_at or timezone.now(),
        referencia=pago_online.client_transaction_id,
        usuario=usuario or config.usuario_ventas,
    )
    pago_online.mark_applied(venta=venta, pago_venta=pago_venta, movimiento=movimiento)
    return pago_online


@transaction.atomic
def registrar_pago_firma_transferencia(solicitud, *, cuenta_bancaria, amount=None, fecha_pago=None, referencia='', observacion='', usuario=None):
    from apps.firmas.models import FirmaPagoElectronico
    from apps.ventas.models import PagoVenta

    # Un doble clic o reintento del administrador no debe crear otra venta.
    solicitud = type(solicitud).objects.select_for_update().get(pk=solicitud.pk)
    empresa = empresa_para_solicitud_firma(solicitud)
    config = obtener_configuracion(empresa)
    validar_cuenta_pago(config, cuenta_bancaria, 'cuenta bancaria seleccionada')
    fecha_confirmacion = fecha_pago or timezone.now()
    monto = money(amount if amount is not None else solicitud.sale_price)
    if monto <= 0:
        raise PagoOnlineApplicationError('El valor recibido debe ser mayor a cero.')
    pago_existente = solicitud.payments.select_for_update().filter(
        provider=FirmaPagoElectronico.Provider.TRANSFERENCIA,
        status=FirmaPagoElectronico.Estado.PAID,
    ).order_by('-created_at').first()
    if pago_existente:
        if money(pago_existente.base_amount) != monto:
            raise PagoOnlineApplicationError('La solicitud ya tiene un pago por transferencia con un valor diferente.')
        pago_online_existente = PagoOnline.objects.select_for_update().filter(
            client_transaction_id=pago_existente.client_transaction_id,
        ).first()
        if pago_online_existente and not pago_online_existente.applied_at:
            try:
                aplicar_pago_firma_a_ventas(
                    pago_online_existente,
                    pago_existente,
                    cuenta_bancaria=cuenta_bancaria,
                    forma_pago=PagoVenta.FormaPagoChoices.TRANSFERENCIA,
                    usuario=usuario,
                )
            except Exception as exc:
                logger.exception('No se pudo reintentar aplicación de transferencia. pago_online_id=%s', pago_online_existente.id)
                pago_online_existente.mark_application_error(exc)
        return pago_existente, pago_online_existente
    reference = (referencia or '').strip() or f'TRANSFERENCIA-{solicitud.request_number or solicitud.id}'
    client_transaction_id = f'FIRMA-TRF-{solicitud.request_number or solicitud.id}-{uuid.uuid4().hex[:8]}'

    firma_payment = FirmaPagoElectronico.objects.create(
        request=solicitud,
        provider=FirmaPagoElectronico.Provider.TRANSFERENCIA,
        status=FirmaPagoElectronico.Estado.PAID,
        amount=monto,
        base_amount=monto,
        processing_fee=Decimal('0.00'),
        processing_fee_tax=Decimal('0.00'),
        currency='USD',
        client_transaction_id=client_transaction_id,
        provider_transaction_id=reference,
        authorization_code=reference,
        raw_request={
            'cuenta_bancaria_id': cuenta_bancaria.id,
            'referencia': reference,
            'observacion': observacion,
            'confirmed_by_user_id': getattr(usuario, 'id', None),
        },
        raw_response={},
        paid_at=fecha_confirmacion,
    )
    pago_online = PagoOnline.objects.create(
        empresa=empresa,
        origen=PagoOnline.Origen.FIRMA,
        origen_id=str(solicitud.id),
        provider=PagoOnline.Provider.TRANSFERENCIA,
        metodo=PagoOnline.Metodo.TRANSFERENCIA,
        estado=PagoOnline.Estado.APPROVED,
        currency='USD',
        base_amount=monto,
        processing_fee=Decimal('0.00'),
        processing_fee_tax=Decimal('0.00'),
        total_amount=monto,
        client_transaction_id=client_transaction_id,
        provider_transaction_id=reference,
        authorization_code=reference,
        raw_request={
            'cuenta_bancaria_id': cuenta_bancaria.id,
            'referencia': reference,
            'observacion': observacion,
            'confirmed_by_user_id': getattr(usuario, 'id', None),
        },
        raw_response={},
        confirmed_at=fecha_confirmacion,
        metadata={
            'request_number': solicitud.request_number,
            'request_model': 'firmas.SolicitudFirmaElectronica',
            'payment_model': 'firmas.FirmaPagoElectronico',
            'payment_id': firma_payment.id,
            'manual_transfer': True,
        },
    )
    try:
        aplicar_pago_firma_a_ventas(
            pago_online,
            firma_payment,
            cuenta_bancaria=cuenta_bancaria,
            forma_pago=PagoVenta.FormaPagoChoices.TRANSFERENCIA,
            usuario=usuario,
        )
    except Exception as exc:
        logger.exception('No se pudo aplicar pago por transferencia de firma a ventas. pago_online_id=%s', pago_online.id)
        pago_online.mark_application_error(exc)
    return firma_payment, pago_online


def registrar_pago_firma_payphone(firma_payment):
    solicitud = firma_payment.request
    empresa = empresa_para_solicitud_firma(solicitud)
    estado = PagoOnline.Estado.APPROVED if firma_payment.status == 'PAID' else PagoOnline.Estado.PENDING
    if firma_payment.status == 'FAILED':
        estado = PagoOnline.Estado.FAILED
    elif firma_payment.status == 'CANCELLED':
        estado = PagoOnline.Estado.CANCELLED

    pago_online, _created = PagoOnline.objects.update_or_create(
        client_transaction_id=firma_payment.client_transaction_id,
        defaults={
            'empresa': empresa,
            'origen': PagoOnline.Origen.FIRMA,
            'origen_id': str(solicitud.id),
            'provider': firma_payment.provider,
            'metodo': PagoOnline.Metodo.PAYPHONE if firma_payment.provider == 'PAYPHONE' else PagoOnline.Metodo.TARJETA_CREDITO,
            'estado': estado,
            'currency': firma_payment.currency,
            'base_amount': firma_payment.base_amount,
            'processing_fee': firma_payment.processing_fee,
            'processing_fee_tax': firma_payment.processing_fee_tax,
            'total_amount': firma_payment.amount,
            'provider_transaction_id': firma_payment.provider_transaction_id or '',
            'authorization_code': firma_payment.authorization_code or '',
            'raw_request': _sanitize_provider_payload(firma_payment.raw_request),
            'raw_response': firma_payment.raw_response or {},
            'error_message': firma_payment.error_message or '',
            'confirmed_at': firma_payment.paid_at,
            'metadata': {
                'request_number': solicitud.request_number,
                'request_model': 'firmas.SolicitudFirmaElectronica',
                'payment_model': 'firmas.FirmaPagoElectronico',
                'payment_id': firma_payment.id,
            },
        },
    )
    if firma_payment.status == 'PAID' and not pago_online.applied_at:
        try:
            aplicar_pago_firma_a_ventas(pago_online, firma_payment)
        except Exception as exc:
            logger.exception('No se pudo aplicar pago online de firma a ventas. pago_online_id=%s', pago_online.id)
            pago_online.mark_application_error(exc)
    return pago_online


def registrar_pago_suscripcion_aprobado(pago_suscripcion, *, client_transaction_id, provider='PAYPHONE', raw_response=None):
    suscripcion = pago_suscripcion.suscripcion
    empresa = suscripcion.empresa
    pago_online, _created = PagoOnline.objects.update_or_create(
        client_transaction_id=client_transaction_id,
        defaults={
            'empresa': empresa,
            'origen': PagoOnline.Origen.SUSCRIPCION,
            'origen_id': str(suscripcion.id),
            'provider': provider,
            'metodo': PagoOnline.Metodo.PAYPHONE,
            'estado': PagoOnline.Estado.APPROVED,
            'currency': 'USD',
            'base_amount': pago_suscripcion.monto,
            'total_amount': pago_suscripcion.monto,
            'pago_suscripcion': pago_suscripcion,
            'raw_response': raw_response or {},
            'confirmed_at': timezone.now(),
            'metadata': {
                'subscription_id': suscripcion.id,
                'subscription_payment_id': pago_suscripcion.id,
            },
        },
    )
    if pago_suscripcion.estado != 'APROBADO':
        pago_suscripcion.metodo = 'TARJETA'
        pago_suscripcion.referencia = client_transaction_id
        pago_suscripcion.aprobar()
    return pago_online
