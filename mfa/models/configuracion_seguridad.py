from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class ConfiguracionSeguridad(models.Model):
    class Metodo(models.TextChoices):
        SIN_MFA = 'SIN_MFA', 'Sin doble factor'
        EMAIL = 'EMAIL', 'Correo electrónico'
        TOTP = 'TOTP', 'Aplicación autenticadora (TOTP)'

    establecimiento = models.OneToOneField(
        'core.Establecimiento', on_delete=models.CASCADE, null=True, blank=True,
        related_name='configuracion_mfa', help_text='Dejar vacío para la configuración global.',
    )
    # MariaDB admite varios NULL en un índice único. Solo la política global genera un 1.
    clave_global = models.GeneratedField(
        expression=models.Case(models.When(establecimiento__isnull=True, then=models.Value(1))),
        output_field=models.IntegerField(), db_persist=True, unique=True, null=True,
    )
    metodo = models.CharField(
        max_length=20, choices=Metodo.choices, default=Metodo.SIN_MFA, verbose_name='Método de autenticación',
    )
    vigencia_codigo = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1)], verbose_name='Vigencia del código (minutos)',
    )
    max_intentos = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1)])
    tiempo_bloqueo = models.PositiveSmallIntegerField(
        default=15, validators=[MinValueValidator(1)], verbose_name='Tiempo de bloqueo (minutos)',
    )
    tiempo_reenvio = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(1)], verbose_name='Espera para reenviar (segundos)',
    )
    max_reenvios = models.PositiveSmallIntegerField(default=3)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_modificacion = models.DateTimeField(auto_now=True)
    modificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='configuraciones_mfa_modificadas',
    )

    @property
    def doble_factor_activo(self):
        return self.metodo != self.Metodo.SIN_MFA

    def __str__(self):
        return f"MFA - {self.establecimiento if self.establecimiento_id else 'Global'}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(metodo__in=['SIN_MFA', 'EMAIL', 'TOTP']),
                name='mfa_metodo_valido',
            ),
        ]
        verbose_name = 'Configuración de seguridad'
        verbose_name_plural = 'Configuraciones de seguridad'
