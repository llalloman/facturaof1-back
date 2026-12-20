from decimal import Decimal, ROUND_FLOOR

from django.db import migrations


FACTOR = Decimal('1') - Decimal('0.039') * Decimal('1.15')


def restore_base_prices(apps, schema_editor):
    Plan = apps.get_model('suscripciones', 'PlanSuscripcion')
    db = schema_editor.connection.alias
    for plan in Plan.objects.using(db).filter(precio__gt=0).iterator():
        plan.precio = (Decimal(plan.precio) * FACTOR).quantize(Decimal('0.01'), rounding=ROUND_FLOOR)
        plan.save(update_fields=['precio'], using=db)


class Migration(migrations.Migration):
    dependencies = [('suscripciones', '0013_precio_unico_pasarelas')]

    operations = [migrations.RunPython(restore_base_prices, migrations.RunPython.noop)]
