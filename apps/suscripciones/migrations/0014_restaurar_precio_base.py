from django.db import migrations


class Migration(migrations.Migration):
    # Conserva intactos los precios actuales del catálogo.
    dependencies = [('suscripciones', '0013_precio_unico_pasarelas')]
    operations = []
