from django.conf import settings
from django.db import models


class DispositivoTOTP(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dispositivo_totp',
    )
    secreto_cifrado = models.TextField(editable=False)
    sesion_hash = models.CharField(max_length=64, blank=True, editable=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    registro_expira = models.DateTimeField(null=True, editable=False)
    fecha_confirmacion = models.DateTimeField(null=True, editable=False)
    ultimo_contador = models.PositiveBigIntegerField(null=True, editable=False)
    ultimo_uso = models.DateTimeField(null=True, editable=False)
    intentos = models.PositiveIntegerField(default=0, editable=False)
    bloqueado_hasta = models.DateTimeField(null=True, editable=False)

    @property
    def confirmado(self):
        return self.fecha_confirmacion is not None

    def __str__(self):
        return f'TOTP - {self.usuario_id}'

    class Meta:
        verbose_name = 'Dispositivo TOTP'
        verbose_name_plural = 'Dispositivos TOTP'
