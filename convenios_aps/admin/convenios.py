from django.contrib import admin

from core.standard.admin import StandardAdmin
from ..models import CrearConvenioAPS


@admin.register(CrearConvenioAPS)
class CrearConvenioAPSAdmin(StandardAdmin):
    list_display = (
        'id', 'tipo_convenio', 'tipo_establecimiento',
        'nombre_contacto', 'correo_electronico',
        'numero_telefono', 'establecimiento',
    )
    list_display_links = ('id', 'nombre_contacto')
    search_fields = (
        'nombre_contacto', 'correo_electronico', 'numero_telefono',
        'tipo_convenio__nombre', 
        'tipo_establecimiento__nombre', 
    )
    list_filter = (
        'tipo_convenio', 'tipo_establecimiento',
        'establecimiento', 'is_active',
    )
    autocomplete_fields = (
        'tipo_convenio', 'tipo_establecimiento',
        'archivos',
    )
    list_select_related = (
        'tipo_convenio', 'tipo_establecimiento',
        'establecimiento',
    )
    ordering = ('-updated_at',)
