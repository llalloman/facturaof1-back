"""Checkout y webhook PagoPlux para solicitudes públicas de firma."""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.firmas.models import FirmaPagoElectronico, SolicitudFirmaElectronica
from apps.pagos.models import PagoOnline
from apps.pagos.fees import quote_processing_charge
from apps.pagos.services import registrar_pago_firma_payphone
from apps.suscripciones.pagoplux import webhook_autenticado, referencia_pago


@transaction.atomic
def crear_pago_pagoplux_firma(solicitud):
    if not settings.PAGOPLUX_SIGNATURES_ENABLED or not all((settings.PAGOPLUX_REMAIL, settings.PAGOPLUX_RENAME, settings.PAGOPLUX_WEBHOOK_USER, settings.PAGOPLUX_WEBHOOK_SECRET)):
        raise ValueError('PagoPlux para firmas no está configurado.')
    solicitud = SolicitudFirmaElectronica.objects.select_for_update().get(pk=solicitud.pk)
    monto = Decimal(str(solicitud.sale_price or 0)).quantize(Decimal('0.01'))
    if monto <= 0:
        raise ValueError('La solicitud no tiene un valor válido para cobrar.')
    if solicitud.payments.filter(status='PAID').exists():
        raise ValueError('La solicitud ya tiene un pago confirmado.')
    fee, fee_tax, total = quote_processing_charge(
        monto, settings.PAGOPLUX_CARD_FEE_PERCENT, settings.PAYMENT_PROCESSING_FEE_VAT_PERCENT,
    )
    payment = solicitud.payments.filter(
        provider='PAGOPLUX', status='PENDING', amount=total,
        base_amount=monto, processing_fee=fee, processing_fee_tax=fee_tax,
    ).order_by('-created_at').first()
    if not payment:
        payment = FirmaPagoElectronico.objects.create(
            request=solicitud, provider='PAGOPLUX', status='PENDING',
            amount=total, base_amount=monto, processing_fee=fee, processing_fee_tax=fee_tax, currency='USD',
            client_transaction_id=f'FIRMA-PLUX-{uuid.uuid4().hex}',
        )
    return payment


@transaction.atomic
def aplicar_webhook_firma(payload):
    if payload.get('state') != 'PAGADO':
        raise ValueError('La transacción no está pagada.')
    referencia = referencia_pago(payload)
    transaccion = str(payload.get('id_transaccion') or '').strip()
    try:
        monto = Decimal(str(payload.get('amount'))).quantize(Decimal('0.01'))
    except Exception as exc:
        raise ValueError('Monto inválido.') from exc
    if not referencia.startswith('FIRMA-PLUX-') or not transaccion or not monto.is_finite():
        raise ValueError('Referencia o transacción inválida.')
    payment = FirmaPagoElectronico.objects.select_for_update().select_related('request').get(client_transaction_id=referencia, provider='PAGOPLUX')
    if payment.amount != monto or payment.currency != 'USD':
        raise ValueError('El monto o moneda no coincide.')
    if payment.status == 'PAID':
        if payment.provider_transaction_id != transaccion:
            raise ValueError('La referencia ya tiene otra transacción.')
        return payment, False
    if FirmaPagoElectronico.objects.filter(provider='PAGOPLUX', provider_transaction_id=transaccion).exclude(pk=payment.pk).exists():
        raise ValueError('Transacción ya aplicada.')
    if PagoOnline.objects.filter(provider='PAGOPLUX', provider_transaction_id=transaccion).exclude(client_transaction_id=referencia).exists():
        raise ValueError('Transacción ya aplicada a otro pago.')
    payment.status = 'PAID'
    payment.provider_transaction_id = transaccion
    payment.paid_at = timezone.now()
    payment.raw_response = {key: payload.get(key) for key in ('state', 'amount', 'id_transaccion', 'extras', 'date')}
    payment.save(update_fields=['status', 'provider_transaction_id', 'paid_at', 'raw_response', 'updated_at'])
    registrar_pago_firma_payphone(payment)
    return payment, True
