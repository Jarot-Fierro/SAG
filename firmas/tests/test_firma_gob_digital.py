import base64
import hashlib
import hmac
import json
from io import BytesIO
from datetime import datetime
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from uuid import uuid4
from zoneinfo import ZoneInfo
from xml.etree.ElementTree import fromstring

from django.test import SimpleTestCase, override_settings
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import NumberObject, NameObject, RectangleObject

from firmas.servicios import apis_firmagob_prueba as api
from firmas.tests import pdf_prueba


@override_settings(FIRMAGOB_TIMEOUT=10)
class SandboxTests(SimpleTestCase):
    pdf = pdf_prueba()
    firmado = b'%PDF-1.7 firmado'

    def test_datos_funcionario_nombre_compuesto_y_fallback(self):
        funcionario = SimpleNamespace(
            nombres='  Ana  María ', apellidos='Pérez  Soto', nombre='Nombre antiguo',
            cargo=' Directora  de Servicio ', establecimiento=SimpleNamespace(nombre=' Servicio de Salud '),
        )
        usuario = SimpleNamespace(funcionario=funcionario)
        datos = api.datos_funcionario_usuario(usuario)
        self.assertEqual(datos.nombre, 'Ana María Pérez Soto')
        self.assertEqual(datos.cargo, 'Directora de Servicio')
        self.assertEqual(datos.institucion, 'Servicio de Salud')
        funcionario.nombres = funcionario.apellidos = None
        funcionario.nombre = 'Nombre Completo Registrado'
        self.assertEqual(api.datos_funcionario_usuario(usuario).nombre, 'Nombre Completo Registrado')

    @patch('PIL.ImageDraw.ImageDraw.text')
    def test_etiqueta_muestra_datos_funcionario(self, texto):
        datos = api.DatosFuncionario('Ana María Pérez Soto', 'Directora de Servicio', 'Servicio de Salud')
        api.imagen_firma(api.AparienciaFirma(funcionario=datos))
        lineas = [llamada.args[1] for llamada in texto.call_args_list]
        self.assertIn(datos.nombre, lineas)
        self.assertIn(datos.cargo, lineas)
        self.assertIn(datos.institucion, lineas)
        self.assertNotIn('Titular de prueba · RUN 22222222', lineas)
        self.assertNotIn('Subsecretaría General de la Presidencia', lineas)
        self.assertTrue(any('Certificado sandbox' in linea for linea in lineas))

    def respuesta(self, **cambios):
        archivo = {'status': 'OK', 'checksum_original': hashlib.sha256(self.pdf).hexdigest(),
                   'content': base64.b64encode(self.firmado).decode(),
                   'checksum_signed': hashlib.sha256(self.firmado).hexdigest()}
        archivo.update(cambios)
        return json.dumps({'files': [archivo]}).encode()

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_sandbox_desatendido_y_contrato_jwt(self, abrir):
        abrir.return_value.open.return_value.__enter__.return_value.read.return_value = self.respuesta()
        with override_settings(FIRMAGOB_URL='https://produccion.invalid', FIRMAGOB_SECRET='otro'):
            self.assertEqual(api.firmar_pdf_sandbox(self.pdf), self.firmado)
        solicitud = abrir.return_value.open.call_args.args[0]
        self.assertEqual(solicitud.full_url, api.CERTIFICACION)
        self.assertIsNone(solicitud.get_header('Otp'))
        cuerpo = json.loads(solicitud.data)
        self.assertEqual(cuerpo['api_token_key'], 'sandbox')
        self.assertEqual(base64.b64decode(cuerpo['files'][0]['content']), self.pdf)
        visible = fromstring(cuerpo['files'][0]['layout']).find('./Application/Signature/Visible')
        self.assertEqual(visible.get('active'), 'true')
        self.assertEqual(visible.findtext('page'), 'LAST')
        self.assertEqual(visible.findtext('llx'), '45')
        self.assertEqual(visible.findtext('urx'), '245')
        imagen = Image.open(BytesIO(base64.b64decode(visible.findtext('BASE64VALUE'), validate=True)))
        self.assertEqual(imagen.format, 'PNG')
        cabecera, payload, firma = cuerpo['token'].split('.')
        esperado = base64.urlsafe_b64encode(hmac.new(
            api.SANDBOX_SECRET, f'{cabecera}.{payload}'.encode(), hashlib.sha256).digest()).rstrip(b'=').decode()
        self.assertEqual(firma, esperado)
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        self.assertEqual(claims['run'], '22222222')
        self.assertEqual(claims['purpose'], 'Desatendido')
        self.assertEqual(claims['entity'], 'Subsecretar\u00eda General de la Presidencia')
        ahora = datetime.now(ZoneInfo('America/Santiago')).replace(tzinfo=None)
        segundos = (datetime.fromisoformat(claims['expiration']) - ahora).total_seconds()
        self.assertTrue(0 < segundos <= 300)

    def test_layout_personalizado(self):
        apariencia = api.AparienciaFirma(titulo='Resolución <SAG> & prueba', detalle='Área de gestión',
                                         pagina='2', x=100, y=50, ancho=300, alto=150)
        visible = fromstring(api.construir_layout(apariencia)).find('./Application/Signature/Visible')
        self.assertEqual(visible.findtext('page'), '2')
        self.assertEqual(visible.findtext('llx'), '100')
        self.assertEqual(visible.findtext('lly'), '50')
        self.assertEqual(visible.findtext('urx'), '400')
        self.assertEqual(visible.findtext('ury'), '200')

    def test_pagina_y_posicion_deben_existir(self):
        for apariencia in [api.AparienciaFirma(pagina='2'), api.AparienciaFirma(x=500),
                           api.AparienciaFirma(y=750)]:
            with self.assertRaises(api.ErrorFirma):
                api.validar_pdf_apariencia(self.pdf, apariencia)
        for rotacion in [0, 90, 180, 270]:
            api.validar_pdf_apariencia(pdf_prueba(rotacion=rotacion), api.AparienciaFirma())

    def test_pdf_cifrado_o_escala_especial_no_se_admite(self):
        for cifrado in [True, False]:
            escritor = PdfWriter()
            pagina = escritor.add_blank_page(width=612, height=792)
            if cifrado:
                escritor.encrypt('clave-test')
            else:
                pagina[NameObject('/UserUnit')] = NumberObject(2)
            salida = BytesIO()
            escritor.write(salida)
            with self.assertRaises(api.ErrorFirma):
                api.validar_pdf_apariencia(salida.getvalue(), api.AparienciaFirma())

    def test_recorte_de_pagina(self):
        escritor = PdfWriter()
        pagina = escritor.add_blank_page(width=612, height=792)
        pagina.cropbox = RectangleObject([50, 50, 550, 750])
        salida = BytesIO()
        escritor.write(salida)
        with self.assertRaises(api.ErrorFirma):
            api.validar_pdf_apariencia(salida.getvalue(), api.AparienciaFirma())
        api.validar_pdf_apariencia(salida.getvalue(), api.AparienciaFirma(x=50, y=50))

    def test_geometria_segun_orientacion_visible(self):
        for rotacion, esperado in [(0, [0, 0, 612, 792]), (90, [0, 0, 792, 612]),
                                   (180, [0, 0, 612, 792]), (270, [0, 0, 792, 612])]:
            self.assertEqual(api.geometria_pdf(pdf_prueba(rotacion=rotacion)), [esperado])
        # La página girada admite posiciones que excederían el ancho sin rotar.
        api.validar_pdf_apariencia(pdf_prueba(rotacion=90), api.AparienciaFirma(x=400))

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_apariencia_invalida_no_envia(self, abrir):
        for apariencia in [api.AparienciaFirma(pagina='0'), api.AparienciaFirma(x=-1),
                           api.AparienciaFirma(titulo=''), api.AparienciaFirma(ancho=0)]:
            with self.assertRaises(api.ErrorFirma):
                api.firmar_pdf_sandbox(self.pdf, apariencia=apariencia)
        abrir.assert_not_called()

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_limite_incluye_layout(self, abrir):
        with patch.object(api, 'MAX_SOLICITUD', 1000), self.assertRaises(api.ErrorFirma):
            api.firmar_pdf_sandbox(self.pdf)
        abrir.assert_not_called()

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_pdf_invalido_no_se_envia(self, abrir):
        for pdf in [b'no pdf', b'%PDF-' + b'x' * api.MAX_PDF]:
            with self.assertRaises(api.ErrorFirma):
                api.firmar_pdf_sandbox(pdf)
        abrir.assert_not_called()

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_respuestas_invalidas(self, abrir):
        casos = [b'no json', b'null', b'{"files":[]}', self.respuesta(status='error'),
                 self.respuesta(checksum_original='otro'), self.respuesta(content='@@@'),
                 self.respuesta(checksum_signed='otro'), self.respuesta(content='bm8gcGRm')]
        for respuesta in casos:
            with self.subTest(respuesta=respuesta):
                abrir.return_value.open.return_value.__enter__.return_value.read.return_value = respuesta
                with self.assertRaises(api.ErrorFirma):
                    api.firmar_pdf_sandbox(self.pdf)

    @patch('firmas.servicios.apis_firmagob_prueba.build_opener')
    def test_errores_no_exponen_respuesta_ni_reintentan(self, abrir):
        for error in [HTTPError('url', 404, 'dato privado', {}, None), URLError('dato privado'), TimeoutError()]:
            abrir.return_value.open.reset_mock()
            abrir.return_value.open.side_effect = error
            with self.assertRaises(api.ErrorFirma) as contexto:
                api.firmar_pdf_sandbox(self.pdf)
            self.assertNotIn('dato privado', str(contexto.exception))
            abrir.return_value.open.assert_called_once()

    @patch('firmas.servicios.apis_firmagob_prueba.firmar_pdf_sandbox')
    def test_guardado_y_reenvio(self, firmar):
        firmar.return_value = self.firmado
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            operacion = uuid4()
            resultado = api.firmar_y_guardar_sandbox(self.pdf, 42, operacion)
            self.assertEqual((resultado / 'original.pdf').read_bytes(), self.pdf)
            self.assertEqual((resultado / 'firmado.pdf').read_bytes(), self.firmado)
            with self.assertRaises(api.OperacionRepetida):
                api.firmar_y_guardar_sandbox(self.pdf, 42, operacion)
            firmar.assert_called_once()

    @patch('firmas.servicios.apis_firmagob_prueba.firmar_pdf_sandbox', side_effect=api.ErrorFirma('fallo'))
    def test_fallo_api_conserva_original(self, firmar):
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            operacion = uuid4()
            with self.assertRaises(api.ErrorFirma):
                api.firmar_y_guardar_sandbox(self.pdf, 42, operacion)
            destino = api.carpeta_operacion(42, operacion)
            self.assertEqual((destino / 'original.pdf').read_bytes(), self.pdf)
            self.assertFalse((destino / 'firmado.pdf').exists())

    @patch('firmas.servicios.apis_firmagob_prueba.firmar_pdf_sandbox')
    def test_fallo_guardado_original_no_llama_api(self, firmar):
        with TemporaryDirectory() as carpeta, override_settings(FIRMAGOB_STORAGE_ROOT=carpeta):
            with patch('pathlib.Path.write_bytes', side_effect=OSError('disco lleno')):
                with self.assertRaises(api.ErrorFirma):
                    api.firmar_y_guardar_sandbox(self.pdf, 42, uuid4())
            firmar.assert_not_called()
