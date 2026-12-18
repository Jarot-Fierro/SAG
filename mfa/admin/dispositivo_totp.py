from django.contrib import admin
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from core.models import User
from mfa.models import DispositivoTOTP, EventoSeguridad


@admin.register(DispositivoTOTP)
class DispositivoTOTPAdmin(admin.ModelAdmin):
    actions = None
    list_display = ('cuenta', 'establecimiento', 'estado', 'fecha_confirmacion', 'ultimo_uso', 'intentos')
    list_select_related = ('usuario__establecimiento',)
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name', 'usuario__email')
    list_filter = ('usuario__establecimiento', ('fecha_confirmacion', admin.EmptyFieldListFilter))
    readonly_fields = (
        'cuenta', 'establecimiento', 'estado', 'fecha_creacion', 'registro_expira',
        'fecha_confirmacion', 'ultimo_uso', 'intentos', 'bloqueado_hasta',
    )
    fields = readonly_fields
    delete_confirmation_template = 'admin/mfa/dispositivototp/desvincular.html'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        if not self.has_view_permission(request, obj) or not super().has_delete_permission(request, obj):
            return False
        return (obj is None or request.user.is_superuser
                or not (obj.usuario.is_staff or obj.usuario.is_superuser))

    def get_list_display(self, request):
        if not self.has_delete_permission(request):
            return self.list_display

        @admin.display(description='Acción')
        def desvincular(obj):
            if self.has_delete_permission(request, obj):
                url = reverse('admin:mfa_dispositivototp_delete', args=[obj.pk])
                return format_html('<a href="{}">Desvincular</a>', url)
            return None

        return (*self.list_display, desvincular)

    @admin.display(description='Usuario', ordering='usuario__username')
    def cuenta(self, obj):
        return obj.usuario.username

    @admin.display(description='Establecimiento', ordering='usuario__establecimiento__nombre')
    def establecimiento(self, obj):
        return obj.usuario.establecimiento

    @admin.display(description='Estado')
    def estado(self, obj):
        ahora = timezone.now()
        if obj.bloqueado_hasta and obj.bloqueado_hasta > ahora:
            return 'Bloqueado'
        if obj.confirmado:
            return 'Vinculado'
        if obj.registro_expira and obj.registro_expira <= ahora:
            return 'Registro vencido'
        return 'Registro pendiente'

    def delete_model(self, request, obj):
        # delete_view ejecuta el POST en una transacción. Mismo orden de bloqueo que totp_service.
        usuario = User.objects.select_for_update().get(pk=obj.usuario_id)
        dispositivo = DispositivoTOTP.objects.select_for_update().filter(pk=obj.pk, usuario=usuario).first()
        if not dispositivo or not self.has_delete_permission(request, dispositivo):
            raise Http404
        EventoSeguridad.objects.create(
            usuario=usuario, establecimiento_id=usuario.establecimiento_id,
            evento=EventoSeguridad.Evento.CONFIGURACION, exitoso=True,
            detalle=f'Desvinculación TOTP del dispositivo {obj.pk} por administrador {request.user.pk}',
            ip=request.META.get('REMOTE_ADDR'), user_agent=request.headers.get('User-Agent', '')[:512],
        )
        super().delete_model(request, dispositivo)

    def response_delete(self, request, obj_display, obj_id):
        self.message_user(request, 'Dispositivo desvinculado. El próximo acceso con TOTP requerirá un nuevo QR.')
        return redirect('admin:mfa_dispositivototp_changelist')
