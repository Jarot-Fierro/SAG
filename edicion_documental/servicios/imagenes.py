"""Imágenes raster autocontenidas: viajan con el HTML y sus revisiones."""
import base64
import binascii
from io import BytesIO
import re

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_IMAGEN_BYTES = 6 * 1024 * 1024
MAX_PIXELES = 20_000_000
PATRON = re.compile(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)\Z')


def resumir_imagenes(contenido):
    """Solo para vistas de código: omite base64 sin modificar las revisiones."""
    return re.sub(r'data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=]+', '[imagen embebida]', contenido)


def comprobar_imagen(datos):
    if len(datos) > MAX_IMAGEN_BYTES:
        raise ValidationError('Una imagen del documento supera el máximo de 6 MB.')
    try:
        with Image.open(BytesIO(datos)) as imagen:
            if imagen.width * imagen.height > MAX_PIXELES:
                raise ValidationError('Una imagen del documento supera los 20 millones de píxeles.')
            formato, tamano = imagen.format, imagen.size
            imagen.verify()
        return formato, tamano
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError('El documento contiene una imagen dañada o no compatible.') from exc


def imagen_a_uri(datos):
    formato, _ = comprobar_imagen(datos)
    if formato not in {'PNG', 'JPEG'}:
        with Image.open(BytesIO(datos)) as imagen:
            salida = BytesIO()
            imagen.convert('RGBA').save(salida, format='PNG')
            datos = salida.getvalue()
        comprobar_imagen(datos)
        formato = 'PNG'
    tipo = 'image/png' if formato == 'PNG' else 'image/jpeg'
    return f'data:{tipo};base64,' + base64.b64encode(datos).decode('ascii')


def leer_imagen_embebida(uri):
    """Aceptar exclusivamente PNG/JPEG reales; nunca URLs de red, archivos o SVG."""
    if len(uri) > MAX_IMAGEN_BYTES * 4 // 3 + 100:
        raise ValidationError('La imagen embebida es demasiado grande.')
    coincidencia = PATRON.fullmatch(uri)
    if not coincidencia:
        raise ValidationError('Solo se admiten imágenes PNG o JPEG embebidas.')
    try:
        datos = base64.b64decode(coincidencia[2], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError('La imagen embebida no es válida.') from exc
    formato, _ = comprobar_imagen(datos)
    if formato != {'png': 'PNG', 'jpeg': 'JPEG'}[coincidencia[1]]:
        raise ValidationError('El formato de la imagen no coincide con su contenido.')
    return 'image/' + coincidencia[1], datos
