"""Modelos de mantenedores de convenios APS."""

from django.db import models
from django.core.validators import FileExtensionValidator

from core.standard.models import StandardModelEstablishment


class TipoConvenioAPS(StandardModelEstablishment):
    nombre = models.CharField(max_length=100, verbose_name='Nombre')

    class Meta:
        verbose_name = 'Tipo de convenio APS'
        verbose_name_plural = 'Tipos de convenio APS'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class TipoEstablecimiento(StandardModelEstablishment):
    nombre = models.CharField(max_length=100, verbose_name='Nombre')

    class Meta:
        verbose_name = 'Hospital o Institución'
        verbose_name_plural = 'Hospitales o Instituciones'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class UnidadOperativa(StandardModelEstablishment):
    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    tipo_establecimiento = models.ForeignKey(
        'convenios_aps.TipoEstablecimiento',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = 'Unidad Operativa'
        verbose_name_plural = 'Unidades Operativas'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class ArchivoConvenioAPS(StandardModelEstablishment):
    archivo = models.FileField(
        upload_to='convenios_aps/adjuntos/%Y/%m/',
        validators=[FileExtensionValidator(
            allowed_extensions=['xlsx', 'xls', 'csv', 'pdf', 'doc', 'docx'],
        )],
        verbose_name='Archivo',
    )

    class Meta:
        verbose_name = 'Archivo de convenio APS'
        verbose_name_plural = 'Archivos de convenios APS'

    def __str__(self):
        return self.archivo.name.rsplit('/', 1)[-1]
