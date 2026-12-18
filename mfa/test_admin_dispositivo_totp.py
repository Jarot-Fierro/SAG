from unittest.mock import patch

import pyotp
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from core.models import User
from mfa.models import ConfiguracionSeguridad, DispositivoTOTP, EventoSeguridad
from mfa.services.totp_service import confirmar_registro, iniciar_registro


class DispositivoTOTPAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='ADMINMFA', password=None)
        self.client.force_login(self.admin)
        self.usuario = User.objects.create_user(username='FUNCIONARIO', password='Clave-test-1')
        ConfiguracionSeguridad.objects.create(metodo='TOTP')
        self.lista = reverse('admin:mfa_dispositivototp_changelist')
        self.login = reverse('usuarios:login')
        self.verificar = reverse('mfa:verificar')
        self.navegador = Client()

    def iniciar(self):
        respuesta = self.navegador.post(self.login, {'username': self.usuario.username, 'password': 'Clave-test-1'})
        self.assertEqual(respuesta.url, self.verificar)
        return self.navegador.get(self.verificar)

    def vincular(self):
        with patch('mfa.services.totp_service.pyotp.random_base32', return_value='A' * 32):
            iniciar_registro(self.usuario.pk, 'sesion')
        with patch('mfa.services.totp_service.time', return_value=59):
            self.assertTrue(confirmar_registro(self.usuario.pk, 'sesion', '812658'))
        return DispositivoTOTP.objects.get()

    def url(self, dispositivo):
        return reverse('admin:mfa_dispositivototp_delete', args=[dispositivo.pk])

    def test_desvincular_y_registrar_nuevo_qr(self):
        anterior = self.vincular()
        url = self.url(anterior)
        self.assertContains(self.client.get(self.lista), url)
        detalle = self.client.get(reverse('admin:mfa_dispositivototp_change', args=[anterior.pk]))
        self.assertContains(detalle, 'Vinculado')
        self.assertNotContains(detalle, anterior.secreto_cifrado)
        self.assertContains(self.client.get(url), 'Sí, desvincular')
        self.assertTrue(DispositivoTOTP.objects.exists())
        self.assertRedirects(self.client.post(url, {'post': 'yes'}), self.lista)
        self.assertFalse(DispositivoTOTP.objects.exists())
        evento = EventoSeguridad.objects.get(detalle__startswith='Desvinculación')
        self.assertEqual(evento.usuario, self.usuario)
        self.assertIn(f'administrador {self.admin.pk}', evento.detalle)
        with patch('mfa.services.totp_service.pyotp.random_base32', return_value='B' * 32):
            self.assertContains(self.iniciar(), 'data:image/png;base64,')
        solicitud = self.navegador.session['mfa_pendiente']['id']
        with patch('mfa.services.totp_service.time', return_value=119):
            for clave in ['A', 'B']:
                respuesta = self.navegador.post(self.verificar, {
                    'solicitud': solicitud, 'codigo': pyotp.TOTP(clave * 32).at(119),
                })
                if clave == 'A':
                    self.assertContains(respuesta, 'Código incorrecto')
                    self.assertNotIn('_auth_user_id', self.navegador.session)
        self.assertEqual(int(self.navegador.session['_auth_user_id']), self.usuario.pk)

    def test_registro_pendiente_anterior_queda_invalidado(self):
        self.iniciar()
        self.client.post(self.url(DispositivoTOTP.objects.get()), {'post': 'yes'})
        self.assertRedirects(self.navegador.get(self.verificar), self.login)
        self.assertFalse(DispositivoTOTP.objects.exists())

    def test_solo_lectura_y_proteccion_personal(self):
        dispositivo = self.vincular()
        operador = User.objects.create_user(username='OPERADOR', is_staff=True)
        operador.user_permissions.add(Permission.objects.get(codename='view_dispositivototp'))
        self.client.force_login(operador)
        url = self.url(dispositivo)
        self.assertNotContains(self.client.get(self.lista), url)
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        operador.user_permissions.add(Permission.objects.get(codename='delete_dispositivototp'))
        self.assertContains(self.client.get(self.lista), url)
        User.objects.filter(pk=self.usuario.pk).update(is_staff=True)
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertTrue(DispositivoTOTP.objects.exists())
