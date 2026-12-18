from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import qrcode
from django.test import TestCase
from django.utils import timezone as reloj

from core.models import User
from mfa.models import ConfiguracionSeguridad, DispositivoTOTP, EventoSeguridad
from mfa.services.totp_service import ErrorTOTP, confirmar_registro, iniciar_registro, validar_totp


class DispositivoTOTPTests(TestCase):
    # Secreto y tiempos del apéndice B de RFC 6238, truncados a seis dígitos.
    secreto = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'

    def setUp(self):
        self.usuario = User.objects.create_user(username='prueba')
        self.pk = self.usuario.pk
        self.politica = ConfiguracionSeguridad.objects.create(
            metodo='TOTP', max_intentos=2,
        )

    def registrar(self):
        with patch('mfa.services.totp_service.pyotp.random_base32', return_value=self.secreto):
            return iniciar_registro(self.pk, 'sesion')

    def test_qr_y_proteccion_del_secreto(self):
        with patch('mfa.services.totp_service.qrcode.make', wraps=qrcode.make) as crear:
            self.assertTrue(self.registrar().startswith(b'\x89PNG'))
        uri = urlparse(crear.call_args.args[0])
        self.assertEqual((uri.scheme, uri.netloc), ('otpauth', 'totp'))
        self.assertEqual(parse_qs(uri.query)['issuer'], ['SAG'])
        self.assertEqual(parse_qs(uri.query)['secret'], [self.secreto])
        dispositivo = DispositivoTOTP.objects.get()
        self.assertNotIn(self.secreto, dispositivo.secreto_cifrado)
        self.assertFalse(dispositivo.confirmado)
        self.assertEqual(self.registrar(), iniciar_registro(self.pk, 'sesion'))
        with self.assertRaises(ErrorTOTP):
            iniciar_registro(self.pk, 'otra')
        with self.assertRaises(ErrorTOTP):
            confirmar_registro(self.pk, 'otra', '287082')
        with self.assertRaises(ErrorTOTP):
            validar_totp(self.pk, '287082')

    def test_confirmacion_sin_reutilizar_codigos(self):
        with patch('mfa.services.totp_service.time', return_value=59):
            self.registrar()
            self.assertTrue(confirmar_registro(self.pk, 'sesion', '287082'))
            self.assertFalse(validar_totp(self.pk, '287082'))
            with self.assertRaises(ErrorTOTP):
                iniciar_registro(self.pk, 'sesion')
        with patch('mfa.services.totp_service.time', return_value=1111111109):
            self.assertTrue(validar_totp(self.pk, '081804'))
            self.assertFalse(validar_totp(self.pk, '081804'))

    def test_bloqueo_persiste_al_solicitar_qr(self):
        self.registrar()
        for codigo in ['abc', '12345']:
            self.assertFalse(confirmar_registro(self.pk, 'sesion', codigo))
        with self.assertRaises(ErrorTOTP):
            self.registrar()
        self.assertTrue(EventoSeguridad.objects.filter(evento='BLOQUEO').exists())
        DispositivoTOTP.objects.update(bloqueado_hasta=reloj.now() - timedelta(seconds=1))
        self.assertFalse(confirmar_registro(self.pk, 'sesion', ''))
        self.assertEqual(DispositivoTOTP.objects.get().intentos, 1)

    def test_registro_vencido(self):
        self.registrar()
        DispositivoTOTP.objects.update(registro_expira=reloj.now() - timedelta(seconds=1))
        with self.assertRaises(ErrorTOTP):
            confirmar_registro(self.pk, 'sesion', '287082')
        self.assertTrue(iniciar_registro(self.pk, 'otra'))

    def test_sin_politica_totp_o_usuario_inactivo(self):
        ConfiguracionSeguridad.objects.update(metodo='SIN_MFA')
        with self.assertRaises(ErrorTOTP):
            self.registrar()
        ConfiguracionSeguridad.objects.update(metodo='TOTP')
        User.objects.filter(pk=self.pk).update(is_active=False)
        with self.assertRaises(ErrorTOTP):
            self.registrar()
