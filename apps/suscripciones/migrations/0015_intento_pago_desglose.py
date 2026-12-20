from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('suscripciones', '0014_restaurar_precio_base')]

    # El desglose se guarda en PagoOnline, cuyas columnas ya existen en producción.
    operations = []
