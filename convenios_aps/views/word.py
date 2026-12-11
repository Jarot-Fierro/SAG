from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from edicion_documental.formulario_word import SubirWordForm
from edicion_documental.models import WordPiloto
from edicion_documental.vistas_word import configurar_editor, entregar_word, requiere_editor

from .base import scoped
from ..models import CrearConvenioAPS


def words_del_convenio(usuario):
    convenios = scoped(CrearConvenioAPS.objects.filter(is_active=True), usuario)
    return WordPiloto.objects.filter(es_convenio_aps=True).filter(
        Q(convenio_aps__in=convenios) |
        Q(convenio_aps__isnull=True, creado_por=usuario)
    )


@requiere_editor
@never_cache
@require_POST
def subir(request):
    if not request.user.is_superuser and not request.user.establecimiento_id:
        raise PermissionDenied
    form = SubirWordForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({'error': ' '.join(form.errors['archivo'])}, status=400)
    if not settings.ONLYOFFICE_BROWSER_SECRET or not settings.ONLYOFFICE_OUTBOX_SECRET:
        return JsonResponse({'error': 'Falta configurar ONLYOFFICE Docs.'}, status=503)
    archivo = form.cleaned_data['archivo']
    word = WordPiloto.objects.create(
        nombre=archivo.name, original=archivo.read(), creado_por=request.user, es_convenio_aps=True,
    )
    return JsonResponse({'id': word.pk, 'config': configurar_editor(request.user, word),
                         'estado': reverse('convenios_aps:word_estado', args=[word.pk])})


@requiere_editor
@never_cache
@require_GET
def estado(request, pk):
    word = get_object_or_404(words_del_convenio(request.user).only('guardado'), pk=pk)
    return JsonResponse({'guardado': word.guardado.isoformat() if word.guardado else None})


@requiere_editor
@never_cache
@require_GET
def descargar(request, pk):
    return entregar_word(get_object_or_404(words_del_convenio(request.user), pk=pk))
