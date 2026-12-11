import logging
from io import BytesIO
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from uuid import uuid4

import jwt
from django.conf import settings
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .formulario_word import SubirWordForm, validar_word
from .models import WordPiloto
from .servicios.importacion import MAX_DOCX_BYTES

logger = logging.getLogger(__name__)
GRUPO_EDITORES = 'Editores documentales'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
METADATOS = WordPiloto.objects.defer('original', 'editado')
PILOTO = METADATOS.filter(es_convenio_aps=False)


def puede_editar(usuario):
    return usuario.is_authenticated and usuario.is_active and usuario.groups.filter(name=GRUPO_EDITORES).exists()


def requiere_editor(vista):
    def comprobar(usuario):
        if not puede_editar(usuario):
            raise PermissionDenied
        return True

    return login_required(user_passes_test(comprobar)(vista))


def url_sag(nombre, **kwargs):
    return settings.ONLYOFFICE_SAG_URL + reverse(f'word_piloto:{nombre}', kwargs=kwargs)


def datos_firmados(request, operacion):
    esquema, _, token = request.headers.get(settings.ONLYOFFICE_OUTBOX_HEADER, '').partition(' ')
    if esquema != 'Bearer' or not settings.ONLYOFFICE_OUTBOX_SECRET:
        raise PermissionDenied
    try:
        datos = jwt.decode(token, settings.ONLYOFFICE_OUTBOX_SECRET, algorithms=['HS256'])
    except jwt.InvalidTokenError as exc:
        raise PermissionDenied from exc
    if datos.get('operation') != operacion or not isinstance(datos.get('payload'), dict):
        raise PermissionDenied
    return datos['payload']


def entregar_word(word):
    contenido = word.original if word.editado is None else word.editado
    return FileResponse(BytesIO(contenido), as_attachment=True, filename=word.nombre, content_type=DOCX)


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def recuperar_word(url):
    destino = urlsplit(url)
    servidor = urlsplit(settings.ONLYOFFICE_URL)
    if (destino.scheme, destino.netloc) != (servidor.scheme, servidor.netloc):
        raise ValueError('Origen del archivo editado inesperado.')
    if not destino.path.startswith(servidor.path.rstrip('/') + '/cache/files/'):
        raise ValueError('Ruta del archivo editado inesperada.')
    with build_opener(SinRedirecciones()).open(url, timeout=15) as respuesta:
        datos = respuesta.read(MAX_DOCX_BYTES + 1)
    validar_word(datos)
    return datos


@requiere_editor
@require_http_methods(['GET', 'POST'])
def lista(request):
    formulario = SubirWordForm(request.POST, request.FILES) if request.method == 'POST' else SubirWordForm()
    if request.method == 'POST' and formulario.is_valid():
        archivo = formulario.cleaned_data['archivo']
        word = WordPiloto.objects.create(nombre=archivo.name, original=archivo.read(), creado_por=request.user)
        return redirect('word_piloto:editor', pk=word.pk)
    return render(request, 'edicion_documental/word/lista.html', {
        'formulario': formulario,
        'documentos': PILOTO.order_by('-creado'),
    })


@requiere_editor
@never_cache
@require_GET
def editor(request, pk):
    word = get_object_or_404(PILOTO, pk=pk)
    config = configurar_editor(request.user, word)
    if config is None:
        return render(request, 'edicion_documental/word/editor.html', {'word': word}, status=503)
    return render(request, 'edicion_documental/word/editor.html', {
        'word': word,
        'config': config,
        'api_url': settings.ONLYOFFICE_URL + '/web-apps/apps/api/documents/api.js',
    })


def configurar_editor(usuario, word):
    if not settings.ONLYOFFICE_BROWSER_SECRET or not settings.ONLYOFFICE_OUTBOX_SECRET:
        return None
    config = {
        'documentType': 'word',
        'width': '100%',
        'height': '100%',
        'document': {
            'fileType': 'docx',
            'key': word.clave_editor.hex,
            'title': word.nombre,
            'url': url_sag('fuente', pk=word.pk, clave=word.clave_editor),
            'permissions': {'edit': True, 'download': True},
        },
        'editorConfig': {
            'mode': 'edit',
            'lang': 'es',
            'user': {'id': str(usuario.pk), 'name': usuario.get_full_name() or usuario.get_username()},
            'callbackUrl': url_sag('callback', pk=word.pk),
            'customization': {'forcesave': True},
        },
    }
    config['token'] = jwt.encode(config, settings.ONLYOFFICE_BROWSER_SECRET, algorithm='HS256')
    return config


@requiere_editor
@never_cache
@require_GET
def descargar(request, pk):
    return entregar_word(get_object_or_404(WordPiloto, pk=pk, es_convenio_aps=False))


@never_cache
@require_GET
def fuente(request, pk, clave):
    datos = datos_firmados(request, 'download')
    if datos.get('url') != url_sag('fuente', pk=pk, clave=clave):
        raise PermissionDenied
    return entregar_word(get_object_or_404(WordPiloto, pk=pk, clave_editor=clave))


@csrf_exempt
@require_POST
def callback(request, pk):
    datos = datos_firmados(request, 'callback')
    clave = datos.get('key')
    if not isinstance(clave, str) or len(clave) != 32:
        return JsonResponse({'error': 1}, status=400)
    try:
        documentos = WordPiloto.objects.filter(pk=pk, clave_editor=clave)
        estado = datos.get('status')
        if estado not in (2, 6) or not documentos.exists():
            return JsonResponse({'error': 0})
        recibido = timezone.now()
        cambios = {'editado': recuperar_word(datos['url']), 'guardado': recibido}
        if estado == 2:
            cambios['clave_editor'] = uuid4()
        else:
            documentos = documentos.filter(Q(guardado__isnull=True) | Q(guardado__lte=recibido))
        documentos.update(**cambios)
    except (KeyError, OSError, TypeError, ValueError, ValidationError):
        logger.warning('No se pudo guardar el Word del piloto (documento %s).', pk)
        return JsonResponse({'error': 1})
    return JsonResponse({'error': 0})
