from django.contrib import admin

from core.standard.admin import StandardAdmin
from ..models import (
    ArchivoConvenioAPS, TipoConvenioAPS,
    TipoEstablecimiento,
)


@admin.register(TipoConvenioAPS)
class TipoConvenioAPSAdmin(StandardAdmin):
    list_display = ('id', 'nombre', 'establecimiento')
    list_display_links = ('nombre',)
    search_fields = ('nombre',)
    list_filter = ('establecimiento', 'is_active')
    ordering = ('nombre',)
    list_select_related = ('establecimiento',)


@admin.register(TipoEstablecimiento)
class TipoEstablecimientoAdmin(StandardAdmin):
    list_display = ('id', 'nombre', 'establecimiento')
    list_display_links = ('nombre',)
    search_fields = ('nombre',)
    list_filter = ('tipos_convenio', 'establecimiento', 'is_active')
    ordering = ('nombre',)
    filter_horizontal = ('tipos_convenio',)
    list_select_related = ('establecimiento',)


@admin.register(ArchivoConvenioAPS)
class ArchivoConvenioAPSAdmin(StandardAdmin):
    list_display = ('id', 'archivo', 'establecimiento')
    list_display_links = ('archivo',)
    search_fields = ('archivo',)
    list_filter = ('establecimiento', 'is_active')
    ordering = ('-updated_at',)
    list_select_related = ('establecimiento',)
