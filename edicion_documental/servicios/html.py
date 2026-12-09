"""Política HTML común para importaciones y guardados."""
import nh3
import re
from django.core.exceptions import ValidationError
from .imagenes import leer_imagen_embebida

MAX_HTML_BYTES = 8 * 1024 * 1024
TAGS = {'p', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'b', 'em', 'i',
        'u', 's', 'sub', 'sup', 'ul', 'ol', 'li', 'blockquote', 'pre', 'code',
        'a', 'table', 'colgroup', 'col', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'hr', 'span', 'div', 'img'}


def filtrar_atributo(etiqueta, atributo, valor):
    if atributo == 'src':
        try:
            leer_imagen_embebida(valor)
        except ValidationError:
            return None
    if atributo == 'href' and re.sub(r'[\x00-\x20\x7f]', '', valor).lower().startswith('data:'):
        return None
    return valor


def sanear_html(contenido):
    """Devuelve HTML permitido; rechaza contenido excesivo antes de procesarlo."""
    if len(contenido.encode('utf-8')) > MAX_HTML_BYTES:
        raise ValidationError('El contenido supera el máximo de 8 MB.')
    return nh3.clean(
        contenido, tags=TAGS,
        attributes={'a': {'href', 'title', 'id'}, 'td': {'colspan', 'rowspan'},
                    'th': {'colspan', 'rowspan'}, 'img': {'src', 'alt', 'width', 'height', 'title'},
                    'span': {'data-word-tab'},
                    'div': {'data-word-section', 'data-word-page-width', 'data-word-page-height',
                            'data-word-margin-top', 'data-word-margin-right', 'data-word-margin-bottom', 'data-word-margin-left'},
                    '*': {'style'}},
        attribute_filter=filtrar_atributo,
        filter_style_properties={'text-align', 'font-family', 'font-size', 'color',
                                 'background-color', 'text-decoration', 'padding-left',
                                 'font-weight', 'font-style', 'font-variant', 'text-transform',
                                 'line-height', 'text-indent', 'margin-top', 'margin-bottom',
                                 'margin-left', 'margin-right', 'padding-top', 'padding-bottom',
                                 'padding-right', 'border', 'border-top', 'border-bottom',
                                 'border-left', 'border-right', 'border-collapse', 'border-spacing',
                                 'width', 'max-width', 'height', 'vertical-align', 'break-before',
                                 'table-layout', 'white-space', 'tab-size', 'display',
                                 'overflow', 'object-fit', 'flex-grow', 'flex-shrink',
                                 'flex-basis', 'min-width', 'align-items'},
        url_schemes={'http', 'https', 'mailto', 'data'},
        link_rel='noopener noreferrer',
    )
