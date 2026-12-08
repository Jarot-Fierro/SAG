"""Firma de PDF en el sandbox desatendido de FirmaGob v2."""

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID
from xml.etree.ElementTree import Element, SubElement, tostring
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps
from django.conf import settings
from pypdf import PdfReader
from pypdf.errors import PdfReadError

CERTIFICACION = 'https://api.firma.cert.digital.gob.cl/firma/v2/files/tickets'
MAX_PDF = 3_700_000
MAX_SOLICITUD = 5_000_000
# Credencial pública del sandbox publicada en el manual; no es productiva.
SANDBOX_SECRET = b'27a216342c744f89b7b82fa290519ba0'
FUENTE_ETIQUETA = (Path(__file__).resolve().parents[2] / 'core' / 'static' / 'core' / 'libs'
                   / 'source-sans-3' / 'files' / 'source-sans-3-latin-400-normal.woff')
SELLO_FIRMAGOB = Path(__file__).resolve().parents[1] / 'static' / 'firmas' / 'media' / 'sello_firmagob.png'


class ErrorFirma(Exception):
    """Error comunicable al usuario sin exponer la respuesta remota."""


class OperacionRepetida(ErrorFirma):
    pass


@dataclass(frozen=True)
class DatosFuncionario:
    nombre: str
    cargo: str
    institucion: str

    def validar(self):
        for campo, limite in [('nombre', 511), ('cargo', 255), ('institucion', 200)]:
            valor = getattr(self, campo)
            if not isinstance(valor, str) or not valor.strip() or len(valor) > limite:
                raise ErrorFirma(f'Complete o corrija el dato «{campo}» del funcionario antes de firmar.')


def datos_funcionario_usuario(usuario):
    """La identidad visible proviene de la relación del usuario, nunca del POST."""
    funcionario = getattr(usuario, 'funcionario', None)
    if funcionario is None:
        raise ErrorFirma(
            'Su usuario no tiene un funcionario vinculado. Vincúlelo antes de generar la etiqueta de firma.')
    nombres = (funcionario.nombres or '').strip()
    apellidos = (funcionario.apellidos or '').strip()
    nombre = f'{nombres} {apellidos}' if nombres and apellidos else (funcionario.nombre or f'{nombres} {apellidos}')
    establecimiento = funcionario.establecimiento
    datos = DatosFuncionario(
        nombre=' '.join(nombre.split()),
        cargo=' '.join((funcionario.cargo or '').split()),
        institucion=' '.join(((establecimiento.nombre or '') if establecimiento else '').split()),
    )
    datos.validar()
    return datos


@dataclass(frozen=True)
class AparienciaFirma:
    titulo: str = 'Firmado por:'
    detalle: str = ''
    pagina: str = 'LAST'
    x: int = 45
    y: int = 45
    ancho: int = 200
    alto: int = 90
    funcionario: DatosFuncionario | None = None

    def validar(self):
        if self.funcionario is not None:
            self.funcionario.validar()
        if not isinstance(self.titulo, str) or not self.titulo.strip() or len(self.titulo) > 45:
            raise ErrorFirma('El título debe tener entre 1 y 45 caracteres.')
        if not isinstance(self.detalle, str) or len(self.detalle) > 70:
            raise ErrorFirma('El texto adicional admite hasta 70 caracteres.')
        if self.pagina != 'LAST' and not (
                isinstance(self.pagina, str) and self.pagina.isascii()
                and self.pagina.isdigit() and 1 <= int(self.pagina) <= 10000
        ):
            raise ErrorFirma('Indique LAST o un número de página desde 1.')
        for valor, minimo, maximo in [(self.x, 0, 2000), (self.y, 0, 2000),
                                      (self.ancho, 1, 1000), (self.alto, 1, 1000)]:
            if type(valor) is not int or not minimo <= valor <= maximo:
                raise ErrorFirma('Revise las coordenadas y dimensiones de la firma visible.')


