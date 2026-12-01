from smtplib import SMTPAuthenticationError
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.models import Establecimiento
from django.contrib.auth import get_user_model
from formularios.email_service import _core_config, send_form_email
from formularios.models import Form, FormToken, Funcionario


@override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
                   EMAIL_HOST='env.example.test', EMAIL_PORT=587,
                   EMAIL_HOST_USER='env-user', EMAIL_HOST_PASSWORD='env-password',
                   EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
                   DEFAULT_FROM_EMAIL='env@example.test', EMAIL_TIMEOUT=5)
class EmailPriorityTests(SimpleTestCase):
    def setUp(self):
        self.config = SimpleNamespace(smtp_host='core.example.test', smtp_port=587,
            smtp_usuario='core-user', smtp_password='core-password', smtp_tls=True,
            smtp_ssl=False, email_remitente='core@example.test', nombre_remitente='SAG')

    def send(self):
        return send_form_email(None, None, recipient='recipient@example.test', subject='Prueba',
            body='Texto', template_name='formularios/emails/token_email.html',
            context={'form': {'title': 'Encuesta'}, 'token': 'PRUEBA'})

    @patch('formularios.email_service.EmailMultiAlternatives')
    @patch('formularios.email_service.get_connection')
    @patch('formularios.email_service._core_config')
    def test_core_credentials_take_priority(self, config, connection, message):
        config.return_value = self.config
        message.return_value.send.return_value = 1
        self.assertTrue(self.send())
        self.assertEqual(connection.call_count, 1)
        self.assertEqual(connection.call_args.kwargs['host'], 'core.example.test')
        self.assertEqual(connection.call_args.kwargs['password'], 'core-password')
        self.assertIn('core@example.test', message.call_args.kwargs['from_email'])

    @patch('formularios.email_service.EmailMultiAlternatives')
    @patch('formularios.email_service.get_connection')
    @patch('formularios.email_service._core_config')
    def test_missing_core_credentials_use_environment(self, config, connection, message):
        config.return_value = self.config
        self.config.smtp_password = ''
        message.return_value.send.return_value = 1
        self.assertTrue(self.send())
        self.assertEqual(connection.call_args.kwargs['host'], 'env.example.test')
        self.assertEqual(connection.call_args.kwargs['password'], 'env-password')
        self.assertEqual(message.call_args.kwargs['from_email'], 'env@example.test')

    @patch('formularios.email_service.EmailMultiAlternatives')
    @patch('formularios.email_service.get_connection')
    @patch('formularios.email_service._core_config')
    def test_core_smtp_failure_tries_environment(self, config, connection, message):
        config.return_value = self.config
        message.return_value.send.side_effect = [SMTPAuthenticationError(535, b'Authentication failed'), 1]
        with self.assertLogs('formularios.email_service', level='ERROR') as logs:
            self.assertTrue(self.send())
        self.assertEqual(connection.call_count, 2)
        self.assertEqual(connection.call_args.kwargs['host'], 'env.example.test')
        self.assertNotIn('core-password', str(logs.output))

    @patch('formularios.email_service.get_connection', side_effect=OSError('Connection failed'))
    @patch('formularios.email_service._core_config')
    def test_both_failures_return_false(self, config, connection):
        config.return_value = self.config
        with self.assertLogs('formularios.email_service', level='ERROR'):
            self.assertFalse(self.send())
        self.assertEqual(connection.call_count, 2)

    @override_settings(EMAIL_USE_TLS='true', EMAIL_USE_SSL='false')
    @patch('formularios.email_service.EmailMultiAlternatives')
    @patch('formularios.email_service.get_connection')
    @patch('formularios.email_service._core_config', return_value=None)
    def test_environment_booleans_are_parsed(self, config, connection, message):
        message.return_value.send.return_value = 1
        self.assertTrue(self.send())
        self.assertIs(connection.call_args.kwargs['use_tls'], True)
        self.assertIs(connection.call_args.kwargs['use_ssl'], False)


