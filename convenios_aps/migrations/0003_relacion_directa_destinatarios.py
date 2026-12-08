from django.db import migrations, models


def conservar_relaciones(apps, schema_editor):
    Destinatario = apps.get_model('convenios_aps', 'TipoEstablecimiento')
    Convenio = apps.get_model('convenios_aps', 'CrearConvenioAPS')
    database = schema_editor.connection.alias
    for destinatario in Destinatario.objects.using(database).select_related('categoria_destinatario').iterator():
        tipos = set(Convenio.objects.using(database).filter(
            tipo_establecimiento_id=destinatario.pk,
        ).values_list('tipo_convenio_id', flat=True))
        if destinatario.categoria_destinatario_id:
            tipos.update(destinatario.categoria_destinatario.tipos_convenio.using(database).values_list('pk', flat=True))
        destinatario.tipos_convenio.add(*tipos)


class Migration(migrations.Migration):
    dependencies = [
        ('convenios_aps', '0002_alter_historicaltipoestablecimiento_options_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='tipoestablecimiento', name='tipos_convenio',
            field=models.ManyToManyField(
                related_name='destinatarios', to='convenios_aps.tipoconvenioaps',
                verbose_name='Tipos de convenio permitidos',
            ),
        ),
        migrations.RunPython(conservar_relaciones, migrations.RunPython.noop),
    ]
