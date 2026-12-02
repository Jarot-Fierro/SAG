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
        html = self.render_page('formularios/form.html')
        self.assertIn('app-header navbar', html)
        self.assertIn('app-sidebar bg-body-green', html)
        self.assertIn('app-footer', html)
        self.assertIn('customize-theme-btn', html)
        self.assertIn('modal-dialog modal-lg modal-dialog-scrollable', html)
        self.assertIn('data-bs-target="#setting"', html)
        self.assertNotIn('HurlUI.css', html)
        self.assertNotIn('formularios/style.css', html)
        self.assertIn('form-question-list', html)
        self.assertEqual(html.count('class="app-header'), 1)
        self.assertNotIn('id="mainNavbar"', html)
        self.assertNotIn('lib/bootstrap.bundle.js', html)
        self.assertEqual(html.count('src="/static/core/libs/datatables/js/datatables.js"'), 1)
        self.assertIn('formularios/form.js', html)
        self.assertIn('formularios/common.js', html)

    def test_form_views_share_base_blocks_for_all_visitors(self):
        for template in ('view_form', 'edit_response', 'response',
                         'form_response', 'already_voted', 'message',
                         'funcionario_form', 'funcionarios_import'):
            for authenticated in (True, False):
                with self.subTest(template=template, authenticated=authenticated):
                    html = self.render_page('formularios/' + template + '.html', authenticated, {
                        'response': {'response_code': 'answer'},
                    })
                    self.assertIn('app-header navbar', html)
                    self.assertIn('app-sidebar bg-body-green', html)
                    self.assertIn('app-footer', html)
                    self.assertIn('formularios-module app-content', html)
                    self.assertNotIn('formularios/shell.css', html)
                    self.assertEqual(html.count('formularios/common.js'), 1)
                    self.assertNotIn('formularios/ui.js', html)
                    self.assertNotIn('lib/bootstrap.bundle.js', html)
                    self.assertEqual(html.count('src="/static/core/libs/datatables/js/datatables.js"'), 1)

    def test_token_email_does_not_inherit_application_navigation_or_scripts(self):
        html = self.render_page('formularios/emails/token_email.html', False)
        self.assertIn('Token de acceso', html)
        self.assertNotIn('app-sidebar', html)
        self.assertNotIn('formularios-public-header', html)
        self.assertNotIn('<script', html)

    def test_internal_lists_and_response_tools_use_core_shell(self):
        for template in ('index', 'responses', 'score', 'view_forms_visits', 'view_visit_response'):
            with self.subTest(template=template):
                html = self.render_page('formularios/' + template + '.html')
                self.assertIn('app-header navbar', html)
                self.assertIn('app-sidebar bg-body-green', html)
                self.assertIn('app-footer', html)
                self.assertNotIn('id="mainNavbar"', html)

    def test_response_distribution_is_accessible_and_escapes_choice_labels(self):
        question = SimpleNamespace(id=1, question='Opciones', question_type='multiple choice')
        html = self.render_page('formularios/responses.html', context={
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
        html = self.render_page('formularios/edit_response.html', context={
            'form': {'title': 'Encuesta', 'code': 'test', 'questions': [], 'collect_rut': True},
            'response': {'response_code': 'answer', 'responder_rut': '12345678-5'},
        })
        self.assertIn('name="rut-address"', html)
        self.assertIn('value="12345678-5"', html)

    def test_creation_page_initializes_runtime_without_module_styles(self):
        html = self.render_page('formularios/index.html')
        self.assertIn('window.APP_URL_PREFIX = "/formularios/"', html)
        self.assertIn("csrfMeta.name = 'csrf-token'", html)
        self.assertEqual(html.count('src="/static/formularios/common.js"'), 1)
        self.assertEqual(html.count('src="/static/formularios/session_timeout.js"'), 1)
        self.assertNotIn('formularios/shell.css', html)
        self.assertLess(html.index('src="/static/formularios/common.js"'), html.index('src="/static/formularios/index.js"'))

    def test_app_scripts_exist_load_once_and_follow_their_dependencies(self):
        import re
        from collections import Counter
        from django.contrib.staticfiles import finders
        pages = {
            'index': 'index.js', 'form': 'form.js', 'responses': 'responses.js',
            'score': 'score.js', 'view_form': 'viewform.js', 'edit_response': 'viewform.js',
            'funcionarios_list': 'funcionarios_datatable.js',
            'view_forms_visits': None, 'view_visit_response': None, 'response': None,
            'validate_form': None, 'funcionarios_import': None, 'funcionario_form': None,
        }
        for page, page_script in pages.items():
            with self.subTest(page=page):
                html = self.render_page('formularios/' + page + '.html', context={
                    'response': {'response_code': 'answer'},
                })
                sources = re.findall(r'<script[^>]+src=[\"\']([^\"\']+)', html)
                self.assertFalse(any('/static/index/' in source for source in sources))
                app_scripts = [source for source in sources if source.startswith('/static/formularios/')]
                self.assertTrue(app_scripts)
                self.assertTrue(all(count == 1 for count in Counter(app_scripts).values()))
                for source in app_scripts:
                    self.assertIsNotNone(finders.find(source.removeprefix('/static/')), source)
                self.assertEqual(sources.count('/static/formularios/common.js'), 1)
                self.assertEqual(sources.count('/static/formularios/session_timeout.js'), 1)
                self.assertEqual(sources.count('/static/core/libs/datatables/js/datatables.js'), 1)
                if page_script:
                    path = '/static/formularios/' + page_script
                    self.assertIn(path, sources)
                    self.assertLess(sources.index('/static/formularios/common.js'), sources.index(path))
