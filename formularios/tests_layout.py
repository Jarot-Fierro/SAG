from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase


class FormLayoutTests(SimpleTestCase):
    def render_page(self, template, authenticated=True, context=None):
        request = RequestFactory().get('/formularios/')
        request.session = SimpleNamespace(get_expiry_age=lambda: 3600)
        request.user = SimpleNamespace(
            is_authenticated=True, is_staff=True, is_superuser=True,
            username='editor', establecimiento=None,
        ) if authenticated else AnonymousUser()
        return render_to_string(template, {
            'user': request.user,
            'form': {'title': 'Encuesta de prueba', 'code': 'test', 'questions': []},
            'forms': [],
            'global_establecimientos': [],
            **(context or {}),
        }, request=request)

    def test_internal_editor_keeps_tools_inside_core_shell(self):
        html = self.render_page('index/form.html')
        self.assertIn('app-header navbar', html)
        self.assertIn('app-sidebar bg-body-green', html)
        self.assertIn('app-footer', html)
        self.assertIn('customize-theme-btn', html)
        self.assertIn('modal-dialog modal-lg modal-dialog-scrollable', html)
        self.assertIn('data-bs-target="#setting"', html)
        self.assertNotIn('HurlUI.css', html)
        self.assertNotIn('index/style.css', html)
        self.assertIn('form-question-list', html)
        self.assertEqual(html.count('class="app-header'), 1)
        self.assertNotIn('id="mainNavbar"', html)
        self.assertNotIn('lib/bootstrap.bundle.js', html)
        self.assertEqual(html.count('src="/static/core/js/datatables.js"'), 1)
        self.assertIn('index/form.js', html)
        self.assertIn('index/common.js', html)

    def test_public_flow_has_institutional_identity_without_admin_navigation(self):
        for template in ('view_form', 'validate_form', 'form_response', 'already_voted', 'message'):
            for authenticated in (True, False):
                with self.subTest(template=template, authenticated=authenticated):
                    html = self.render_page('index/' + template + '.html', authenticated)
                    self.assertIn('formularios-public-header', html)
                    self.assertIn('app-footer', html)
                    self.assertNotIn('app-sidebar', html)
                    self.assertNotIn('app-header navbar', html)
                    self.assertEqual(html.count('lib/bootstrap.bundle.js'), 1)
                    self.assertNotRegex(html, r'<(?:script|link)[^>]+(?:src|href)=[\"\']https?://')

    def test_token_email_does_not_inherit_application_navigation_or_scripts(self):
        html = self.render_page('index/emails/token_email.html', False)
        self.assertIn('Token de acceso', html)
        self.assertNotIn('app-sidebar', html)
        self.assertNotIn('formularios-public-header', html)
        self.assertNotIn('<script', html)

    def test_internal_lists_and_response_tools_use_core_shell(self):
        for template in ('index', 'responses', 'score', 'view_forms_visits', 'view_visit_response'):
            with self.subTest(template=template):
                html = self.render_page('index/' + template + '.html')
                self.assertIn('app-header navbar', html)
                self.assertIn('app-sidebar bg-body-green', html)
                self.assertIn('app-footer', html)
                self.assertNotIn('id="mainNavbar"', html)

    def test_response_distribution_is_accessible_and_escapes_choice_labels(self):
        question = SimpleNamespace(id=1, question='Opciones', question_type='multiple choice')
        html = self.render_page('index/responses.html', context={
            'responsesSummary': [{'question': question, 'total_answers': 4, 'answers': []}],
            'filteredResponsesSummary': {'Opciones': {'<script>alert(1)</script>': 3}},
        })
        self.assertIn('role="progressbar"', html)
        self.assertIn('aria-valuenow="75"', html)
        self.assertIn('3 (75%)', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('Chart.min.js', html)

    def test_editing_a_response_keeps_the_required_rut_field(self):
        html = self.render_page('index/edit_response.html', context={
            'form': {'title': 'Encuesta', 'code': 'test', 'questions': [], 'collect_rut': True},
            'response': {'response_code': 'answer', 'responder_rut': '12345678-5'},
        })
        self.assertIn('name="rut-address"', html)
        self.assertIn('value="12345678-5"', html)
