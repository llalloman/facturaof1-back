from django.db import migrations, models


def set_legacy_insert_default(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(
            'ALTER TABLE "empresas_empresa" '
            'ALTER COLUMN "inventario_permite_stock_negativo" SET DEFAULT TRUE'
        )


class Migration(migrations.Migration):
    dependencies = [
        ('empresas', '0008_empresa_ruc_proveedor_facturacion_electronica'),
    ]

    operations = [
        migrations.AddField(
            model_name='empresa',
            name='inventario_permite_stock_negativo',
            field=models.BooleanField(
                default=True,
                help_text='Política por empresa; el valor global de entorno queda como compatibilidad.',
                verbose_name='permitir stock negativo',
            ),
        ),
        migrations.RunPython(set_legacy_insert_default, migrations.RunPython.noop),
    ]
