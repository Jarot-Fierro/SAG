from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import ConfiguracionCorreo, Establecimiento, User
from mfa.models import ConfiguracionSeguridad, VerificacionOTP


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PantallaOTPTests(TestCase):
    def setUp(self):
        centro = Establecimiento.objects.create(nombre='Centro')
        self.usuario = User.objects.create_user(
            username='TESTOTP', password='Clave-test-1', email='prueba@example.org', establecimiento=centro,
        )
        ConfiguracionCorreo.objects.create(
            establecimiento=centro, nombre_remitente='SAG', email_remitente='sag@example.org',
            smtp_host='smtp.example.org', smtp_port=587,
        )
        ConfiguracionSeguridad.objects.create(establecimiento=centro, metodo='EMAIL')
        self.login = reverse('usuarios:login')
        self.url = reverse('mfa:verificar')

    def iniciar(self, **extra):
        with patch('mfa.services.otp_service.secrets.randbelow', return_value=123):
            respuesta = self.client.post(self.login, {
                'username': self.usuario.username, 'password': 'Clave-test-1', **extra,
            })
        self.assertRedirects(respuesta, self.url, fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        return self.client.session['mfa_pendiente']['id']

    def test_pantalla_y_validacion(self):
        pk = self.iniciar(next='/destino/')
        respuesta = self.client.get(self.url)
        self.assertTemplateUsed(respuesta, 'base_login.html')
        self.assertContains(respuesta, 'p***@example.org')
        self.assertNotContains(respuesta, 'prueba@example.org')
        self.assertNotContains(respuesta, 'personal-tab')
        self.assertContains(respuesta, 'autocomplete="one-time-code"')
        self.assertContains(self.client.post(self.url, {'solicitud': pk, 'codigo': '999999'}), 'Código incorrecto')
        self.assertNotIn('_auth_user_id', self.client.session)
        respuesta = self.client.post(self.url, {'solicitud': pk, 'codigo': '000123'})
        self.assertEqual(respuesta.url, '/destino/')
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)
        self.assertNotIn('mfa_pendiente', self.client.session)

    def test_reenvio_y_destino_externo(self):
        pk = self.iniciar(next='https://example.org/')
        datos = {'solicitud': pk, 'accion': 'reenviar'}
        self.assertContains(self.client.post(self.url, datos), 'Espera antes')
        VerificacionOTP.objects.update(fecha_creacion=timezone.now() - timedelta(seconds=61))
        with patch('mfa.services.otp_service.secrets.randbelow', return_value=456):
            self.assertRedirects(self.client.post(self.url, datos), self.url)
        self.assertEqual(len(mail.outbox), 2)
        nuevo = self.client.session['mfa_pendiente']['id']
        self.assertNotEqual(nuevo, pk)
        respuesta = self.client.post(self.url, {'solicitud': nuevo, 'codigo': '000456'})
        self.assertEqual(respuesta.url, reverse('intranet:index'))

    def test_sin_solicitud_y_vencimiento(self):
        self.assertRedirects(self.client.get(self.url), self.login)
        self.iniciar()
        VerificacionOTP.objects.update(fecha_expiracion=timezone.now())
        self.assertRedirects(self.client.get(self.url), self.login)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_bloqueo(self):
        ConfiguracionSeguridad.objects.update(max_intentos=1)
        pk = self.iniciar()
        self.assertRedirects(self.client.post(self.url, {'solicitud': pk, 'codigo': '111111'}), self.login)
        self.assertNotIn('_auth_user_id', self.client.session)


class PantallaTOTPTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user(username='TOTP', password='Clave-test-1')
        self.politica = ConfiguracionSeguridad.objects.create(
            metodo='TOTP',
        )
        self.login = reverse('usuarios:login')
        self.url = reverse('mfa:verificar')

    def iniciar(self):
        respuesta = self.client.post(self.login, {
            'username': 'TOTP', 'password': 'Clave-test-1', 'next': '/destino/',
        })
        self.assertRedirects(respuesta, self.url, fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        with patch('mfa.services.totp_service.pyotp.random_base32', return_value='GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'):
            return self.client.get(self.url)

    def verificar(self, codigo, instante=59):
        with patch('mfa.services.totp_service.time', return_value=instante):
            return self.client.post(self.url, {
                'solicitud': self.client.session['mfa_pendiente']['id'], 'codigo': codigo,
            })

    def test_vinculacion_y_siguiente_ingreso(self):
        pagina = self.iniciar()
        self.assertTemplateUsed(pagina, 'base_login.html')
        self.assertContains(pagina, 'Google Authenticator')
        self.assertContains(pagina, 'Microsoft Authenticator')
        self.assertContains(pagina, 'data:image/png;base64,')
        self.assertIn('no-store', pagina['Cache-Control'])
        self.assertNotContains(pagina, 'GEZDGNBVGY3TQOJQ')
        self.assertContains(self.verificar('000000'), 'Código incorrecto')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.verificar('287082').url, '/destino/')
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)
        self.client.logout()
        pagina = self.iniciar()
        self.assertNotContains(pagina, 'data:image/png')
        self.assertNotContains(pagina, 'Reenviar')
        self.assertContains(self.verificar('287082'), 'ya utilizado')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.verificar('081804', 1111111109).url, '/destino/')
        self.assertNotIn('mfa_pendiente', self.client.session)
        self.assertFalse(mail.outbox)

    def test_ambas_aplicaciones_y_bloqueo(self):
        ConfiguracionSeguridad.objects.update(max_intentos=1)
        pagina = self.iniciar()
        self.assertContains(pagina, 'Microsoft Authenticator')
        self.assertContains(pagina, 'Otra cuenta')
        self.assertRedirects(self.verificar('000000'), self.login)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(self.usuario.dispositivo_totp.confirmado)

    def test_cambio_clave_invalida_registro(self):
        self.iniciar()
        self.usuario.set_password('Otra-clave')
        self.usuario.save()
        self.assertRedirects(self.verificar('287082'), self.login)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_sesion_vencida(self):
        self.iniciar()
        with patch('mfa.views.verificacion.time', return_value=9999999999):
            self.assertRedirects(self.verificar('287082'), self.login)
        self.assertNotIn('mfa_pendiente', self.client.session)
