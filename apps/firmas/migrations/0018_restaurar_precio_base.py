from decimal import Decimal, ROUND_FLOOR

from django.db import migrations


FACTOR = Decimal('1') - Decimal('0.039') * Decimal('1.15')


def original_price(value):
    # Inversa exacta del redondeo hacia arriba aplicado en 0017.
    return (Decimal(value) * FACTOR).quantize(Decimal('0.01'), rounding=ROUND_FLOOR)


def restore_base_prices(apps, schema_editor):
    Price = apps.get_model('firmas', 'FirmaPrecioElectronica')
    Promotion = apps.get_model('firmas', 'FirmaPromocionElectronica')
    db = schema_editor.connection.alias
    for price in Price.objects.using(db).filter(regular_price__gt=0).iterator():
        price.regular_price = original_price(price.regular_price)
        price.save(update_fields=['regular_price', 'updated_at'], using=db)
    for promotion in Promotion.objects.using(db).filter(promotional_price__gt=0).iterator():
        promotion.promotional_price = original_price(promotion.promotional_price)
        fields = ['promotional_price', 'updated_at']
        if promotion.discount_type == 'FINAL_PRICE' and promotion.discount_value > 0:
            promotion.discount_value = original_price(promotion.discount_value)
            fields.append('discount_value')
        promotion.save(update_fields=fields, using=db)


class Migration(migrations.Migration):
    dependencies = [('firmas', '0017_precio_unico_pasarelas')]

    operations = [migrations.RunPython(restore_base_prices, migrations.RunPython.noop)]
