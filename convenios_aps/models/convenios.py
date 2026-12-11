from django.db import models

from core.standard.models import StandardModelEstablishment


class CrearConvenioAPS(StandardModelEstablishment):
    tipo_establecimiento = models.ForeignKey(
        'convenios_aps.TipoEstablecimiento',
        on_delete=models.PROTECT,
        related_name='convenios',
        verbose_name='Hospital o municipalidad',
    )
    tipo_convenio = models.ForeignKey(
        'convenios_aps.TipoConvenioAPS',
        on_delete=models.PROTECT,
        related_name='convenios',
        verbose_name='Tipo de convenio',
    )
    nombre_contacto = models.CharField(max_length=255, verbose_name='Nombre de contacto')
    correo_electronico = models.EmailField(verbose_name='Correo electrónico')
    numero_telefono = models.CharField(max_length=30, verbose_name='Número de teléfono')
    documento_principal = models.TextField(
        blank=True,
        default='',
        verbose_name='Documento principal',
        help_text='Contenido HTML del documento principal del convenio.',
    )
    word = models.OneToOneField(
        'edicion_documental.WordPiloto', on_delete=models.PROTECT, null=True, blank=True,
        related_name='convenio_aps',
    )
    archivos = models.ManyToManyField(
        'convenios_aps.ArchivoConvenioAPS',
        related_name='convenios',
        blank=True,
        verbose_name='Archivos adjuntos',
    )

    class Meta:
        verbose_name = 'Convenio APS'
        verbose_name_plural = 'Convenios APS'
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.tipo_convenio} - {self.nombre_contacto}'
