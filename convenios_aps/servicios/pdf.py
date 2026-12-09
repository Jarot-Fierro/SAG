"""Exportación del contenido guardado, sin modificar el convenio ni su historial."""
from django.template.loader import render_to_string
from django.core.exceptions import ValidationError
from io import BytesIO
from html.parser import HTMLParser
import math
from weasyprint import HTML
from weasyprint.urls import URLFetchingError

from edicion_documental.servicios import sanear_html
from edicion_documental.servicios.imagenes import leer_imagen_embebida


class PaginasWord(HTMLParser):
    """CSS generado solo a partir de números acotados, nunca CSS del usuario."""
    def __init__(self):
        super().__init__()
        self.reglas = []

    def handle_starttag(self, tag, attrs):
        if tag != 'div':
            return
        datos = dict(attrs)
        try:
            indice = int(datos['data-word-section'])
            ancho = float(datos['data-word-page-width'])
            alto = float(datos['data-word-page-height'])
            margenes = [float(datos['data-word-margin-' + lado]) for lado in ['top', 'right', 'bottom', 'left']]
        except (KeyError, ValueError):
            return
        if not (0 < indice < 1000 and 200 <= ancho <= 2000 and 200 <= alto <= 2000 and all(math.isfinite(n) and 0 <= n <= 200 for n in margenes)):
            return
        if margenes[1] + margenes[3] >= ancho - 50 or margenes[0] + margenes[2] >= alto - 50:
            return
        margen = ' '.join(f'{n:g}pt' for n in margenes)
        self.reglas.append(f'@page word{indice} {{ size:{ancho:g}pt {alto:g}pt; margin:{margen}; }} div[data-word-section="{indice}"] {{ page:word{indice}; }}')


def bloquear_recurso(url, *args, **kwargs):
    try:
        tipo, datos = leer_imagen_embebida(url)
    except ValidationError as exc:
        raise URLFetchingError('No se permiten recursos externos en el PDF del convenio.') from exc
    return {'file_obj': BytesIO(datos), 'mime_type': tipo}


def generar_pdf_convenio(convenio):
    return generar_pdf_contenido(convenio.documento_principal, numero=convenio.pk)


def generar_pdf_contenido(contenido, *, numero=None):
    """Misma composición para vista previa sin guardar y descarga persistida."""
    contenido = sanear_html(contenido)
    paginas = PaginasWord()
    paginas.feed(contenido)
    html = render_to_string('convenios_aps/pdf_documento.html', {
        'contenido': contenido, 'convenio': {'pk': numero or 'Vista previa'}, 'estilos_paginas': '\n'.join(paginas.reglas),
    })
    return HTML(string=html, url_fetcher=bloquear_recurso).write_pdf()
