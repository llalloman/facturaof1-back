from django.db import migrations, models
from django.db.models import Q
import re


def assign_platform_usernames(apps, schema_editor):
    Usuario = apps.get_model('usuarios', 'Usuario')
    AccesoPlataforma = apps.get_model('usuarios', 'AccesoPlataforma')
    platform_ids = set(
        Usuario.objects.filter(Q(rol='SUPER_ADMIN') | Q(is_superuser=True))
        .values_list('id', flat=True)
    )
    platform_ids.update(
        AccesoPlataforma.objects.filter(activa=True).values_list('usuario_id', flat=True)
    )
    primary_admin_ids = set(
        Usuario.objects.filter(Q(rol='SUPER_ADMIN') | Q(is_superuser=True))
        .values_list('id', flat=True)
    )
    prioritized_ids = sorted(primary_admin_ids) + sorted(platform_ids - primary_admin_ids)
    users_by_id = {
        usuario.id: usuario
        for usuario in Usuario.objects.filter(id__in=prioritized_ids)
    }
    used = set()
    for index, usuario_id in enumerate(prioritized_ids):
        usuario = users_by_id[usuario_id]
        if index == 0:
            alias = 'adminof1'
        else:
            alias = re.sub(r'[^a-z0-9._-]+', '', usuario.email.partition('@')[0].lower())[:40]
            alias = alias if len(alias) >= 3 else f'of1user{usuario.id}'
            alias = f'{alias}-{usuario.id}'
        while alias in used:
            alias = f'{alias}-{usuario.id}'
        usuario.login_username = alias
        usuario.save(update_fields=['login_username'])
        used.add(alias)


class Migration(migrations.Migration):

    dependencies = [('usuarios', '0006_accesoplataforma')]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='login_username',
            field=models.CharField(
                blank=True,
                help_text='Alias para acceder al panel interno de OF1 Solutions.',
                max_length=50,
                null=True,
                unique=True,
                verbose_name='usuario de acceso OF1',
            ),
        ),
        migrations.RunPython(assign_platform_usernames, migrations.RunPython.noop),
    ]
