from django.contrib import admin

from mfa.forms.configuracion_seguridad import ConfiguracionSeguridadForm
from mfa.models.configuracion_seguridad import ConfiguracionSeguridad


@admin.register(ConfiguracionSeguridad)
class ConfiguracionSeguridadAdmin(admin.ModelAdmin):
    form = ConfiguracionSeguridadForm
    list_display = (
        'ambito', 'metodo', 'vigencia_codigo',
        'max_intentos', 'fecha_modificacion', 'modificado_por',
    )
    list_select_related = ('establecimiento', 'modificado_por')
    search_fields = ('establecimiento__nombre', 'establecimiento__alias')
    list_filter = ('metodo', ('establecimiento', admin.EmptyFieldListFilter))
    readonly_fields = ('fecha_creacion', 'fecha_modificacion', 'modificado_por')
    fieldsets = (
        ('Autenticación', {
            'fields': ('establecimiento', 'metodo'),
            'description': 'El correo requiere SMTP activo. TOTP admite Google Authenticator y Microsoft Authenticator.',
        }),
        ('Código y reenvíos', {'fields': ('vigencia_codigo', 'tiempo_reenvio', 'max_reenvios')}),
        ('Intentos y bloqueo', {'fields': ('max_intentos', 'tiempo_bloqueo')}),
        ('Auditoría', {'fields': readonly_fields}),
    )

    @admin.display(description='Establecimiento', ordering='establecimiento__nombre')
    def ambito(self, obj):
        return obj.establecimiento.nombre if obj.establecimiento_id else 'Global'

    def save_model(self, request, obj, form, change):
        obj.modificado_por = request.user
        super().save_model(request, obj, form, change)
