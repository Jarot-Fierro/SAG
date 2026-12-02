from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.standard.models import StandardModelEstablishment


class RecepcionProducto(StandardModelEstablishment):
    producto = models.CharField(max_length=255, verbose_name='Producto recibido')
    cantidad_inicial = models.PositiveIntegerField(validators=[MinValueValidator(1)], editable=False)
    cantidad_registrada = models.PositiveIntegerField(verbose_name='Cantidad registrada')
    contrato = models.ForeignKey(
        'inventario_tic.Contrato', on_delete=models.PROTECT, null=True, blank=True,
        related_name='recepciones_productos', verbose_name='Contrato',
    )
    observacion = models.TextField(blank=True, verbose_name='Observación')

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Recepción de productos'
        verbose_name_plural = 'Recepciones de productos'
        constraints = [
            models.CheckConstraint(condition=models.Q(cantidad_inicial__gte=1), name='recepcion_cantidad_inicial_positiva'),
        ]

    def __str__(self):
        return f'{self.producto} ({self.cantidad_registrada})'


class AjusteRecepcionProducto(models.Model):
    recepcion = models.ForeignKey(RecepcionProducto, on_delete=models.PROTECT, related_name='ajustes')
    cantidad_anterior = models.PositiveIntegerField()
    cantidad_nueva = models.PositiveIntegerField()
    motivo = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='Usuario')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha')

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Reajuste de recepción'
        verbose_name_plural = 'Reajustes de recepciones'
        constraints = [
            models.CheckConstraint(condition=~models.Q(cantidad_anterior=models.F('cantidad_nueva')), name='recepcion_ajuste_cambia_cantidad'),
        ]

    def __str__(self):
        return f'{self.recepcion_id}: {self.cantidad_anterior} → {self.cantidad_nueva}'
