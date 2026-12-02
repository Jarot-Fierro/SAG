from django.core.exceptions import ValidationError
from django.db import models, router, transaction


class IpEquipoMixin(models.Model):
    ip = models.ForeignKey(
        'inventario_tic.Ips', null=True, blank=True, on_delete=models.PROTECT,
        related_name='%(class)s', verbose_name='Dirección IP',
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from .mantenedores import Ips

        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        kwargs['using'] = using
        fields = kwargs.get('update_fields')
        if fields is not None and not fields:
            return
        with transaction.atomic(using=using):
            previous = (type(self).objects.using(using).select_for_update()
                        .filter(pk=self.pk).values('ip_id', 'is_active').first())
            old_ip = previous['ip_id'] if previous else None
            active = self.is_active if fields is None or 'is_active' in fields else previous['is_active']
            new_ip = self.ip_id if fields is None or 'ip' in fields or 'ip_id' in fields else old_ip
            if not active:
                new_ip = None
                self.ip_id = None
                if fields is not None:
                    kwargs['update_fields'] = set(fields) | {'ip'}
            if new_ip and new_ip != old_ip:
                # Conditional UPDATE serializes competing reservations in both equipment tables.
                claimed = Ips.objects.using(using).filter(
                    pk=new_ip, is_active=True, asignado=False,
                ).update(asignado=True)
                if not claimed:
                    raise ValidationError({'ip': 'La IP seleccionada ya está asignada o no está disponible.'})
            result = super().save(*args, **kwargs)
            if old_ip and old_ip != new_ip:
                Ips.objects.using(using).filter(pk=old_ip).update(asignado=False)
            return result
