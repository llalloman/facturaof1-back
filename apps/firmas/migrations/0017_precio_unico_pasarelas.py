from decimal import Decimal, ROUND_CEILING

from django.db import migrations


# Tarifa contractual PagoPlux para crédito: 3,90 % más IVA 15 %.
# Se aplica al catálogo completo; el checkout no añade cargos por medio de pago.
COMMISSION_FACTOR = Decimal('1') - Decimal('0.039') * Decimal('1.15')


def gross_up(value):
    return (Decimal(value) / COMMISSION_FACTOR).quantize(Decimal('0.01'), rounding=ROUND_CEILING)


def update_prices(apps, schema_editor):
    Price = apps.get_model('firmas', 'FirmaPrecioElectronica')
    Promotion = apps.get_model('firmas', 'FirmaPromocionElectronica')
    db = schema_editor.connection.alias
    for price in Price.objects.using(db).filter(regular_price__gt=0).iterator():
        price.regular_price = gross_up(price.regular_price)
        price.save(update_fields=['regular_price', 'updated_at'], using=db)
    for promotion in Promotion.objects.using(db).filter(promotional_price__gt=0).iterator():
        promotion.promotional_price = gross_up(promotion.promotional_price)
        fields = ['promotional_price', 'updated_at']
        if promotion.discount_type == 'FINAL_PRICE':
            promotion.discount_value = gross_up(promotion.discount_value)
            fields.append('discount_value')
        promotion.save(update_fields=fields, using=db)


class Migration(migrations.Migration):
    dependencies = [('firmas', '0016_alter_firmapagoelectronico_provider')]

    operations = [migrations.RunPython(update_prices, migrations.RunPython.noop)]
