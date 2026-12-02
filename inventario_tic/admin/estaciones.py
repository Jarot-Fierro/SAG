from django.contrib import admin

from ..models.estaciones import AsignacionEstacion, ProductoAsignadoEstacion


class ProductoAsignadoEstacionInline(admin.TabularInline):
    model = ProductoAsignadoEstacion
    fields = ('producto', 'cantidad')
    extra = 0

@admin.register(AsignacionEstacion)
class AsignacionEstacionAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'establecimiento', 'destino', 'responsable', 'jefe_entrega',
        'created_by', 'created_at',
    )
    search_fields = (
        '=id', 'establecimiento__nombre', 'destino__nombre',
        'responsable__nombre', 'jefe_entrega__nombre', 'created_by__username',
    )
    list_filter = ('establecimiento', 'destino', 'jefe_entrega', 'created_at')
    list_select_related = (
        'establecimiento', 'destino', 'responsable', 'jefe_entrega', 'created_by',
    )
    readonly_fields = ('created_at',)
    date_hierarchy = 'created_at'
    inlines = (ProductoAsignadoEstacionInline,)


@admin.register(ProductoAsignadoEstacion)
class ProductoAsignadoEstacionAdmin(admin.ModelAdmin):
    list_display = ('id', 'asignacion', 'producto', 'cantidad')
    search_fields = ('=asignacion__id', 'producto__nombre', 'asignacion__responsable__nombre')
    list_filter = ('asignacion__establecimiento', 'asignacion__destino')
    list_select_related = ('asignacion', 'producto')
