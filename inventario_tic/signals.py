from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.db.models.signals import post_delete

from .models import Computador, Impresora, Ips

from .middleware import CONTRATOS_AVISO_SESION


@receiver(user_logged_in, dispatch_uid='inventario_tic_reiniciar_aviso_contratos')
def reiniciar_aviso_contratos(sender, request, **kwargs):
    if request is not None:
        request.session.pop(CONTRATOS_AVISO_SESION, None)


@receiver(post_delete, sender=Computador)
@receiver(post_delete, sender=Impresora)
def liberar_ip_equipo_eliminado(sender, instance, using, **kwargs):
    if instance.ip_id:
        Ips.objects.using(using).filter(pk=instance.ip_id).update(asignado=False)
