from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from import_export import resources

from core.models.usuarios import User, HistorialAcceso
from core.standard.admin import StandardAdmin


class UserResource(resources.ModelResource):
    class Meta:
        model = User
        import_id_fields = ('username',)
        skip_unchanged = True
        report_skipped = True


@admin.register(User)
class UserAdmin(BaseUserAdmin, StandardAdmin):
    reset_password_value = 'SSA.2026'

    list_display = ('username', 'email', 'first_name', 'last_name', 'establecimiento', 'is_staff')
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'establecimiento',)
    search_fields = ('username', 'email', 'first_name', 'last_name', 'establecimiento__nombre')

    actions = ['reset_password']

    def reset_password(self, request, queryset):
        for user in queryset:
            user.set_password(self.reset_password_value)
            user.save()
        self.message_user(request, f"Se ha reseteado la contraseña de {queryset.count()} usuarios correctamente.")

    reset_password.short_description = "Resetear contraseña"

    resource_class = UserResource

    filter_horizontal = ('modulos', 'groups')
    autocomplete_fields = (
        'establecimiento',
        'funcionario',
    )

    fieldsets = (
        (None, {'fields': ('username', 'password')}),

        ('Información Personal', {
            'fields': (
                'first_name',
                'last_name',
                'email',
                'establecimiento',
                'modulos',
                'funcionario',
            )
        }),

        ('Permisos', {
            'fields': (
                'is_active',
                'is_staff',
                'is_superuser',
                'groups',
            )
        }),

        ('Fechas importantes', {
            'fields': (
                'last_login',
                'date_joined',
                'created_at',
                'updated_at',
                'created_by',
                'updated_by',
            )
        }),
    )


@admin.register(HistorialAcceso)
class HistorialAccesoAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'establecimiento', 'fecha_acceso', 'ip', 'equipo', 'navegador', 'sistema_operativo')
    list_filter = ('fecha_acceso', 'equipo', 'navegador', 'sistema_operativo', 'establecimiento')
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name', 'ip')
    readonly_fields = (
        'usuario', 'establecimiento', 'fecha_acceso', 'ip', 'equipo', 'navegador', 'version_navegador',
        'sistema_operativo')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
