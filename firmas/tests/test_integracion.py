import base64
import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.template import Context, Engine
from django.test import RequestFactory, SimpleTestCase, override_settings

from firmas.forms import FirmaDocumentoForm
from firmas.integracion import FirmaDocumentoView
from firmas.servicios import (
    DocumentoParaFirmar, ErrorFirma, FirmaGuardada, crear_operacion_documento,
    firmar_documento_formulario, titular_usuario, validar_operacion_documento,
)
from firmas.tests import pdf_prueba
from firmas.tests.test_firma_atendida import CONFIG, usuario


@override_settings(**CONFIG)
class IntegracionTests(SimpleTestCase):
    def setUp(self):
        self.user = usuario()
        self.documento = DocumentoParaFirmar(pdf_prueba(), 'otra_app:documento:123', 'acta.pdf')
        self.factory = RequestFactory()

    def datos(self):
        return dict(titulo='Firmado por:', detalle='', pagina='LAST', x=45, y=45, ancho=200, alto=90,
                    otp='654321', consentimiento='on',
                    operacion=crear_operacion_documento(self.user, self.documento))

    def formulario(self, datos=None, documento=None):
        return FirmaDocumentoForm(datos if datos is not None else self.datos(),
                                  pdf=(documento or self.documento).contenido,
                                  funcionario=titular_usuario(self.user).datos)

    def request(self, method='get', data=None, accion=''):
        url = '/otra-app/documentos/123/firmar/' + (f'?accion={accion}' if accion else '')
        request = getattr(self.factory, method)(url, data or {})
        request.user = self.user
        return request

    def vista(self, documento=None, permitida=True):
        servidor = documento or self.documento

        class VistaEjemplo(FirmaDocumentoView):
            def test_func(self):
                return permitida

            def obtener_documento(self):
                return servidor

        return VistaEjemplo.as_view()

    def test_formulario_documento_existente_no_pide_archivo(self):
        form = self.formulario()
        self.assertNotIn('documento', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.obtener_pdf(), self.documento.contenido)
        self.assertNotIn('654321', str(form['otp']))
        for cambio in [dict(otp=''), dict(consentimiento=''), dict(x=999), dict(pagina='2')]:
            datos = self.datos()
            datos.update(cambio)
            self.assertFalse(self.formulario(datos).is_valid())

    def test_token_vinculado_a_usuario_referencia_y_contenido(self):
        token = self.datos()['operacion']
        self.assertIsNotNone(validar_operacion_documento(token, self.user, self.documento))
        for documento in [replace(self.documento, referencia='otra_app:documento:456'),
                          replace(self.documento, contenido=pdf_prueba(rotacion=90))]:
            with self.assertRaises(ErrorFirma):
                validar_operacion_documento(token, self.user, documento)
        self.user.pk = 99
        with self.assertRaises(ErrorFirma):
            validar_operacion_documento(token, self.user, self.documento)

    def test_token_alterado_o_vencido(self):
        token = self.datos()['operacion']
        with self.assertRaises(ErrorFirma):
            validar_operacion_documento('alterado-' + token, self.user, self.documento)
        futuro = time.time() + 1801
        with patch('django.core.signing.time.time', return_value=futuro), self.assertRaises(ErrorFirma):
            validar_operacion_documento(token, self.user, self.documento)

    @patch('firmas.servicios.integracion.firmar_y_guardar')
    def test_servicio_reutilizable_devuelve_resultado_y_referencia(self, firmar):
        firmar.return_value = Path('carpeta-privada')
        resultado = firmar_documento_formulario(self.formulario(), self.user, self.documento)
        self.assertIsInstance(resultado, FirmaGuardada)
        self.assertEqual(resultado.referencia, self.documento.referencia)
        self.assertEqual(resultado.firmado, Path('carpeta-privada/firmado.pdf'))
        self.assertEqual(firmar.call_args.args[0], self.documento.contenido)
        self.assertEqual(firmar.call_args.kwargs['referencia'], self.documento.referencia)

    @patch('firmas.servicios.integracion.firmar_y_guardar')
    def test_no_firma_un_pdf_distinto_al_validado(self, firmar):
        distinto = replace(self.documento, contenido=pdf_prueba(rotacion=90))
        with self.assertRaises(ErrorFirma):
            firmar_documento_formulario(self.formulario(), self.user, distinto)
        firmar.assert_not_called()

    def test_vista_denegada_por_defecto_y_en_acciones_del_visor(self):
        for accion in ['', 'pdf', 'geometria', 'etiqueta']:
            with self.subTest(accion=accion), self.assertRaises(PermissionDenied):
                self.vista(permitida=False)(self.request(accion=accion))
        with self.assertRaises(PermissionDenied):
            FirmaDocumentoView.as_view()(self.request())

    def test_usuario_anonimo_es_redirigido_sin_entregar_pdf(self):
        self.user.is_authenticated = False
        respuesta = self.vista()(self.request(accion='pdf'))
        self.assertEqual(respuesta.status_code, 302)

    @patch('firmas.integracion.render', return_value=HttpResponse())
    def test_pantalla_prepara_endpoints_y_formulario_sin_upload(self, render):
        self.vista()(self.request())
        contexto = render.call_args.args[2]
        self.assertEqual(contexto['documento_url'], '/otra-app/documentos/123/firmar/?accion=pdf')
        self.assertEqual(contexto['etiqueta_url'], '/otra-app/documentos/123/firmar/?accion=etiqueta')
        self.assertEqual(contexto['documento_nombre'], 'acta.pdf')
        self.assertNotIn('documento', contexto['form'].fields)
        token = contexto['form'].initial['operacion']
        validar_operacion_documento(token, self.user, self.documento)

    @patch('firmas.servicios.integracion.firmar_y_guardar')
    def test_previews_no_firman_ni_aceptan_otro_pdf(self, firmar):
        respuesta = self.vista()(self.request(accion='pdf'))
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertEqual(b''.join(respuesta.streaming_content), self.documento.contenido)
        respuesta.close()
        respuesta = self.vista()(self.request('post', {
            'documento': SimpleUploadedFile('otro.pdf', b'no pdf'), 'otp': '111111',
        }, 'geometria'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(json.loads(respuesta.content)['paginas'], [[0, 0, 612, 792]])
        respuesta = self.vista()(self.request('post', self.datos(), 'etiqueta'))
        self.assertEqual(respuesta['Content-Type'], 'image/png')
        firmar.assert_not_called()

    @patch('firmas.integracion.render', return_value=HttpResponse())
    @patch('firmas.servicios.integracion.firmar_y_guardar')
    def test_documento_modificado_desde_get_bloquea_firma(self, firmar, render):
        datos = self.datos()
        nuevo = replace(self.documento, contenido=pdf_prueba(rotacion=90))
        self.vista(nuevo)(self.request('post', datos))
        self.assertTrue(render.call_args.args[2]['form'].non_field_errors())
        firmar.assert_not_called()

    @patch('firmas.servicios.apis_firmagob.build_opener')
    def test_flujo_completo_documento_existente_y_bloqueo_de_reenvio(self, abrir):
        firmado = b'%PDF-1.7 resultado simulado'
        abrir.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps({'files': [{
            'status': 'OK', 'checksum_original': hashlib.sha256(self.documento.contenido).hexdigest(),
            'checksum_signed': hashlib.sha256(firmado).hexdigest(),
            'content': base64.b64encode(firmado).decode(),
        }]}).encode()
        # La política del módulo permite a este usuario, aunque no sea superusuario.
        self.user.is_superuser = False
        datos = self.datos()
        datos['documento'] = SimpleUploadedFile('sustituido.pdf', pdf_prueba(rotacion=90))
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            respuesta = self.vista()(self.request('post', datos))
            self.assertEqual(b''.join(respuesta.streaming_content), firmado)
            respuesta.close()
            cuerpo = json.loads(abrir.return_value.open.call_args.args[0].data)
            self.assertEqual(base64.b64decode(cuerpo['files'][0]['content']), self.documento.contenido)
            metadata = list(Path(carpeta).rglob('solicitud.json'))[0].read_text(encoding='utf-8')
            self.assertEqual(json.loads(metadata)['referencia'], self.documento.referencia)
            self.assertNotIn('654321', metadata)
            with patch('firmas.integracion.render', return_value=HttpResponse()) as render:
                self.vista()(self.request('post', datos))
                self.assertEqual(render.call_args.kwargs['status'], 409)
            abrir.return_value.open.assert_called_once()

    def test_componente_reutilizable_renderiza_campos_y_urls(self):
        base = Path(__file__).resolve().parents[1] / 'templates'
        engine = Engine(dirs=[base], libraries={'static': 'django.templatetags.static'})
        template = engine.get_template('firmas/componentes/formulario.html')
        form = FirmaDocumentoForm(pdf=self.documento.contenido,
                                  initial={'operacion': self.datos()['operacion']})
        html = template.render(Context(dict(form=form, documento_nombre='acta.pdf',
                                            documento_url='/modulo/123/?accion=pdf',
                                            etiqueta_url='/modulo/123/?accion=etiqueta',
                                            geometria_url='/modulo/123/?accion=geometria')))
        self.assertNotIn('type="file"', html)
        self.assertIn('name="otp"', html)
        self.assertIn('data-documento-url="/modulo/123/?accion=pdf"', html)
