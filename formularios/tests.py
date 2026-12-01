from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Establecimiento
from .models import Form, Funcionario, Responses


@override_settings(MIDDLEWARE=[
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
], EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class CoreIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.establecimiento = Establecimiento.objects.create(nombre="Hospital de prueba", alias="TEST")
        cls.owner = get_user_model().objects.create_user(
            username="owner", password="test-password", is_superuser=True, is_staff=True,
            establecimiento=cls.establecimiento,
        )
        cls.visitor = get_user_model().objects.create_user(
            username="visitor", password="test-password", establecimiento=cls.establecimiento,
        )
        cls.form = Form.objects.create(code="integration", title="Encuesta", creator=cls.owner, is_public=True)
        cls.form.establecimientos.add(cls.establecimiento)

    def test_shared_models_and_local_funcionarios(self):
        self.assertIs(Form._meta.get_field("creator").remote_field.model, get_user_model())
        self.assertIs(Funcionario._meta.get_field("establecimiento").remote_field.model, Establecimiento)
        self.assertIs(Responses._meta.get_field("responder").remote_field.model, Funcionario)
        self.assertEqual({m.__name__ for m in apps.get_app_config("formularios").get_models()},
                         {"Choices", "Questions", "Answer", "Form", "Responses", "FormToken", "Funcionario"})

    def test_anonymous_login_uses_core(self):
        response = self.client.get(reverse("formularios:index"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("usuarios:login") + "?next="))

    def test_owner_can_create_edit_and_view_responses(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("formularios:create_form"),
                                    {"title": "Nueva encuesta"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        form = Form.objects.get(code=response.json()["code"])
        self.assertEqual(form.creator, self.owner)
        for name in ("edit_form", "responses"):
            self.assertEqual(self.client.get(reverse("formularios:" + name, args=[form.code])).status_code, 200)
        self.assertContains(self.client.get(reverse("formularios:index")), reverse("usuarios:list_usuario"))

    def test_form_preview_bypasses_responder_rules_for_creator_only(self):
        from django.utils import timezone

        self.owner.is_superuser = False
        self.owner.save(update_fields=["is_superuser"])
        self.form.is_public = False
        self.form.end_date = timezone.now() - timezone.timedelta(days=1)
        self.form.authenticated_responder = True
        self.form.save()

        preview_url = reverse("formularios:preview_form", args=[self.form.code])
        public_url = reverse("formularios:view_form", args=[self.form.code])
        denied_url = reverse("formularios:403")
        self.assertRedirects(self.client.get(preview_url), f"{reverse('usuarios:login')}?next={preview_url}",
                             fetch_redirect_response=False)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("formularios:edit_form", args=[self.form.code])), preview_url)
        preview = self.client.get(preview_url)
        self.assertContains(preview, self.form.title)
        self.assertNotContains(preview, reverse("formularios:submit_form", args=[self.form.code]))
        self.assertRedirects(self.client.get(public_url), denied_url)

        self.client.force_login(self.visitor)
        self.assertRedirects(self.client.get(preview_url), denied_url)

    def test_visit_submission_uses_core_user_without_assigning_funcionario(self):
        self.client.force_login(self.visitor)
        self.assertEqual(self.client.get(reverse("formularios:view_forms_visits")).status_code, 200)
        response = self.client.post(reverse("formularios:submit_form", args=[self.form.code]), {})
        self.assertEqual(response.status_code, 200)
        submitted = Responses.objects.get(response_to=self.form)
        self.assertEqual(submitted.submitted_by, self.visitor)
        self.assertIsNone(submitted.responder)
        self.assertEqual(self.client.get(reverse("formularios:view_visit_response", args=[self.form.code])).status_code, 200)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("formularios:responses", args=[self.form.code])).status_code, 200)

    def test_local_funcionario_token_keeps_both_identities(self):
        from django.utils import timezone
        from .models import FormToken
        funcionario = Funcionario.objects.create(
            rut="12345678", dv="5", nombre_funcionario="Funcionario local", numero_horas=44,
            establecimiento=self.establecimiento,
        )
        self.form.authenticated_responder = True
        self.form.save()
        token = FormToken.objects.create(form=self.form, funcionario=funcionario, token="test-token",
                                         expiration_date=timezone.now() + timezone.timedelta(hours=1))
        self.client.force_login(self.visitor)
        session = self.client.session
        session["form_verified_token_" + self.form.code] = token.pk
        session.save()
        response = self.client.post(reverse("formularios:submit_form", args=[self.form.code]), {})
        self.assertEqual(response.status_code, 200)
        submitted = Responses.objects.get(response_to=self.form)
        self.assertEqual(submitted.responder, funcionario)
        self.assertEqual(submitted.submitted_by, self.visitor)
        token.refresh_from_db()
        self.assertTrue(token.used)

    def test_response_can_be_edited_by_core_user(self):
        self.form.authenticated_responder = True
        self.form.edit_after_submit = True
        self.form.save()
        submitted = Responses.objects.create(response_to=self.form, response_code="edit-test",
                                              submitted_by=self.visitor, responder_ip="127.0.0.1")
        self.client.force_login(self.visitor)
        response = self.client.post(reverse("formularios:edit_response", args=[self.form.code, submitted.response_code]), {})
        self.assertEqual(response.status_code, 200)

    @override_settings(
        CSRF_COOKIE_NAME="custom_formularios_csrf",
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
        ],
    )
    def test_javascript_csrf_token_with_custom_cookie_name(self):
        import re
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        page = client.get(reverse("formularios:index"))
        self.assertIn("custom_formularios_csrf", client.cookies)
        token = re.search(r'(?:<meta name="csrf-token" content=|csrfMeta\.content = )"([^"]+)"', page.content.decode())[1]
        endpoint = reverse("formularios:create_form")
        self.assertEqual(client.post(endpoint, {"title": "Sin token"},
                                     content_type="application/json").status_code, 403)
        response = client.post(endpoint, {"title": "Con token"}, content_type="application/json",
                               HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Form.objects.filter(code=response.json()["code"], creator=self.owner).exists())

    def test_partial_settings_preserve_hidden_fields_and_establecimientos(self):
        from django.utils import timezone
        self.form.is_quiz = True
        self.form.authenticated_responder = True
        self.form.start_date = timezone.now()
        self.form.end_date = self.form.start_date + timezone.timedelta(days=1)
        self.form.save()
        self.client.force_login(self.owner)
        response = self.client.post(reverse("formularios:edit_setting", args=[self.form.code]),
                                    {"collect_email": True}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.form.refresh_from_db()
        self.assertTrue(self.form.is_quiz)
        self.assertTrue(self.form.authenticated_responder)
        self.assertIsNotNone(self.form.start_date)
        self.assertIsNotNone(self.form.end_date)
        self.assertEqual(list(self.form.establecimientos.all()), [self.establecimiento])
        page = self.client.get(reverse("formularios:score", args=[self.form.code]))
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.establecimiento, page.context["establecimientos"])

    def test_question_editor_and_quiz_endpoints(self):
        from .models import Choices, Questions
        self.client.force_login(self.owner)
        def post(name, data):
            response = self.client.post(reverse("formularios:" + name, args=[self.form.code]),
                                        data, content_type="application/json")
            self.assertEqual(response.status_code, 200)
            return response.json()
        data = post("add_question", {})
        question = self.form.questions.get(pk=data["question"]["id"])
        self.assertEqual(question.question, data["question"]["question"])
        for kind in ("short", "paragraph", "checkbox", "multiple choice"):
            post("edit_question", {"id": question.pk, "question": "Editada", "question_type": kind, "required": True})
            question.refresh_from_db()
            self.assertEqual(question.question_type, kind)
        choice = post("add_choice", {"question": question.pk})
        post("edit_choice", {"id": choice["id"], "choice": 'Texto "con comillas"'})
        result = self.client.get(reverse("formularios:get_choice", args=[self.form.code, question.pk])).json()
        self.assertIn('Texto "con comillas"', [item["choice"] for item in result["choices"]])
        self.form.is_quiz = True
        self.form.save()
        post("edit_score", {"question_id": question.pk, "score": 5})
        post("answer_key", {"question_id": question.pk, "answer_key": choice["id"]})
        self.assertTrue(Choices.objects.get(pk=choice["id"]).is_answer)
        post("remove_choice", {"id": choice["id"]})
        response = self.client.delete(reverse("formularios:delete_question", args=[self.form.code, question.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Questions.objects.filter(pk=question.pk).exists())

    def test_required_checkbox_accepts_one_choice_and_optional_group_can_be_empty(self):
        from .models import Choices, Questions
        required = Questions.objects.create(question="Obligatoria", question_type="checkbox", required=True)
        optional = Questions.objects.create(question="Opcional", question_type="checkbox", required=False)
        choices = [Choices.objects.create(choice=label) for label in ("Uno", "Dos")]
        required.choices.add(*choices)
        optional.choices.add(Choices.objects.create(choice="Opcional"))
        self.form.questions.add(required, optional)
        self.client.force_login(self.visitor)
        response = self.client.post(reverse("formularios:submit_form", args=[self.form.code]),
                                    {str(required.pk): str(choices[0].pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Responses.objects.get(response_to=self.form).response.count(), 1)

    def test_all_creation_buttons_have_working_creation_endpoints(self):
        self.client.force_login(self.owner)
        for name in ('create_form', 'contact_form_template', 'customer_feedback_template', 'event_registration_template'):
            with self.subTest(view=name):
                before = Form.objects.count()
                response = self.client.post(reverse('formularios:' + name),
                                            {'title': 'Nueva encuesta'}, content_type='application/json')
                self.assertEqual(response.status_code, 200)
                created = Form.objects.get(code=response.json()['code'])
                self.assertEqual(created.creator, self.owner)
                self.assertEqual(created.background_color, "#f6f0ff")
                self.assertTrue(created.collect_email)
                self.assertTrue(created.collect_rut)
                self.assertTrue(created.collect_token)
                self.assertFalse(created.edit_after_submit)
                self.assertEqual(Form.objects.count(), before + 1)
                self.assertTrue(created.questions.exists())
