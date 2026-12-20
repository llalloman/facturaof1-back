from decimal import Decimal

from django.db import migrations, models


def backfill_base(apps, schema_editor):
    Intent = apps.get_model('suscripciones', 'IntentoPagoPlan')
    Intent.objects.using(schema_editor.connection.alias).filter(precio_base=0).update(precio_base=models.F('monto'))


class Migration(migrations.Migration):
    dependencies = [('suscripciones', '0014_restaurar_precio_base')]

    operations = [
        migrations.AddField(model_name='intentopagoplan', name='precio_base', field=models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))),
        migrations.AddField(model_name='intentopagoplan', name='processing_fee', field=models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))),
        migrations.AddField(model_name='intentopagoplan', name='processing_fee_tax', field=models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))),
        migrations.RunPython(backfill_base, migrations.RunPython.noop),
    ]
