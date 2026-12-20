"""Cotización transparente de cargos de procesamiento para un medio de pago."""

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP


CENT = Decimal('0.01')


def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def quote_processing_charge(base_amount, percent, vat_percent=15):
    """Devuelve (cargo sin IVA, IVA del cargo, total) y conserva el neto base.

    El proveedor calcula su comisión sobre el total cobrado. El redondeo hacia
    arriba evita que el comercio absorba centavos de la comisión calculada.
    """
    try:
        base = money(base_amount)
        rate = Decimal(str(percent)) / 100
        vat_rate = Decimal(str(vat_percent)) / 100
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Tarifa de procesamiento inválida.') from exc
    if (not base.is_finite() or not rate.is_finite() or not vat_rate.is_finite()
            or base <= 0 or rate < 0 or vat_rate < 0 or rate * (1 + vat_rate) >= 1):
        raise ValueError('Tarifa de procesamiento fuera de rango.')
    total = (base / (1 - rate * (1 + vat_rate))).quantize(CENT, rounding=ROUND_CEILING)
    while total - money(total * rate * (1 + vat_rate)) < base:
        total += CENT
    surcharge = total - base
    charge = money(surcharge / (1 + vat_rate))
    charge_vat = surcharge - charge
    return charge, charge_vat, total
