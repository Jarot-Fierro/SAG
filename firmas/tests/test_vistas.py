from tempfile import TemporaryDirectory
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse
from PIL import Image

from firmas import views_prueba as views
from firmas.tests import pdf_prueba


class PruebaVistaTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = SimpleNamespace(pk=42, is_authenticated=True, is_superuser=True)
        self.user.funcionario = SimpleNamespace(
            nombres='Ana María', apellidos='Pérez Soto', nombre='Nombre antiguo',
            cargo='Directora', establecimiento=SimpleNamespace(nombre='Institución de prueba'),
        )
        self.operacion = uuid4()

    def request(self, method='get', data=None):
        request = getattr(self.factory, method)('/firmas/prueba/', data or {})
        request.user = self.user
        return request

    def datos(self):
        return {'operacion': signing.dumps({'usuario': 42, 'id': str(self.operacion)}, salt=views.SALT),
                'titulo': 'Firmado electrónicamente', 'detalle': 'Prueba SAG', 'pagina': 'LAST',
                'x': '36', 'y': '36', 'ancho': '324', 'alto': '144',
                'documento': SimpleUploadedFile('acta.pdf', pdf_prueba())}

    @patch('firmas.views_prueba.render', return_value=HttpResponse())
    def test_pantalla_y_templates(self, render):
        self.assertEqual(views.prueba(self.request()).status_code, 200)
        form = render.call_args.args[2]['form']
        self.assertIn('operacion', form.initial)
        get_template('firmas/prueba/sandbox.html')
        get_template('firmas/prueba/resultado_sandbox.html')
        self.assertEqual(reverse('firmas:prueba'), '/firmas/prueba/')

    def test_acceso_restringido(self):
        self.user.is_superuser = False
        with self.assertRaises(PermissionDenied):
            views.prueba(self.request())
        with self.assertRaises(PermissionDenied):
            views.descargar(self.request(), self.operacion, 'original')
        with self.assertRaises(PermissionDenied):
            views.vista_etiqueta(self.request('post', self.datos()))

    @patch('firmas.views_prueba.imagen_firma', return_value=b'png-de-prueba')
    def test_preview_identidad_proviene_del_usuario_no_del_post(self, imagen):
        datos = self.datos()
        datos.update(nombre='Nombre falsificado', cargo='Cargo falso', institucion='Otra entidad', funcionario='999')
        self.assertEqual(views.vista_etiqueta(self.request('post', datos)).status_code, 200)
        funcionario = imagen.call_args.args[0].funcionario
        self.assertEqual(funcionario.nombre, 'Ana María Pérez Soto')
        self.assertEqual(funcionario.cargo, 'Directora')
        self.assertEqual(funcionario.institucion, 'Institución de prueba')

    @patch('firmas.views_prueba.firmar_y_guardar_sandbox')
    @patch('firmas.views_prueba.render', return_value=HttpResponse())
    def test_datos_incompletos_bloquean_preview_y_firma(self, render, firmar):
        original = self.user.funcionario
        for campo in ['sin_funcionario', 'nombre', 'cargo', 'institucion']:
            self.user.funcionario = SimpleNamespace(**vars(original))
            if campo == 'sin_funcionario':
                self.user.funcionario = None
            elif campo == 'nombre':
                self.user.funcionario.nombres = self.user.funcionario.apellidos = self.user.funcionario.nombre = ''
            elif campo == 'cargo':
                self.user.funcionario.cargo = ''
            else:
                self.user.funcionario.establecimiento = None
            with self.subTest(campo=campo):
                self.assertEqual(views.vista_etiqueta(self.request('post', self.datos())).status_code, 400)
                views.prueba(self.request('post', self.datos()))
                self.assertEqual(render.call_args.kwargs['status'], 400)
                self.assertTrue(render.call_args.args[2]['error_funcionario'])
        firmar.assert_not_called()

    @patch('firmas.views_prueba.firmar_y_guardar_sandbox')
    def test_vista_etiqueta_no_firma_ni_requiere_pdf(self, firmar):
        datos = self.datos()
        datos.pop('documento')
        datos.pop('operacion')
        respuesta = views.vista_etiqueta(self.request('post', datos))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'image/png')
        self.assertIn('no-store', respuesta['Cache-Control'])
        imagen = Image.open(BytesIO(respuesta.content))
        self.assertEqual(imagen.size, (1200, 530))
        self.assertEqual(imagen.getpixel((900, 5)), (255, 255, 255))
        self.assertGreater(len(imagen.crop((0, 0, 510, 530)).getcolors(1000000)), 1)
        firmar.assert_not_called()

    def test_etiqueta_invalida_y_metodo(self):
        datos = self.datos()
        datos['titulo'] = ''
        self.assertEqual(views.vista_etiqueta(self.request('post', datos)).status_code, 400)
        self.assertEqual(views.vista_etiqueta(self.request()).status_code, 405)

    @patch('firmas.views_prueba.firmar_y_guardar_sandbox')
    def test_metadatos_preview_no_firma_ni_guarda(self, firmar):
        respuesta = views.vista_geometria(self.request('post', {
            'documento': SimpleUploadedFile('acta.pdf', pdf_prueba(rotacion=90)),
        }))
        self.assertEqual(respuesta.status_code, 200)
        self.assertJSONEqual(respuesta.content, {'paginas': [[0, 0, 792, 612]]})
        self.assertIn('no-store', respuesta['Cache-Control'])
        firmar.assert_not_called()
        self.assertEqual(views.vista_geometria(self.request('post', {})).status_code, 400)
        self.assertEqual(views.vista_geometria(self.request('post', {
            'documento': SimpleUploadedFile('acta.pdf', b'no pdf'),
        })).status_code, 400)

    @patch('firmas.servicios.apis_firmagob_prueba.firmar_pdf_sandbox', return_value=b'%PDF-firmado')
    @patch('firmas.views_prueba.render', return_value=HttpResponse())
    def test_firma_redirect_descargas_y_reenvio(self, render, firmar):
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            respuesta = views.prueba(self.request('post', self.datos()))
            self.assertEqual(respuesta.status_code, 302)
            self.assertEqual(respuesta.url, reverse('firmas:resultado', args=[self.operacion]))
            self.assertIn('no-store', respuesta['Cache-Control'])
            for tipo, esperado in [('original', pdf_prueba()), ('firmado', b'%PDF-firmado')]:
                descarga = views.descargar(self.request(), self.operacion, tipo)
                self.assertEqual(b''.join(descarga.streaming_content), esperado)
                self.assertIn('attachment', descarga['Content-Disposition'])
                descarga.close()
            views.prueba(self.request('post', self.datos()))
            self.assertEqual(render.call_args.kwargs['status'], 409)
            firmar.assert_called_once()
            self.assertEqual(firmar.call_args.kwargs['apariencia'].detalle, 'Prueba SAG')
            self.assertEqual(firmar.call_args.kwargs['apariencia'].funcionario.nombre, 'Ana María Pérez Soto')
            self.user.pk = 43
            with self.assertRaises(Http404):
                views.descargar(self.request(), self.operacion, 'firmado')

    @patch('firmas.views_prueba.firmar_y_guardar_sandbox')
    @patch('firmas.views_prueba.render', return_value=HttpResponse())
    def test_formulario_invalido_no_firma(self, render, firmar):
        for caso in ['pdf', 'token', 'usuario', 'tamano']:
            datos = self.datos()
            if caso == 'pdf':
                datos['documento'] = SimpleUploadedFile('acta.pdf', b'no pdf')
            elif caso == 'token':
                datos['operacion'] = 'alterado'
            elif caso == 'usuario':
                datos['operacion'] = signing.dumps({'usuario': 99, 'id': str(self.operacion)}, salt=views.SALT)
            else:
                datos['documento'] = SimpleUploadedFile('acta.pdf', b'%PDF-' + b'x' * 3_700_000)
            views.prueba(self.request('post', datos))
            self.assertEqual(render.call_args.kwargs['status'], 400)
        firmar.assert_not_called()

    @patch('firmas.views_prueba.firmar_y_guardar_sandbox')
    @patch('firmas.views_prueba.render', return_value=HttpResponse())
    def test_apariencia_invalida_no_firma(self, render, firmar):
        for campo, valor in [('pagina', '0'), ('pagina', '<page>'), ('x', '-1'),
                             ('ancho', '0'), ('alto', '0'), ('titulo', 'x' * 46)]:
            datos = self.datos()
            datos[campo] = valor
            views.prueba(self.request('post', datos))
            self.assertEqual(render.call_args.kwargs['status'], 400)
        firmar.assert_not_called()

    def test_descarga_inexistente_y_tipo_invalido(self):
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            with self.assertRaises(Http404):
                views.descargar(self.request(), self.operacion, 'firmado')
            with self.assertRaises(Http404):
                views.descargar(self.request(), self.operacion, '../otro')
            with self.assertRaises(Http404):
                views.resultado(self.request(), self.operacion)