def imagen_firma(apariencia):
    """Etiqueta visual con datos institucionales; el certificado sigue siendo sandbox."""
    apariencia.validar()
    imagen = Image.new('RGB', (1200, 530), 'white')
    dibujo = ImageDraw.Draw(imagen)
    try:
        with Image.open(SELLO_FIRMAGOB) as archivo:
            sello = ImageOps.contain(archivo.convert('RGBA'), (500, 500), Image.Resampling.LANCZOS)
            imagen.paste(sello, ((510 - sello.width) // 2, (530 - sello.height) // 2), sello)
    except (OSError, ValueError):
        raise ErrorFirma('No se pudo cargar el sello de FirmaGob. Revise el archivo sello_firmagob.png.') from None
    # Fuente ya distribuida por SAG, con tildes y eñes; sin depender de fuentes del SO.
    fuente = ImageFont.truetype(str(FUENTE_ETIQUETA), size=40)
    pequena = ImageFont.truetype(str(FUENTE_ETIQUETA), size=28)
    ahora = datetime.now(ZoneInfo('America/Santiago'))
    zona = 'CLST' if ahora.utcoffset() == timedelta(hours=-3) else 'CLT'
    funcionario = apariencia.funcionario
    bloques = [apariencia.titulo, funcionario.nombre if funcionario else 'Titular de prueba · RUN 22222222']
    if funcionario:
        bloques.append(funcionario.cargo)
    if apariencia.detalle.strip():
        bloques.append(apariencia.detalle)
    bloques.extend(['Fecha: ' + ahora.strftime('%d-%m-%Y %H:%M') + ' ' + zona,
                    funcionario.institucion if funcionario else 'Subsecretaría General de la Presidencia'])

    def lineas_texto(tipografia):
        lineas = []
        for bloque in bloques:
            linea = ''
            for palabra in ' '.join(bloque.split()).split(' '):
                candidato = (linea + ' ' + palabra).strip()
                if dibujo.textlength(candidato, font=tipografia) <= 625:
                    linea = candidato
                    continue
                if linea:
                    lineas.append(linea)
                    linea = ''
                # Solo divide una palabra si ella sola excede el ancho disponible.
                for caracter in palabra:
                    if linea and dibujo.textlength(linea + caracter, font=tipografia) > 625:
                        lineas.append(linea)
                        linea = ''
                    linea += caracter
            lineas.append(linea.strip())
        return lineas

    lineas = lineas_texto(fuente)
    while len(lineas) * (fuente.size + 5) > 390:
        fuente = ImageFont.truetype(str(FUENTE_ETIQUETA), size=fuente.size - 1)
        lineas = lineas_texto(fuente)
    for indice, linea in enumerate(lineas):
        dibujo.text((540, 43 + indice * (fuente.size + 5)), linea, font=fuente, fill='black')
    dibujo.text((540, 465), 'Certificado sandbox · Sin validez productiva', font=pequena, fill='#555555')
    salida = BytesIO()
    imagen.save(salida, format='PNG')
    return salida.getvalue()


def _leer_pdf(pdf):
    if not pdf.startswith(b'%PDF-') or len(pdf) > MAX_PDF:
        raise ErrorFirma('Seleccione un PDF de hasta 3,7 MB.')
    try:
        lector = PdfReader(BytesIO(pdf))
        if lector.is_encrypted:
            raise ErrorFirma('Use un PDF sin contraseña para la vista previa y la firma.')
        if not 1 <= len(lector.pages) <= 10000:
            raise ErrorFirma('El PDF debe contener entre 1 y 10000 páginas.')
        return lector
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise ErrorFirma('No se pudo leer el PDF. Seleccione un documento PDF válido.') from None


def _limites_pagina(pagina):
    if float(pagina.get('/UserUnit', 1)) != 1:
        raise ErrorFirma(
            'Este PDF utiliza una escala de página especial. Expórtelo con escala estándar antes de firmar.')
    media, crop = pagina.mediabox, pagina.cropbox
    if media.left != 0 or media.bottom != 0:
        raise ErrorFirma(
            'Este PDF utiliza un origen de página especial. Expórtelo con tamaño de página estándar antes de firmar.')
    left, bottom = max(media.left, crop.left), max(media.bottom, crop.bottom)
    right, top = min(media.right, crop.right), min(media.top, crop.top)
    # FirmaGob/iText compensa la rotación: el layout utiliza coordenadas de la página orientada.
    rotacion = pagina.rotation % 360
    if rotacion == 90:
        limites = [bottom, media.right - right, top, media.right - left]
    elif rotacion == 180:
        limites = [media.right - right, media.top - top, media.right - left, media.top - bottom]
    elif rotacion == 270:
        limites = [media.top - top, left, media.top - bottom, right]
    elif rotacion == 0:
        limites = [left, bottom, right, top]
    else:
        raise ErrorFirma('La rotación de página debe ser múltiplo de 90 grados.')
    return [float(valor) for valor in limites]


def geometria_pdf(pdf):
    """Metadatos para alinear el visor local con las coordenadas del proveedor, sin guardar el PDF."""
    try:
        return [_limites_pagina(pagina) for pagina in _leer_pdf(pdf).pages]
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise ErrorFirma('No se pudo leer la geometría del PDF.') from None


def validar_pdf_apariencia(pdf, apariencia):
    """Valida el rectángulo sobre la página orientada, sin modificar el original."""
    apariencia.validar()
    try:
        lector = _leer_pdf(pdf)
        numero = len(lector.pages) if apariencia.pagina == 'LAST' else int(apariencia.pagina)
        if not 1 <= numero <= len(lector.pages):
            raise ErrorFirma('La página seleccionada no existe en el PDF.')
        izquierda, abajo, derecha, arriba = _limites_pagina(lector.pages[numero - 1])
        if not (izquierda <= apariencia.x and abajo <= apariencia.y
                and apariencia.x + apariencia.ancho <= derecha
                and apariencia.y + apariencia.alto <= arriba):
            raise ErrorFirma('El recuadro de firma debe quedar completamente dentro de la página seleccionada.')
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise ErrorFirma('No se pudo leer el PDF. Seleccione un documento PDF válido.') from None


def construir_layout(apariencia):
    """XML del Anexo B; la imagen se incorpora durante la operación de firma."""
    apariencia.validar()
    raiz = Element('AgileSignerConfig')
    aplicacion = SubElement(raiz, 'Application', id='THIS-CONFIG')
    SubElement(aplicacion, 'pdfPassword')
    firma = SubElement(aplicacion, 'Signature')
    visible = SubElement(firma, 'Visible', active='true', layer2='false', label='true', pos='1')
    for etiqueta, valor in {
        'llx': apariencia.x, 'lly': apariencia.y,
        'urx': apariencia.x + apariencia.ancho, 'ury': apariencia.y + apariencia.alto,
        'page': apariencia.pagina, 'image': 'BASE64',
        'BASE64VALUE': base64.b64encode(imagen_firma(apariencia)).decode('ascii'),
    }.items():
        SubElement(visible, etiqueta).text = str(valor)
    return tostring(raiz, encoding='unicode')


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def carpeta_operacion(usuario_id, operacion):
    """Repositorio privado, separado de MEDIA_ROOT y de sus URLs públicas."""
    raiz = Path(getattr(settings, 'FIRMAGOB_STORAGE_ROOT', settings.BASE_DIR / 'var' / 'firmas'))
    return raiz / str(int(usuario_id)) / str(UUID(str(operacion)))


def _base64url(valor):
    return base64.urlsafe_b64encode(valor).rstrip(b'=')


def _jwt_sandbox():
    cabecera = _base64url(b'{"alg":"HS256","typ":"JWT"}')
    claims = {
        'run': '22222222',
        'entity': 'Subsecretaría General de la Presidencia',
        'purpose': 'Desatendido',
        'expiration': (datetime.now(ZoneInfo('America/Santiago')) + timedelta(minutes=5)).strftime(
            '%Y-%m-%dT%H:%M:%S'),
    }
    payload = _base64url(json.dumps(claims, ensure_ascii=False).encode('utf-8'))
    mensaje = cabecera + b'.' + payload
    firma = _base64url(hmac.new(SANDBOX_SECRET, mensaje, hashlib.sha256).digest())
    return (mensaje + b'.' + firma).decode('ascii')


def firmar_pdf_sandbox(pdf, *, apariencia=None):
    apariencia = apariencia if apariencia is not None else AparienciaFirma()
    validar_pdf_apariencia(pdf, apariencia)
    checksum = hashlib.sha256(pdf).hexdigest()
    layout = construir_layout(apariencia)
    cuerpo = json.dumps({
        'api_token_key': 'sandbox', 'token': _jwt_sandbox(),
        'files': [{
            'content-type': 'application/pdf',
            'content': base64.b64encode(pdf).decode('ascii'),
            'description': 'Prueba sandbox desatendida SAG', 'checksum': checksum,
            'layout': layout,
        }],
    }).encode('utf-8')
    if len(cuerpo) > MAX_SOLICITUD:
        raise ErrorFirma('La solicitud supera los 5 MB permitidos por FirmaGob.')
    solicitud = Request(CERTIFICACION, data=cuerpo, headers={
        'Content-Type': 'application/json', 'Accept': 'application/json',
    }, method='POST')
    try:
        # Sin OTP, redirecciones ni reintentos automáticos.
        with build_opener(SinRedirecciones()).open(
                solicitud, timeout=settings.FIRMAGOB_TIMEOUT,
        ) as respuesta:
            contenido = respuesta.read(15_000_001)
    except HTTPError as exc:
        estado = exc.code
        exc.close()
        raise ErrorFirma(f'FirmaGob rechazó la solicitud (HTTP {estado}). No se reintentó la firma.') from None
    except (URLError, TimeoutError, OSError):
        raise ErrorFirma('No se pudo confirmar la respuesta de FirmaGob. No se reintentó la firma.') from None
    try:
        if len(contenido) > 15_000_000:
            raise ValueError
        datos = json.loads(contenido)
        archivos = datos['files']
        if not isinstance(archivos, list) or len(archivos) != 1:
            raise ValueError
        archivo = archivos[0]
        if archivo['status'] != 'OK' or archivo['checksum_original'] != checksum:
            raise ValueError
        firmado = base64.b64decode(archivo['content'], validate=True)
        if not firmado.startswith(b'%PDF-'):
            raise ValueError
        if archivo.get('checksum_signed') is not None:
            if archivo['checksum_signed'] != hashlib.sha256(firmado).hexdigest():
                raise ValueError
        return firmado
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise ErrorFirma('FirmaGob devolvió un resultado inválido o una firma fallida.') from None


def firmar_y_guardar_sandbox(pdf, usuario_id, operacion, *, apariencia=None):
    """Reserva la operación antes de firmar y conserva el original si falla la API.

    La carpeta exclusiva evita firmas duplicadas al reenviar el mismo formulario.
    Una operación incierta o fallida requiere iniciar una nueva prueba explícitamente.
    """
    if not pdf.startswith(b'%PDF-') or len(pdf) > MAX_PDF:
        raise ErrorFirma('Seleccione un PDF de hasta 3,7 MB.')
    apariencia = apariencia if apariencia is not None else AparienciaFirma()
    validar_pdf_apariencia(pdf, apariencia)
    carpeta = carpeta_operacion(usuario_id, operacion)
    try:
        carpeta.parent.mkdir(parents=True, exist_ok=True)
        carpeta.mkdir()
    except FileExistsError:
        raise OperacionRepetida(
            'Esta solicitud ya fue enviada. Inicie otra prueba si necesita firmar nuevamente.') from None
    except OSError:
        raise ErrorFirma('No se pudo preparar el almacenamiento. No se envió el PDF a FirmaGob.') from None
    try:
        (carpeta / 'original.pdf').write_bytes(pdf)
    except OSError:
        raise ErrorFirma('No se pudo guardar el original. No se envió el PDF a FirmaGob.') from None
    firmado = firmar_pdf_sandbox(pdf, apariencia=apariencia)
    try:
        temporal = carpeta / 'firmado.tmp'
        temporal.write_bytes(firmado)
        temporal.replace(carpeta / 'firmado.pdf')
    except OSError:
        raise ErrorFirma(
            'FirmaGob respondió, pero no se pudo guardar el firmado. El original se conserva; no se reintentó la firma.') from None
    return carpeta
