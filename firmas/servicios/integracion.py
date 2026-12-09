"""Operaciones reutilizables para integrar documentos de otras apps sin depender de sus modelos."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from django.core import signing

from .apis_firmagob import ErrorFirma, firmar_y_guardar, titular_usuario

SALT_DOCUMENTO = 'firmas.documento.v1'
VIGENCIA_OPERACION = 1800


@dataclass(frozen=True)
class DocumentoParaFirmar:
    """Contenido y referencia obtenidos en el servidor después de comprobar permisos."""

    contenido: bytes
    referencia: str
    nombre: str = 'documento.pdf'

    def __post_init__(self):
        if not isinstance(self.contenido, bytes):
            raise TypeError('contenido debe ser bytes.')
        if not isinstance(self.referencia, str) or not self.referencia.strip() or len(self.referencia) > 255:
            raise ValueError('referencia debe identificar el documento en su app (máximo 255 caracteres).')
        if not isinstance(self.nombre, str) or not self.nombre.strip():
            raise ValueError('nombre debe identificar el PDF mostrado al usuario.')


@dataclass(frozen=True)
class FirmaGuardada:
    operacion: UUID
    carpeta: Path
    referencia: str

    @property
    def original(self):
        return self.carpeta / 'original.pdf'

    @property
    def firmado(self):
        return self.carpeta / 'firmado.pdf'


def crear_operacion_documento(usuario, documento):
    """Token de formulario vinculado al usuario, al recurso y a los bytes revisados."""
    return signing.dumps({
        'usuario': str(usuario.pk), 'operacion': str(uuid4()),
        'referencia': documento.referencia,
        'checksum': hashlib.sha256(documento.contenido).hexdigest(),
    }, salt=SALT_DOCUMENTO)


def validar_operacion_documento(token, usuario, documento):
    try:
        datos = signing.loads(token, salt=SALT_DOCUMENTO, max_age=VIGENCIA_OPERACION)
        if (datos['usuario'] != str(usuario.pk) or datos['referencia'] != documento.referencia
                or datos['checksum'] != hashlib.sha256(documento.contenido).hexdigest()):
            raise ValueError
        return UUID(datos['operacion'])
    except (signing.BadSignature, ValueError, TypeError, KeyError):
        raise ErrorFirma('La solicitud venció, cambió el documento o no corresponde a su usuario. Vuelva a revisarlo antes de firmar.') from None


def firmar_documento_formulario(form, usuario, documento):
    """Valida la autorización y firma el PDF del servidor; no guarda relaciones de otras apps.

    El llamador debe comprobar sus permisos y cargar nuevamente el documento actual
    en cada petición. No ejecutar automáticamente tras timeouts o errores.
    """
    if not usuario.is_authenticated:
        raise ErrorFirma('Debe iniciar sesión para firmar.')
    if not form.is_bound or not form.is_valid():
        raise ErrorFirma('Revise el formulario y autorice la firma con su OTP vigente.')
    if form.obtener_pdf() != documento.contenido:
        raise ErrorFirma('El formulario no corresponde al documento autorizado.')
    operacion = validar_operacion_documento(form.cleaned_data['operacion'], usuario, documento)
    titular = titular_usuario(usuario)
    carpeta = firmar_y_guardar(
        documento.contenido, usuario.pk, operacion, titular, form.cleaned_data['otp'],
        apariencia=form.apariencia(), referencia=documento.referencia,
    )
    return FirmaGuardada(operacion, carpeta, documento.referencia)
