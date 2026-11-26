from django.db import migrations, models


def set_legacy_insert_default(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(
            'ALTER TABLE "automation_webhook_events" '
            'ALTER COLUMN "contract_version" SET DEFAULT \'v1\''
        )


class Migration(migrations.Migration):
    dependencies = [('automation', '0004_automationprivacyconsent_and_more')]
    operations = [
        migrations.AddField(
            model_name='automationwebhookevent', name='contract_version',
            field=models.CharField(default='v1', max_length=20, verbose_name='versión de contrato'),
        ),
        migrations.RunPython(set_legacy_insert_default, migrations.RunPython.noop),
    ]
