from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from core.models import ConfiguracionCorreo, Establecimiento, User
from mfa.models import ConfiguracionSeguridad, EventoSeguridad, VerificacionOTP
from mfa.services.otp_service import ErrorOTP, enviar_otp, validar_otp


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ServicioOTPTests(TestCase):
    def setUp(self):
        centro = Establecimiento.objects.create(nombre='Centro')
        self.usuario = User.objects.create_user(username='otp', establecimiento=centro, email='otp@example.org')
        self.smtp = ConfiguracionCorreo.objects.create(
            establecimiento=centro, nombre_remitente='SAG', email_remitente='sag@example.org',
            smtp_host='smtp.example.org', smtp_port=587,
        )
        self.politica = ConfiguracionSeguridad.objects.create(metodo='EMAIL', max_intentos=2)
        self.args = (self.usuario.pk, 'sesion-temporal')

    def enviar(self, **kwargs):
        with patch('mfa.services.otp_service.secrets.randbelow', return_value=123):
            return enviar_otp(*self.args, **kwargs)

    def permitir_reenvio(self):
        VerificacionOTP.objects.update(fecha_creacion=timezone.now() - timedelta(seconds=61))

    def test_correo_y_consumo_unico(self):
        pk = self.enviar()
        mensaje, = mail.outbox
        self.assertEqual(mensaje.to, [self.usuario.email])
        self.assertIn('000123', mensaje.body)
        self.assertIn('000123', mensaje.alternatives[0].content)
        self.assertNotIn('000123', mensaje.subject)
        self.assertEqual(len(VerificacionOTP.objects.get(pk=pk).codigo_hash), 64)
        self.assertTrue(validar_otp(*self.args, pk, '000123'))
        with self.assertRaises(ErrorOTP):
            validar_otp(*self.args, pk, '000123')

    def test_sesion_y_correo_vinculados(self):
        pk = self.enviar()
        with self.assertRaises(ErrorOTP):
            validar_otp(self.usuario.pk, 'otra', pk, '000123')
        User.objects.filter(pk=self.usuario.pk).update(email='otro@example.org')
        with self.assertRaises(ErrorOTP):
            validar_otp(*self.args, pk, '000123')

    def test_vencimiento(self):
        pk = self.enviar()
        VerificacionOTP.objects.update(fecha_expiracion=timezone.now())
        self.assertFalse(validar_otp(*self.args, pk, '000123'))
        self.assertEqual(VerificacionOTP.objects.get().estado, 'EXPIRADO')

    def test_reenvio_y_bloqueo_acumulado(self):
        pk = self.enviar()
        self.assertFalse(validar_otp(*self.args, pk, '000000'))
        with self.assertRaises(ErrorOTP):
            self.enviar(reenviar_id=pk)
        self.permitir_reenvio()
        with patch('mfa.services.otp_service.secrets.randbelow', return_value=456):
            nuevo = enviar_otp(*self.args, reenviar_id=pk)
        with self.assertRaises(ErrorOTP):
            validar_otp(*self.args, pk, '000123')
        self.assertFalse(validar_otp(*self.args, nuevo, '000123'))
        self.assertEqual(VerificacionOTP.objects.get(pk=nuevo).estado, 'BLOQUEADO')
        self.permitir_reenvio()
        with self.assertRaises(ErrorOTP):
            enviar_otp(self.usuario.pk, 'otra')
        self.assertTrue(EventoSeguridad.objects.filter(evento='BLOQUEO').exists())

    def test_limite_por_cuenta(self):
        ConfiguracionSeguridad.objects.update(max_reenvios=0)
        self.enviar()
        self.permitir_reenvio()
        with self.assertRaises(ErrorOTP):
            self.enviar()
        self.assertEqual(len(mail.outbox), 1)

    def test_politica_local_prevalece(self):
        ConfiguracionSeguridad.objects.create(establecimiento=self.usuario.establecimiento)
        with self.assertRaises(ErrorOTP):
            self.enviar()
        self.assertFalse(mail.outbox)

    def test_sin_smtp_activo(self):
        ConfiguracionCorreo.objects.update(activo=False)
        with self.assertRaises(ErrorOTP):
            self.enviar()
        self.assertFalse(mail.outbox)

    def test_fallo_envio_no_autoriza(self):
        with patch('core.services.email_service.EmailService.send_email_with_config', return_value=False):
            with self.assertRaises(ErrorOTP):
                self.enviar()
        otp = VerificacionOTP.objects.get()
        self.assertEqual(otp.estado, 'ERROR_ENVIO')
        with self.assertRaises(ErrorOTP):
            validar_otp(*self.args, otp.pk, '000123')
