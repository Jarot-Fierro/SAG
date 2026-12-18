import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from mfa.models.configuracion_seguridad import ConfiguracionSeguridad


class VerificacionOTP(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        UTILIZADO = 'UTILIZADO', 'Utilizado'
        EXPIRADO = 'EXPIRADO', 'Expirado'
        BLOQUEADO = 'BLOQUEADO', 'Bloqueado'
        CANCELADO = 'CANCELADO', 'Cancelado'
        ERROR_ENVIO = 'ERROR_ENVIO', 'Error de envío'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='verificaciones_otp')
    establecimiento = models.ForeignKey('core.Establecimiento', on_delete=models.SET_NULL, null=True, blank=True)
    codigo_hash = models.CharField(max_length=64, editable=False)
    sesion_hash = models.CharField(max_length=64, editable=False)
    metodo = models.CharField(max_length=20, choices=[('EMAIL', 'Correo electrónico'), ('TOTP', 'Aplicación autenticadora')],
                              default=ConfiguracionSeguridad.Metodo.EMAIL)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    intentos = models.PositiveSmallIntegerField(default=0)
    reenvios = models.PositiveSmallIntegerField(default=0)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_expiracion = models.DateTimeField()
    fecha_utilizacion = models.DateTimeField(null=True, blank=True)
    ultimo_envio = models.DateTimeField(null=True, blank=True)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    ip_solicitud = models.GenericIPAddressField(null=True, blank=True)
    user_agent_solicitud = models.TextField(blank=True)

    def is_expired(self):
        return timezone.now() >= self.fecha_expiracion

    def __str__(self):
        return f'OTP - {self.usuario_id} - {self.get_estado_display()}'

    class Meta:
        verbose_name = 'Verificación OTP'
        verbose_name_plural = 'Verificaciones OTP'
        ordering = ['-fecha_creacion']
        indexes = [
            models.Index(fields=['usuario', 'estado', 'fecha_creacion']),
            models.Index(fields=['usuario', 'bloqueado_hasta']),
        ]
