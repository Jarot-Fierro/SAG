from django.db import migrations


def crear_grupo(apps, schema_editor):
    apps.get_model('auth', 'Group').objects.using(schema_editor.connection.alias).get_or_create(
        name='Editores documentales',
    )


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('edicion_documental', '0001_initial'),
    ]
    operations = [migrations.RunPython(crear_grupo, migrations.RunPython.noop)]
