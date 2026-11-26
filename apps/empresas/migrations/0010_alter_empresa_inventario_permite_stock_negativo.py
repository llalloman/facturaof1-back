from django.db import migrations, models


def keep_legacy_insert_default(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(
            'ALTER TABLE "empresas_empresa" '
            'ALTER COLUMN "inventario_permite_stock_negativo" SET DEFAULT TRUE'
        )


class Migration(migrations.Migration):
    dependencies = [
        ('empresas', '0009_empresa_inventario_permite_stock_negativo'),
    ]

    operations = [
        migrations.AlterField(
            model_name='empresa',
            name='inventario_permite_stock_negativo',
            field=models.BooleanField(
                default=True,
                help_text='Company-level policy; the environment flag remains a legacy fallback.',
                verbose_name='allow negative stock',
            ),
        ),
        migrations.RunPython(keep_legacy_insert_default, migrations.RunPython.noop),
    ]
