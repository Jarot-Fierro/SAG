from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Establecimiento
from .models import Form, FormToken, Funcionario, Questions, Responses


@override_settings(MIDDLEWARE=[
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
], EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TokenFlowTests(TestCase):
    def setUp(self):
        establishment = Establecimiento.objects.create(nombre='Hospital', alias='TEST')
        self.owner = get_user_model().objects.create_user(username='owner-token', establecimiento=establishment)
        self.form = Form.objects.create(code='token-flow', title='Encuesta', creator=self.owner,
            is_public=True, collect_token=True, collect_email=True, collect_rut=True)
        self.funcionario = Funcionario.objects.create(rut='12345678', dv='5',
            nombre_funcionario='Funcionario', correo='persona@example.test', numero_horas=44,
            establecimiento=establishment, activo=True)
        self.question = Questions.objects.create(question='Pregunta protegida', question_type='short', required=True)
        self.form.questions.add(self.question)
        self.identity_url = reverse('formularios:validate_form_identity', args=[self.form.code])
        self.verify_url = reverse('formularios:verify_form_token', args=[self.form.code])
        self.view_url = reverse('formularios:view_form', args=[self.form.code])
        self.submit_url = reverse('formularios:submit_form', args=[self.form.code])
        self.pending_key = 'form_pending_token_' + self.form.code
        self.verified_key = 'form_verified_token_' + self.form.code
        self.attempts_key = 'form_token_attempts_' + self.form.code
        self.answers = {'email-address': self.funcionario.correo, 'rut-address': '12345678-5',
                        str(self.question.pk): 'Respuesta privada'}

    def start(self):
        with patch('formularios.views._send_token_email', return_value=True):
            response = self.client.post(self.identity_url, {'rut': '12345678-5', 'email': self.funcionario.correo})
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        return FormToken.objects.get(pk=self.client.session[self.pending_key])

    def verify(self, token):
        response = self.client.post(self.verify_url, {'token': token.token})
        self.assertRedirects(response, self.view_url, fetch_redirect_response=False)
        return response

    def test_sending_token_only_sets_pending_state(self):
        token = self.start()
        self.assertNotIn(self.verified_key, self.client.session)
        response = self.client.get(self.verify_url)
        self.assertContains(response, 'Verifica tu token de acceso')
        self.assertNotContains(response, token.token)
        self.assertNotContains(response, self.question.question)
        self.assertIn('no-store', response['Cache-Control'])

    def test_direct_access_requires_identity_then_verification(self):
        self.assertRedirects(self.client.get(self.view_url), self.identity_url, fetch_redirect_response=False)
        token = self.start()
        self.assertRedirects(self.client.get(self.view_url), self.verify_url, fetch_redirect_response=False)
        response = self.client.post(self.submit_url, self.answers | {'token-address': token.token})
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        self.assertFalse(Responses.objects.exists())

    def test_correct_token_unlocks_survey_without_exposing_or_consuming_it(self):
        token = self.start()
        self.verify(token)
        self.assertNotIn(self.pending_key, self.client.session)
        self.assertEqual(self.client.session[self.verified_key], token.pk)
        for _ in range(2):
            response = self.client.get(self.view_url)
            self.assertContains(response, self.question.question)
            self.assertNotContains(response, 'name="token-address"')
            self.assertNotContains(response, token.token)
            self.assertIn('no-store', response['Cache-Control'])
        token.refresh_from_db()
        self.assertFalse(token.used)

    def test_verified_submission_uses_token_once_without_pasting_it_again(self):
        token = self.start()
        self.verify(token)
        response = self.client.post(self.submit_url, self.answers)
        self.assertEqual(response.status_code, 200)
        saved = Responses.objects.get()
        self.assertEqual(saved.responder, self.funcionario)
        self.assertEqual(saved.response.get().answer, 'Respuesta privada')
        token.refresh_from_db()
        self.assertTrue(token.used)
        self.assertNotIn(self.verified_key, self.client.session)
        self.assertNotIn(self.pending_key, self.client.session)
        self.assertRedirects(self.client.post(self.submit_url, self.answers), self.identity_url,
                             fetch_redirect_response=False)
        self.assertEqual(Responses.objects.count(), 1)

    def test_wrong_and_empty_tokens_do_not_authorize(self):
        token = self.start()
        for attempt, value in enumerate(('incorrecto', '', 'código inválido'), 1):
            response = self.client.post(self.verify_url, {'token': value})
            self.assertContains(response, 'El token ingresado no es correcto')
            self.assertEqual(self.client.session[self.attempts_key], attempt)
            self.assertEqual(response.context['attempts_remaining'], 5 - attempt)
            self.assertNotIn(self.verified_key, self.client.session)
            self.assertNotContains(response, token.token)

    def test_five_wrong_attempts_invalidate_pending_token(self):
        token = self.start()
        for _ in range(5):
            response = self.client.post(self.verify_url, {'token': 'incorrecto'})
        self.assertRedirects(response, self.identity_url, fetch_redirect_response=False)
        token.refresh_from_db()
        self.assertTrue(token.used)
        self.assertNotIn(self.pending_key, self.client.session)
        self.assertNotIn(self.verified_key, self.client.session)
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}), self.identity_url,
                             fetch_redirect_response=False)

    def test_verification_is_bound_to_survey_and_pending_browser_session(self):
        token = self.start()
        other = Form.objects.create(code='other-survey', title='Otra', creator=self.owner,
                                    is_public=True, collect_token=True)
        other_token = FormToken.objects.create(form=other, funcionario=self.funcionario, token='other-token',
                                               expiration_date=timezone.now() + timezone.timedelta(hours=2))
        self.assertContains(self.client.post(self.verify_url, {'token': other_token.token}), 'no es correcto')
        self.assertNotIn(self.verified_key, self.client.session)
        other_url = reverse('formularios:verify_form_token', args=[other.code])
        self.assertRedirects(self.client.post(other_url, {'token': token.token}),
            reverse('formularios:validate_form_identity', args=[other.code]), fetch_redirect_response=False)
        another_browser = Client()
        self.assertRedirects(another_browser.post(self.verify_url, {'token': token.token}), self.identity_url,
                             fetch_redirect_response=False)

    def test_expired_pending_token_requires_new_identity_validation(self):
        token = self.start()
        FormToken.objects.filter(pk=token.pk).update(expiration_date=timezone.now() - timezone.timedelta(seconds=1))
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}), self.identity_url,
                             fetch_redirect_response=False)
        self.assertNotIn(self.pending_key, self.client.session)
        self.assertNotIn(self.verified_key, self.client.session)

    def test_expiry_after_verification_also_blocks_submission(self):
        token = self.start()
        self.verify(token)
        FormToken.objects.filter(pk=token.pk).update(expiration_date=timezone.now() - timezone.timedelta(seconds=1))
        self.assertRedirects(self.client.post(self.submit_url, self.answers), self.identity_url,
                             fetch_redirect_response=False)
        self.assertFalse(Responses.objects.exists())

    def test_inactive_employee_or_used_token_cannot_verify(self):
        token = self.start()
        self.funcionario.activo = False
        self.funcionario.save(update_fields=['activo'])
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}), self.identity_url,
                             fetch_redirect_response=False)
        self.assertNotIn(self.verified_key, self.client.session)
        self.funcionario.activo = True
        self.funcionario.save(update_fields=['activo'])
        token = self.start()
        FormToken.objects.filter(pk=token.pk).update(used=True)
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}), self.identity_url,
                             fetch_redirect_response=False)

    def test_previous_response_blocks_verification(self):
        token = self.start()
        Responses.objects.create(response_to=self.form, responder=self.funcionario, response_code='previous-answer')
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}),
            reverse('formularios:already_voted', args=[self.form.code]), fetch_redirect_response=False)
        self.assertNotIn(self.verified_key, self.client.session)

    def test_legacy_session_token_cannot_skip_verification(self):
        token = self.start()
        session = self.client.session
        session.pop(self.pending_key)
        session['form_token_' + self.form.code] = token.token
        session.save()
        self.assertRedirects(self.client.get(self.view_url), self.identity_url, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(self.submit_url, self.answers), self.identity_url,
                             fetch_redirect_response=False)
        self.assertFalse(Responses.objects.exists())

    def test_validation_errors_do_not_consume_verified_token(self):
        token = self.start()
        self.verify(token)
        self.assertEqual(self.client.post(self.submit_url, {'email-address': self.funcionario.correo}).status_code, 400)
        token.refresh_from_db()
        self.assertFalse(token.used)
        self.assertEqual(self.client.session[self.verified_key], token.pk)
        self.assertEqual(self.client.post(self.submit_url, self.answers).status_code, 200)

    def test_unpublished_survey_cannot_be_unlocked(self):
        token = self.start()
        self.form.is_public = False
        self.form.save(update_fields=['is_public'])
        self.assertRedirects(self.client.post(self.verify_url, {'token': token.token}),
                             reverse('formularios:403'), fetch_redirect_response=False)
        self.assertNotIn(self.verified_key, self.client.session)

    def test_old_surveys_without_token_requirement_keep_their_open_flow(self):
        self.form.collect_token = False
        self.form.save(update_fields=['collect_token'])
        self.assertContains(self.client.get(self.view_url), self.question.question)
        self.assertEqual(self.client.post(self.submit_url, self.answers).status_code, 200)

    def allow_resend(self, token):
        FormToken.objects.filter(pk=token.pk).update(created_at=timezone.now() - timezone.timedelta(seconds=61))
        return reverse('formularios:resend_form_token', args=[self.form.code])

    @patch('formularios.views._send_token_email', return_value=True)
    def test_resend_rotates_token_and_uses_registered_email_only(self, send):
        original = self.start()
        session = self.client.session
        session[self.attempts_key] = 2
        session.save()
        response = self.client.post(self.allow_resend(original), {'email': 'untrusted@example.test'})
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        replacement = FormToken.objects.get(pk=self.client.session[self.pending_key])
        self.assertNotEqual(replacement.pk, original.pk)
        self.assertNotEqual(replacement.token, original.token)
        self.assertEqual(send.call_args.args[2].correo, self.funcionario.correo)
        self.assertEqual(send.call_args.args[3], replacement.token)
        self.assertEqual(self.client.session[self.attempts_key], 0)
        self.assertNotIn(self.verified_key, self.client.session)
        original.refresh_from_db()
        self.assertTrue(original.used)
        self.assertFalse(replacement.used)
        self.assertGreater(replacement.expiration_date, timezone.now() + timezone.timedelta(minutes=119))
        self.assertContains(self.client.post(self.verify_url, {'token': original.token}), 'no es correcto')
        self.verify(replacement)

    @patch('formularios.views._send_token_email', return_value=False)
    def test_failed_resend_preserves_previous_token_and_pending_attempts(self, send):
        original = self.start()
        session = self.client.session
        session[self.attempts_key] = 2
        session.save()
        response = self.client.post(self.allow_resend(original))
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        self.assertEqual(FormToken.objects.count(), 1)
        self.assertEqual(self.client.session[self.pending_key], original.pk)
        self.assertEqual(self.client.session[self.attempts_key], 2)
        original.refresh_from_db()
        self.assertFalse(original.used)
        self.verify(original)

    @patch('formularios.views._send_token_email')
    def test_resend_waits_sixty_seconds_before_sending(self, send):
        original = self.start()
        url = reverse('formularios:resend_form_token', args=[self.form.code])
        response = self.client.post(url)
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        send.assert_not_called()
        self.assertEqual(FormToken.objects.count(), 1)
        self.assertEqual(self.client.session[self.pending_key], original.pk)

    @patch('formularios.views._send_token_email', return_value=True)
    def test_double_click_does_not_send_two_replacements(self, send):
        original = self.start()
        url = self.allow_resend(original)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(FormToken.objects.count(), 2)

    @patch('formularios.views._send_token_email')
    def test_resend_requires_post_and_pending_validation(self, send):
        url = reverse('formularios:resend_form_token', args=[self.form.code])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), self.identity_url, fetch_redirect_response=False)
        send.assert_not_called()
        self.assertFalse(FormToken.objects.exists())

    @patch('formularios.views._send_token_email')
    def test_inactive_employee_or_previous_response_blocks_resend(self, send):
        original = self.start()
        url = self.allow_resend(original)
        self.funcionario.activo = False
        self.funcionario.save(update_fields=['activo'])
        self.assertRedirects(self.client.post(url), self.identity_url, fetch_redirect_response=False)
        send.assert_not_called()
        self.funcionario.activo = True
        self.funcionario.save(update_fields=['activo'])
        original = self.start()
        self.allow_resend(original)
        Responses.objects.create(response_to=self.form, responder=self.funcionario, response_code='already-sent')
        self.assertRedirects(self.client.post(url), reverse('formularios:already_voted', args=[self.form.code]),
                             fetch_redirect_response=False)
        send.assert_not_called()

    @patch('formularios.views._send_token_email', return_value=True)
    def test_expired_pending_token_can_be_replaced_from_existing_page(self, send):
        original = self.start()
        FormToken.objects.filter(pk=original.pk).update(expiration_date=timezone.now() - timezone.timedelta(seconds=1))
        self.client.post(self.allow_resend(original))
        replacement = FormToken.objects.get(pk=self.client.session[self.pending_key])
        self.assertNotEqual(replacement.pk, original.pk)
        self.verify(replacement)

    @patch('formularios.views._send_token_email')
    def test_verified_session_does_not_resend(self, send):
        original = self.start()
        url = self.allow_resend(original)
        self.verify(original)
        self.assertRedirects(self.client.post(url), self.view_url, fetch_redirect_response=False)
        send.assert_not_called()
        self.assertEqual(FormToken.objects.count(), 1)

    def test_verification_page_has_a_separate_csrf_protected_resend_form(self):
        self.start()
        response = self.client.get(self.verify_url)
        self.assertContains(response, reverse('formularios:resend_form_token', args=[self.form.code]))
        self.assertContains(response, 'Reenviar token al correo registrado')
        self.assertEqual(response.content.decode().count('name="csrfmiddlewaretoken"'), 2)

    def test_complete_flow_sends_initial_replacement_and_thank_you_emails(self):
        from django.core import mail
        from .models import Choices
        answers = dict(self.answers)
        for kind in ('paragraph', 'multiple choice', 'checkbox'):
            question = Questions.objects.create(question='Pregunta ' + kind, question_type=kind, required=True)
            self.form.questions.add(question)
            if kind == 'paragraph':
                answers[str(question.pk)] = 'Respuesta de prueba'
            else:
                choice = Choices.objects.create(choice='Opción de prueba')
                question.choices.add(choice)
                answers[str(question.pk)] = str(choice.pk)
        response = self.client.post(self.identity_url, {'rut': '12345678-5', 'email': self.funcionario.correo})
        self.assertRedirects(response, self.verify_url, fetch_redirect_response=False)
        original = FormToken.objects.get(pk=self.client.session[self.pending_key])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.funcionario.correo])
        self.assertIn(original.token, mail.outbox[0].body)
        self.client.post(self.allow_resend(original))
        replacement = FormToken.objects.get(pk=self.client.session[self.pending_key])
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(replacement.token, mail.outbox[1].body)
        self.assertNotEqual(original.token, replacement.token)
        original.refresh_from_db()
        self.assertTrue(original.used)
        self.verify(replacement)
        response = self.client.post(self.submit_url, answers)
        self.assertEqual(response.status_code, 200)
        saved = Responses.objects.get(response_to=self.form)
        self.assertEqual(saved.response.count(), 4)
        self.assertEqual(saved.responder, self.funcionario)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(mail.outbox[2].to, [self.funcionario.correo])
        self.assertIn('Confirmación de envío', mail.outbox[2].subject)
        self.assertIn('¡Gracias por tu participación!', mail.outbox[2].alternatives[0][0])
        for message in mail.outbox:
            html = message.alternatives[0][0]
            self.assertNotIn('app-header', html)
            self.assertNotIn('app-sidebar', html)
            self.assertNotIn('<script', html)
        replacement.refresh_from_db()
        self.assertTrue(replacement.used)
        self.assertNotIn(self.verified_key, self.client.session)
