"""Conversión temporal: no escribe modelos ni conserva el Word."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import mammoth
from django.core.exceptions import ValidationError

from .html import sanear_html
from .formato_docx import FormatoDocx
from .imagenes import imagen_a_uri, MAX_IMAGEN_BYTES

MAX_DOCX_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024


class ErrorImportacion(ValidationError):
    pass


@dataclass(frozen=True)
class ResultadoImportacion:
    html: str
    advertencias: list[str]


def importar_docx(archivo):
    """Valida un archivo binario DOCX y devuelve HTML saneado y advertencias."""
    if Path(archivo.name).suffix.lower() != '.docx':
        raise ErrorImportacion('Seleccione un archivo .docx.')
    archivo.seek(0)
    datos = archivo.read(MAX_DOCX_BYTES + 1)
    if len(datos) > MAX_DOCX_BYTES:
        raise ErrorImportacion('El Word supera el máximo de 10 MB.')
    try:
        with ZipFile(BytesIO(datos)) as paquete:
            if not {'[Content_Types].xml', 'word/document.xml'}.issubset(paquete.namelist()):
                raise ErrorImportacion('El archivo no es un documento DOCX válido.')
            if (len(paquete.infolist()) > 2000 or
                    sum(item.file_size for item in paquete.infolist()) > MAX_UNCOMPRESSED_BYTES):
                raise ErrorImportacion('El contenido descomprimido del Word es demasiado grande.')
            if any(item.flag_bits & 1 for item in paquete.infolist()):
                raise ErrorImportacion('No se admiten documentos cifrados.')
    except (BadZipFile, OSError) as exc:
        raise ErrorImportacion('No se pudo leer el archivo DOCX.') from exc

    advertencias = []
    imagenes = {}
    prefijo_imagen = 'sag-image-' + uuid4().hex

    @mammoth.images.img_element
    def conservar_imagen(imagen):
        with imagen.open() as stream:
            identificador = f'{prefijo_imagen}-{len(imagenes)}'
            imagenes[identificador] = imagen_a_uri(stream.read(MAX_IMAGEN_BYTES + 1))
            return {'src': identificador}

    try:
        formato = FormatoDocx(datos)
        temporal, mapa = formato.preparar()
        advertencias.extend(formato.advertencias)
        resultado = mammoth.convert_to_html(temporal, convert_image=conservar_imagen, style_map=mapa,
                                           ignore_empty_paragraphs=False,
                                           external_file_access=False)
        html = formato.aplicar(resultado.value)
        # No pasar megabytes de base64 por el tokenizador Python de tinyhtml5.
        for identificador, uri in imagenes.items():
            html = html.replace(f'src="{identificador}"', f'src="{uri}"')
        html = sanear_html(html)
    except ValidationError:
        raise
    except Exception as exc:
        raise ErrorImportacion('No se pudo convertir el Word. Compruebe que no esté dañado.') from exc
    advertencias.extend(m.message for m in resultado.messages)
    return ResultadoImportacion(html, list(dict.fromkeys(advertencias)))