@override_settings(MIDDLEWARE=[
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
])
class TokenDeliveryTests(TestCase):
    def setUp(self):
        self.establecimiento = Establecimiento.objects.create(nombre='Hospital', alias='TEST')
        self.owner = get_user_model().objects.create_user(username='owner-email', establecimiento=self.establecimiento)
        self.form = Form.objects.create(code='email-test', title='Encuesta', creator=self.owner,
                                        is_public=True, authenticated_responder=True)
        self.funcionario = Funcionario.objects.create(rut='12345678', dv='5',
            nombre_funcionario='Funcionario', numero_horas=44, activo=True, correo='recipient@example.test',
            establecimiento=self.establecimiento)

    @patch('formularios.views._send_token_email', return_value=False)
    def test_failed_delivery_does_not_authorize_or_keep_new_token(self, send):
        response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                    {'rut': '12345678-5', 'email': 'recipient@example.test'})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(FormToken.objects.filter(form=self.form).exists())
        self.assertNotIn('form_token_email-test', self.client.session)

    @patch('formularios.views._send_token_email', return_value=True)
    def test_accepted_delivery_starts_pending_verification(self, send):
        response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                    {'rut': '12345678-5', 'email': 'recipient@example.test'})
        self.assertEqual(response.status_code, 302)
        token = FormToken.objects.get(form=self.form)
        self.assertEqual(self.client.session['form_pending_token_email-test'], token.pk)
        self.assertNotIn('form_verified_token_email-test', self.client.session)
        self.assertNotIn('form_token_email-test', self.client.session)
        self.assertEqual(response.url, reverse('formularios:verify_form_token', args=[self.form.code]))
        from django.contrib.messages import get_messages
        notifications = list(get_messages(response.wsgi_request))
        self.assertTrue(any(message.level_tag == 'success' and 'ingresa el token recibido' in str(message)
                            for message in notifications))

    def test_sender_config_belongs_to_survey_owner(self):
        from core.models.configuracion_correo import ConfiguracionCorreo
        config = ConfiguracionCorreo.objects.create(establecimiento=self.establecimiento,
            nombre_remitente='SAG', email_remitente='core@example.test', smtp_host='core.example.test',
            smtp_port=587, smtp_usuario='core-user', smtp_password='test-password')
        selected = _core_config(None, self.form, self.funcionario)
        self.assertEqual(selected.pk, config.pk)

    @patch('formularios.views._send_token_email')
    def test_different_email_is_rejected_without_overwriting_registered_email(self, send):
        response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                    {'rut': '12345678-5', 'email': 'other@example.test'})
        self.assertContains(response, 'no coinciden con los datos registrados')
        self.funcionario.refresh_from_db()
        self.assertEqual(self.funcionario.correo, 'recipient@example.test')
        self.assertFalse(FormToken.objects.filter(form=self.form).exists())
        self.assertNotIn('form_token_email-test', self.client.session)
        send.assert_not_called()

    @patch('formularios.views._send_token_email')
    def test_missing_registered_email_cannot_be_filled_during_validation(self, send):
        for stored_email in (None, '', '   '):
            with self.subTest(stored_email=stored_email):
                self.funcionario.correo = stored_email
                self.funcionario.save(update_fields=['correo'])
                response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                            {'rut': '12345678-5', 'email': 'recipient@example.test'})
                self.assertContains(response, 'no coinciden con los datos registrados')
                self.funcionario.refresh_from_db()
                self.assertEqual(self.funcionario.correo, stored_email)
        self.assertFalse(FormToken.objects.filter(form=self.form).exists())
        send.assert_not_called()

    @patch('formularios.views._send_token_email', return_value=True)
    def test_matching_email_ignores_case_and_outer_whitespace(self, send):
        response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                    {'rut': '12.345.678-5', 'email': '  RECIPIENT@EXAMPLE.TEST  '})
        self.assertEqual(response.status_code, 302)
        self.funcionario.refresh_from_db()
        self.assertEqual(self.funcionario.correo, 'recipient@example.test')
        self.assertEqual(send.call_args.args[2].correo, 'recipient@example.test')
        self.assertEqual(FormToken.objects.filter(form=self.form).count(), 1)

    @patch('formularios.views._send_token_email')
    def test_another_employees_email_does_not_authorize_this_rut(self, send):
        Funcionario.objects.create(rut='11111111', dv='1', nombre_funcionario='Otro funcionario',
            numero_horas=44, activo=True, correo='other@example.test', establecimiento=self.establecimiento)
        response = self.client.post(reverse('formularios:validate_form_identity', args=[self.form.code]),
                                    {'rut': '12345678-5', 'email': 'other@example.test'})
        self.assertContains(response, 'no coinciden con los datos registrados')
        self.assertFalse(FormToken.objects.filter(form=self.form).exists())
        send.assert_not_called()
