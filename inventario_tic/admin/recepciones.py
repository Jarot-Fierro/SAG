from django.contrib import admin

from ..models import RecepcionProducto, AjusteRecepcionProducto


class ConsultaRecepcionAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RecepcionProducto)
class RecepcionProductoAdmin(ConsultaRecepcionAdmin):
    list_display = ('id', 'producto', 'cantidad_inicial', 'cantidad_registrada', 'contrato', 'establecimiento', 'created_at')
    search_fields = ('producto', 'contrato__nombre')
    list_filter = ('establecimiento', 'contrato', 'created_at')
    list_select_related = ('establecimiento', 'contrato')


@admin.register(AjusteRecepcionProducto)
class AjusteRecepcionProductoAdmin(ConsultaRecepcionAdmin):
    list_display = ('id', 'recepcion', 'cantidad_anterior', 'cantidad_nueva', 'created_by', 'created_at')
    search_fields = ('recepcion__producto', 'motivo')
    list_filter = ('recepcion__establecimiento', 'created_at')
    list_select_related = ('recepcion', 'created_by')
