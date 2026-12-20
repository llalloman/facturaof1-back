from decimal import Decimal, ROUND_CEILING

from django.db import migrations


COMMISSION_FACTOR = Decimal('1') - Decimal('0.039') * Decimal('1.15')
CURRENT_CANONICAL_PRICES = {
    'BASICO-MENSUAL': Decimal('13.60'),
    'BASICO-ANUAL': Decimal('136.10'),
    'PROFESIONAL-MENSUAL': Decimal('26.17'),
    'PROFESIONAL-ANUAL': Decimal('261.73'),
    'EMPRESARIAL-MENSUAL': Decimal('52.34'),
    'EMPRESARIAL-ANUAL': Decimal('523.47'),
}


def update_prices(apps, schema_editor):
    Plan = apps.get_model('suscripciones', 'PlanSuscripcion')
    db = schema_editor.connection.alias
    for plan in Plan.objects.using(db).filter(precio__gt=0).iterator():
        if plan.precio == CURRENT_CANONICAL_PRICES.get(plan.codigo):
            continue
        plan.precio = (Decimal(plan.precio) / COMMISSION_FACTOR).quantize(Decimal('0.01'), rounding=ROUND_CEILING)
        plan.save(update_fields=['precio'], using=db)


class Migration(migrations.Migration):
    dependencies = [('suscripciones', '0012_intentopagoplan_and_more')]

    operations = [migrations.RunPython(update_prices, migrations.RunPython.noop)]
