from django.db import migrations


class Migration(migrations.Migration):
    # Conserva intactos los precios actuales del catálogo.
    dependencies = [('firmas', '0017_precio_unico_pasarelas')]
    operations = []
