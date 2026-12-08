import base64
import hashlib
import hmac
import json
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from uuid import uuid4

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse, resolve

from firmas import views_otp as views
from firmas.servicios import apis_firmagob_otp as api
from firmas.tests import pdf_prueba


CONFIG = dict(FIRMAGOB_URL=api.PRODUCCION, FIRMAGOB_TOKEN_KEY='erp-test-key',
              FIRMAGOB_SECRET='test-secret-privado', FIRMAGOB_ENTITY='Servicio de Salud Arauco',
              FIRMAGOB_TIMEOUT=10)


def usuario():
    return SimpleNamespace(pk=42, is_authenticated=True, is_superuser=True, funcionario=SimpleNamespace(
        rut='11.111.111-1', nombres='Ana María', apellidos='Pérez Soto', nombre='', cargo='Directora',
        establecimiento=SimpleNamespace(nombre='Institución de prueba'),
    ))


@override_settings(**CONFIG)
class FirmaAtendidaTests(SimpleTestCase):
    def setUp(self):
        self.pdf = pdf_prueba()
        self.firmado = b'%PDF-1.7 firmado simulado'
        self.user = usuario()
        self.titular = api.titular_usuario(self.user)

    def respuesta(self, **cambios):
        archivo = dict(status='OK', checksum_original=hashlib.sha256(self.pdf).hexdigest(),
                       content=base64.b64encode(self.firmado).decode(),
                       checksum_signed=hashlib.sha256(self.firmado).hexdigest())
        archivo.update(cambios)
        return json.dumps({'files': [archivo]}).encode()

    @patch('firmas.servicios.apis_firmagob_otp.build_opener')
    def test_jwt_institucional_y_otp_en_cabecera(self, abrir):
        abrir.return_value.open.return_value.__enter__.return_value.read.return_value = self.respuesta()
        self.assertEqual(api.firmar_pdf(self.pdf, self.titular, '654321'), self.firmado)
        solicitud = abrir.return_value.open.call_args.args[0]
        self.assertEqual(solicitud.full_url, api.PRODUCCION)
        self.assertEqual(solicitud.get_header('Otp'), '654321')
        cuerpo = json.loads(solicitud.data)
        self.assertEqual(cuerpo['api_token_key'], 'erp-test-key')
        self.assertNotIn('otp', cuerpo)
        cabecera, payload, firma = cuerpo['token'].split('.')
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        self.assertEqual(claims['run'], '11111111')
        self.assertEqual(claims['entity'], 'Servicio de Salud Arauco')
        self.assertEqual(claims['purpose'], 'Propósito General')
        esperado = base64.urlsafe_b64encode(hmac.new(
            CONFIG['FIRMAGOB_SECRET'].encode(), f'{cabecera}.{payload}'.encode(), hashlib.sha256,
        ).digest()).rstrip(b'=').decode()
        self.assertEqual(firma, esperado)

    @patch('firmas.servicios.apis_firmagob_otp.build_opener')
    def test_otp_y_configuracion_invalidos_no_envian(self, abrir):
        for otp in ['', None, '12345', '1234567', '123\n45']:
            with self.assertRaises(api.ErrorFirma):
                api.firmar_pdf(self.pdf, self.titular, otp)
        for config in [dict(FIRMAGOB_TOKEN_KEY='sandbox'), dict(FIRMAGOB_SECRET=''),
                       dict(FIRMAGOB_ENTITY=''), dict(FIRMAGOB_URL='https://otro.invalid')]:
            with override_settings(**config), self.assertRaises(api.ErrorFirma):
                api.firmar_pdf(self.pdf, self.titular, '654321')
        abrir.assert_not_called()

    def test_rut_solo_del_funcionario_y_dv_validado(self):
        self.assertEqual(self.titular.run, '11111111')
        self.user.funcionario.rut = '11.111.111-2'
        with self.assertRaises(api.ErrorFirma):
            api.titular_usuario(self.user)

    @patch('PIL.ImageDraw.ImageDraw.text')
    def test_etiqueta_productiva_sin_datos_sandbox(self, texto):
        api.imagen_firma(api.AparienciaFirma(funcionario=self.titular.datos))
        lineas = [llamada.args[1] for llamada in texto.call_args_list]
        self.assertIn(self.titular.datos.nombre, lineas)
        self.assertFalse(any('sandbox' in linea.lower() for linea in lineas))
        self.assertFalse(any('Titular de prueba' in linea for linea in lineas))

    @patch('firmas.servicios.apis_firmagob_otp.build_opener')
    def test_error_no_filtra_respuesta_y_no_reintenta(self, abrir):
        for error in [HTTPError('url', 412, 'secreto remoto', {}, BytesIO(b'secreto remoto')),
                      HTTPError('url', 429, 'secreto remoto', {}, None), URLError('secreto remoto')]:
            abrir.return_value.open.reset_mock()
            abrir.return_value.open.side_effect = error
            with self.assertRaises(api.ErrorFirma) as contexto:
                api.firmar_pdf(self.pdf, self.titular, '654321')
            self.assertNotIn('secreto remoto', str(contexto.exception))
            abrir.return_value.open.assert_called_once()

    @patch('firmas.servicios.apis_firmagob_otp.build_opener')
    def test_rechaza_respuestas_incoherentes(self, abrir):
        for respuesta in [b'null', b'no json', self.respuesta(status='error'),
                          self.respuesta(checksum_original='otro'), self.respuesta(checksum_signed='otro')]:
            abrir.return_value.open.return_value.__enter__.return_value.read.return_value = respuesta
            with self.assertRaises(api.ErrorFirma):
                api.firmar_pdf(self.pdf, self.titular, '654321')

    @patch('firmas.servicios.apis_firmagob_otp.firmar_pdf')
    def test_guardado_auditoria_sin_otp_y_reenvio(self, firmar):
        firmar.return_value = self.firmado
        operacion = uuid4()
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            resultado = api.firmar_y_guardar(self.pdf, 42, operacion, self.titular, '654321')
            self.assertIn('atendida', resultado.parts)
            self.assertEqual((resultado / 'original.pdf').read_bytes(), self.pdf)
            self.assertEqual((resultado / 'firmado.pdf').read_bytes(), self.firmado)
            metadata = (resultado / 'solicitud.json').read_text(encoding='utf-8')
            self.assertEqual(json.loads(metadata)['run'], '11111111')
            for secreto in ['654321', CONFIG['FIRMAGOB_SECRET'], CONFIG['FIRMAGOB_TOKEN_KEY']]:
                self.assertNotIn(secreto, metadata)
            with self.assertRaises(api.OperacionRepetida):
                api.firmar_y_guardar(self.pdf, 42, operacion, self.titular, '654321')
            firmar.assert_called_once()

    @patch('firmas.servicios.apis_firmagob_otp.firmar_pdf')
    def test_fallo_storage_no_envia(self, firmar):
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            with patch('pathlib.Path.write_bytes', side_effect=OSError('disco lleno')):
                with self.assertRaises(api.ErrorFirma):
                    api.firmar_y_guardar(self.pdf, 42, uuid4(), self.titular, '654321')
            firmar.assert_not_called()

    @patch('firmas.servicios.apis_firmagob_otp.firmar_pdf')
    def test_fallo_guardado_firmado_conserva_resultado_para_recuperar(self, firmar):
        firmar.return_value = self.firmado
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            with patch('pathlib.Path.replace', side_effect=OSError('disco lleno')):
                with self.assertRaises(api.ErrorGuardadoFirma) as contexto:
                    api.firmar_y_guardar(self.pdf, 42, uuid4(), self.titular, '654321')
            self.assertEqual(contexto.exception.contenido, self.firmado)


