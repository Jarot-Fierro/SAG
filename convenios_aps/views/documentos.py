from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.cache import never_cache
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.utils.http import content_disposition_header
from django.utils.text import get_valid_filename
from pathlib import Path

from edicion_documental.forms import ImportarDocumentoForm, PrevisualizarDocumentoForm
from edicion_documental.servicios.imagenes import resumir_imagenes
from ..models import CrearConvenioAPS
from ..servicios.documentos import comprobar_revision, restaurar_documento
from ..servicios.pdf import generar_pdf_convenio, generar_pdf_contenido
from .base import scoped


def documentos_usuario(user):
    return scoped(CrearConvenioAPS.objects.filter(is_active=True), user)


@login_required
@never_cache
@require_POST
def previsualizar_pdf(request):
    if not request.user.is_superuser and not request.user.establecimiento_id:
        raise PermissionDenied
    form = PrevisualizarDocumentoForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': ' '.join(str(e) for errores in form.errors.values() for e in errores)}, status=400)
    numero = form.cleaned_data.get('registro_id')
    if numero:
        get_object_or_404(documentos_usuario(request.user), pk=numero, word__isnull=True)
    response = HttpResponse(generar_pdf_contenido(form.cleaned_data['contenido'], numero=numero), content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="vista_previa_convenio.pdf"'
    return response


@login_required
@never_cache
@require_GET
def descargar_pdf(request, pk):
    convenio = get_object_or_404(documentos_usuario(request.user), pk=pk, word__isnull=True)
    response = HttpResponse(generar_pdf_convenio(convenio), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="convenio_{convenio.pk}.pdf"'
    return response


@login_required
@never_cache
@require_POST
def importar_documento(request, descargar_html=False):
    if not request.user.is_superuser and not request.user.establecimiento_id:
        raise PermissionDenied
    form = ImportarDocumentoForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({'error': ' '.join(str(error) for errors in form.errors.values() for error in errors)}, status=400)
    if descargar_html:
        documento = '<!doctype html>\n<html lang="es">\n<head>\n<meta charset="utf-8">\n<title>Conversión Word a HTML</title>\n</head>\n<body>\n' + form.resultado.html + '\n</body>\n</html>\n'
        response = HttpResponse(documento, content_type='text/html; charset=utf-8')
        nombre = get_valid_filename(Path(form.cleaned_data['archivo'].name).stem + '_conversion.html')
        response['Content-Disposition'] = content_disposition_header(True, nombre)
        return response
    return JsonResponse({'html': form.resultado.html, 'advertencias': form.resultado.advertencias})


@login_required
@require_GET
def historial_documento(request, pk):
    convenio = get_object_or_404(documentos_usuario(request.user), pk=pk, word__isnull=True)
    pagina = Paginator(convenio.history.select_related('history_user').order_by('-history_date', '-history_id'), 10).get_page(request.GET.get('page'))
    revisiones = [{
        'id': r.history_id, 'fecha': r.history_date, 'usuario': r.history_user,
        'motivo': r.history_change_reason, 'html': resumir_imagenes(r.documento_principal),
        'restaurar_url': reverse('convenios_aps:documento_restaurar', args=[pk, r.history_id]),
    } for r in pagina]
    return render(request, 'convenios_aps/convenio_historial.html', {
        'convenio': convenio, 'revisiones': revisiones, 'pagina': pagina,
        'revision_actual': str(convenio.history.latest().history_id),
        'editar_url': reverse('convenios_aps:convenio_update', args=[pk]),
    })


@login_required
@require_POST
def restaurar_revision(request, pk, revision):
    with transaction.atomic():
        convenio = get_object_or_404(documentos_usuario(request.user).select_for_update(), pk=pk, word__isnull=True)
        historica = get_object_or_404(convenio.history.all(), history_id=revision)
        try:
            comprobar_revision(convenio, request.POST.get('revision'))
            restaurar_documento(convenio, historica, request.user)
        except ValidationError as exc:
            return render(request, 'convenios_aps/conflicto_documental.html',
                          {'error': ' '.join(exc.messages), 'pk': pk}, status=409)
    messages.success(request, 'Contenido restaurado como una nueva revisión del borrador.')
    return redirect('convenios_aps:convenio_update', pk=pk)
