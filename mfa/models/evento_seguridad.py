from django.conf import settings
from django.db import models


class EventoSeguridad(models.Model):
    class Evento(models.TextChoices):
        ENVIO = 'ENVIO', 'Envío de código'
        REENVIO = 'REENVIO', 'Reenvío de código'
        VALIDACION = 'VALIDACION', 'Validación de código'
        BLOQUEO = 'BLOQUEO', 'Bloqueo temporal'
        CONFIGURACION = 'CONFIGURACION', 'Cambio de configuración'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='eventos_mfa')
    establecimiento = models.ForeignKey('core.Establecimiento', on_delete=models.SET_NULL, null=True, blank=True)
    verificacion = models.ForeignKey('mfa.VerificacionOTP', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='eventos')
    evento = models.CharField(max_length=30, choices=Evento.choices)
    fecha = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    exitoso = models.BooleanField()
    detalle = models.CharField(max_length=255, blank=True, help_text='No incluir códigos, credenciales ni sesiones.')

    def __str__(self):
        return f'{self.get_evento_display()} - {self.fecha}'

    class Meta:
        verbose_name = 'Evento de seguridad'
        verbose_name_plural = 'Eventos de seguridad'
        ordering = ['-fecha']
        indexes = [models.Index(fields=['usuario', 'fecha'])]