@override_settings(**CONFIG)
class VistaAtendidaTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = usuario()
        self.operacion = uuid4()

    def request(self, method='get', data=None):
        request = getattr(self.factory, method)('/firmas/', data or {})
        request.user = self.user
        return request

    def datos(self):
        return dict(titulo='Firmado por:', detalle='', pagina='LAST', x=45, y=45, ancho=200, alto=90,
                    documento=SimpleUploadedFile('acta.pdf', pdf_prueba()), otp='654321', consentimiento='on',
                    operacion=signing.dumps({'usuario': 42, 'id': str(self.operacion)}, salt=views.SALT))

    @patch('firmas.views_otp.render', return_value=HttpResponse())
    def test_pantalla_y_rutas_productivas(self, render):
        self.assertEqual(views.firmar(self.request()).status_code, 200)
        self.assertEqual(render.call_args.args[1], 'firmas/prueba/otp.html')
        self.assertFalse(render.call_args.args[2]['certificacion'])
        get_template('firmas/prueba/otp.html')
        get_template('firmas/prueba/resultado_otp.html')
        self.assertEqual(reverse('firmas:firmar'), '/firmas/')
        self.assertEqual(resolve('/firmas/').func.__module__, 'firmas.views_otp')
        self.assertEqual(resolve('/firmas/prueba/').func.__module__, 'firmas.views_prueba')

    @patch('firmas.views_otp.render', return_value=HttpResponse())
    @patch('firmas.views_otp.firmar_y_guardar')
    def test_sin_otp_sin_consentimiento_o_token_ajeno_no_firma(self, firmar, render):
        for cambio in [dict(otp=''), dict(otp='abc123'), dict(consentimiento=''),
                       dict(operacion=signing.dumps({'usuario': 99, 'id': str(self.operacion)}, salt=views.SALT))]:
            datos = self.datos()
            datos.update(cambio)
            views.firmar(self.request('post', datos))
            self.assertEqual(render.call_args.kwargs['status'], 400)
        firmar.assert_not_called()

    @patch('firmas.views_otp.firmar_y_guardar')
    def test_titular_del_usuario_e_ignora_datos_post(self, firmar):
        datos = self.datos()
        datos.update(run='22222222', entidad='Otra entidad', nombre='Otra persona')
        respuesta = views.firmar(self.request('post', datos))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(firmar.call_args.args[3].run, '11111111')
        self.assertEqual(firmar.call_args.args[3].entidad, 'Servicio de Salud Arauco')
        self.assertEqual(firmar.call_args.args[4], '654321')
        self.assertEqual(respuesta.url, reverse('firmas:documento', args=[self.operacion]))

    @patch('firmas.views_otp.imagen_firma', return_value=b'png')
    @patch('firmas.views_otp.firmar_y_guardar')
    def test_preview_no_requiere_ni_reenvia_otp(self, firmar, imagen):
        datos = self.datos()
        datos.pop('otp')
        datos.pop('documento')
        self.assertEqual(views.vista_etiqueta(self.request('post', datos)).status_code, 200)
        self.assertEqual(imagen.call_args.args[0].funcionario.nombre, 'Ana María Pérez Soto')
        firmar.assert_not_called()

    @patch('firmas.views_otp.render', return_value=HttpResponse())
    def test_otp_no_reaparece_en_formulario(self, render):
        datos = self.datos()
        datos['consentimiento'] = ''
        views.firmar(self.request('post', datos))
        form = render.call_args.args[2]['form']
        self.assertNotIn('654321', str(form['otp']))

    @patch('firmas.views_otp.firmar_y_guardar', side_effect=api.ErrorGuardadoFirma(b'%PDF-recuperar'))
    def test_descarga_resultado_si_falla_almacenamiento(self, firmar):
        respuesta = views.firmar(self.request('post', self.datos()))
        self.assertIn('firmado-recuperar-', respuesta['Content-Disposition'])
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-recuperar')
        self.assertIn('no-store', respuesta['Cache-Control'])
        respuesta.close()

    def test_acceso_y_descargas_por_propietario(self):
        self.user.is_superuser = False
        with self.assertRaises(PermissionDenied):
            views.firmar(self.request())
        self.user.is_superuser = True
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            destino = api.carpeta_operacion(42, self.operacion)
            destino.mkdir(parents=True)
            (destino / 'firmado.pdf').write_bytes(b'%PDF-firmado')
            descarga = views.descargar(self.request(), self.operacion, 'firmado')
            self.assertEqual(b''.join(descarga.streaming_content), b'%PDF-firmado')
            descarga.close()
            self.user.pk = 43
            with self.assertRaises(Http404):
                views.descargar(self.request(), self.operacion, 'firmado')
