"""Aplicación idempotente de notificaciones PagoPlux para planes."""

import base64
import binascii
import hmac
import re
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from datetime import timedelta

from .models import IntentoPagoPlan, Pago, Suscripcion


def referencia_pago(payload):
    """PagoPlux puede devolver la referencia en extras o en el detalle visible."""
    extras = str(payload.get('extras') or '').strip()
    if extras:
        return extras
    match = re.search(r'\bREF:([A-Za-z0-9-]{8,80})\b', str(payload.get('detail') or ''))
    return match.group(1) if match else ''


def webhook_autenticado(header):
    expected_user = settings.PAGOPLUX_WEBHOOK_USER
    expected_secret = settings.PAGOPLUX_WEBHOOK_SECRET
    if not expected_user or not expected_secret or not header.startswith('Basic '):
        return False
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode('utf-8')
        username, secret = decoded.split(':', 1)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False
    return hmac.compare_digest(username, expected_user) and hmac.compare_digest(secret, expected_secret)


@transaction.atomic
def aplicar_webhook_pago_plan(payload, *, proveedor='PAGOPLUX'):
    if payload.get('state') != 'PAGADO':
        raise ValueError('La transacción no está pagada.')
    try:
        intent_id = UUID(referencia_pago(payload))
        monto = Decimal(str(payload.get('amount'))).quantize(Decimal('0.01'))
    except (ValueError, TypeError, InvalidOperation) as exc:
        raise ValueError('Referencia o monto inválidos.') from exc
    transaccion = str(payload.get('id_transaccion') or '').strip()
    if not transaccion or len(transaccion) > 100 or not monto.is_finite() or monto <= 0:
        raise ValueError('Transacción o monto inválidos.')

    intento = IntentoPagoPlan.objects.select_for_update().select_related('empresa', 'plan').get(pk=intent_id)
    if intento.proveedor != proveedor or intento.moneda != 'USD' or intento.monto != monto:
        raise ValueError('El proveedor, la moneda o el monto no coinciden con la intención.')
    if intento.estado == IntentoPagoPlan.Estado.APROBADO:
        if intento.transaccion_proveedor != transaccion:
            raise ValueError('La intención ya fue pagada con otra transacción.')
        return intento, False
    if intento.estado != IntentoPagoPlan.Estado.PENDIENTE:
        raise ValueError('La intención no está pendiente.')
    if IntentoPagoPlan.objects.filter(transaccion_proveedor=transaccion).exclude(pk=intento.pk).exists():
        raise ValueError('La transacción ya fue aplicada a otra intención.')
    from apps.pagos.models import PagoOnline
    if PagoOnline.objects.filter(provider=proveedor, provider_transaction_id=transaccion).exclude(client_transaction_id=str(intento.id)).exists():
        raise ValueError('La transacción ya fue aplicada a otro pago.')
    pago_online = PagoOnline.objects.select_for_update().filter(client_transaction_id=str(intento.id)).first()
    if pago_online and (pago_online.provider != proveedor or pago_online.total_amount != monto
                       or pago_online.estado != PagoOnline.Estado.PENDING):
        raise ValueError('El registro del pago pendiente no coincide con la intención.')

    # Bloquear la empresa serializa compras simultáneas de distintos planes.
    from apps.empresas.models import Empresa
    Empresa.objects.select_for_update().get(pk=intento.empresa_id)
    Suscripcion.objects.filter(
        empresa_id=intento.empresa_id,
        estado__in=[Suscripcion.EstadoChoices.ACTIVA, Suscripcion.EstadoChoices.PRUEBA,
                    Suscripcion.EstadoChoices.SUSPENDIDA, Suscripcion.EstadoChoices.VENCIDA],
    ).update(estado=Suscripcion.EstadoChoices.CANCELADA, auto_renovar=False)
    ahora = timezone.now()
    suscripcion = Suscripcion.objects.create(
        empresa=intento.empresa, plan=intento.plan,
        fecha_inicio=ahora, fecha_fin=ahora + timedelta(days=intento.plan.get_dias_periodo()),
        fecha_proximo_pago=ahora + timedelta(days=intento.plan.get_dias_periodo()),
        estado=Suscripcion.EstadoChoices.ACTIVA, auto_renovar=False,
    )
    pago = Pago.objects.create(
        suscripcion=suscripcion, monto=intento.monto, tipo=Pago.TipoPagoChoices.NUEVA,
        metodo=Pago.MetodoPagoChoices.TARJETA, estado=Pago.EstadoPagoChoices.APROBADO,
        referencia=transaccion, fecha_aprobacion=ahora,
    )
    metodo = (PagoOnline.Metodo.PAYPHONE if proveedor == 'PAYPHONE' else
              PagoOnline.Metodo.TARJETA_DEBITO if str(payload.get('cardType') or '').lower() == 'debit'
              else PagoOnline.Metodo.TARJETA_CREDITO)
    payment_values = {
        'empresa': intento.empresa, 'origen': PagoOnline.Origen.SUSCRIPCION,
        'origen_id': str(suscripcion.id), 'provider': proveedor,
        'metodo': metodo, 'estado': PagoOnline.Estado.APPROVED, 'currency': 'USD',
        'total_amount': intento.monto, 'provider_transaction_id': transaccion,
        'pago_suscripcion': pago, 'confirmed_at': ahora, 'applied_at': ahora,
        'raw_response': {key: payload.get(key) for key in ('state', 'amount', 'id_transaccion', 'extras', 'date')},
    }
    if pago_online:
        for field, value in payment_values.items():
            setattr(pago_online, field, value)
        pago_online.save(update_fields=[*payment_values.keys(), 'updated_at'])
    else:
        PagoOnline.objects.create(
            client_transaction_id=str(intento.id), base_amount=intento.monto,
            processing_fee=Decimal('0.00'), processing_fee_tax=Decimal('0.00'),
            **payment_values,
        )
    intento.estado = IntentoPagoPlan.Estado.APROBADO
    intento.transaccion_proveedor = transaccion
    intento.suscripcion = suscripcion
    intento.pago = pago
    intento.fecha_aprobacion = ahora
    intento.save(update_fields=['estado', 'transaccion_proveedor', 'suscripcion', 'pago', 'fecha_aprobacion'])
    if not intento.empresa.activa:
        intento.empresa.activa = True
        intento.empresa.save(update_fields=['activa'])
    return intento, True
