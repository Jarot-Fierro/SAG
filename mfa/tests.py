from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from core.models import Establecimiento, User
from mfa.models import ConfiguracionSeguridad, EventoSeguridad, VerificacionOTP


class ModelosMFATests(TestCase):
    def test_configuracion_global_unica_e_inactiva_por_defecto(self):
        politica = ConfiguracionSeguridad.objects.create()
        self.assertFalse(politica.doble_factor_activo)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConfiguracionSeguridad.objects.create()

    def test_una_configuracion_por_establecimiento(self):
        ConfiguracionSeguridad.objects.create()
        for nombre in ['Centro A', 'Centro B']:
            centro = Establecimiento.objects.create(nombre=nombre)
            ConfiguracionSeguridad.objects.create(establecimiento=centro)
            with self.assertRaises(IntegrityError), transaction.atomic():
                ConfiguracionSeguridad.objects.create(establecimiento=centro)

    def test_vencimiento(self):
        otp = VerificacionOTP(fecha_expiracion=timezone.now() + timedelta(minutes=5))
        self.assertFalse(otp.is_expired())
        otp.fecha_expiracion = timezone.now()
        self.assertTrue(otp.is_expired())

    def test_conserva_evento_al_eliminar_verificacion(self):
        usuario = User.objects.create_user(username='prueba')
        otp = VerificacionOTP.objects.create(
            usuario=usuario, codigo_hash='a' * 64, sesion_hash='b' * 64,
            fecha_expiracion=timezone.now() + timedelta(minutes=5),
        )
        evento = EventoSeguridad.objects.create(
            usuario=usuario, verificacion=otp, evento=EventoSeguridad.Evento.ENVIO, exitoso=True,
        )
        otp.delete()
        evento.refresh_from_db()
        self.assertIsNone(evento.verificacion_id)
        self.assertEqual(evento.usuario_id, usuario.pk)
