from uuid import UUID, uuid4

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms_prueba import AparienciaFirmaForm, PruebaFirmaForm
from .servicios.apis_firmagob_prueba import MAX_PDF, geometria_pdf
from .servicios.apis_firmagob_prueba import (
    ErrorFirma, OperacionRepetida, carpeta_operacion, datos_funcionario_usuario,
    firmar_y_guardar_sandbox, imagen_firma,
)

SALT = 'firmas.sandbox.desatendida'


def _autorizar(request):
    if not request.user.is_superuser:
        raise PermissionDenied


@login_required
@never_cache
@require_POST
def vista_etiqueta(request):
    _autorizar(request)
    try:
        funcionario = datos_funcionario_usuario(request.user)
    except ErrorFirma as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    form = AparienciaFirmaForm(request.POST, funcionario=funcionario)
    if not form.is_valid():
        return JsonResponse({'errors': form.errors.get_json_data()}, status=400)
    try:
        imagen = imagen_firma(form.apariencia())
    except ErrorFirma as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return HttpResponse(imagen, content_type='image/png')


@login_required
@never_cache
@require_POST
def vista_geometria(request):
    _autorizar(request)
    documento = request.FILES.get('documento')
    if documento is None or documento.size > MAX_PDF:
        return JsonResponse({'error': 'Seleccione un PDF de hasta 3,7 MB.'}, status=400)
    try:
        paginas = geometria_pdf(documento.read())
    except ErrorFirma as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'paginas': paginas})


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def prueba(request):
    _autorizar(request)
    funcionario = None
    error_funcionario = ''
    try:
        funcionario = datos_funcionario_usuario(request.user)
    except ErrorFirma as exc:
        error_funcionario = str(exc)
    token = signing.dumps({'usuario': request.user.pk, 'id': str(uuid4())}, salt=SALT)
    form = PruebaFirmaForm(request.POST if request.method == 'POST' else None,
                          request.FILES if request.method == 'POST' else None,
                          initial={'operacion': token}, funcionario=funcionario)
    estado = 200
    if request.method == 'POST':
        estado = 400
        valido = form.is_valid()
        if error_funcionario:
            form.add_error(None, error_funcionario)
        if valido and not error_funcionario:
            try:
                datos = signing.loads(form.cleaned_data['operacion'], salt=SALT, max_age=1800)
                if datos['usuario'] != request.user.pk:
                    raise ValueError
                operacion = UUID(datos['id'])
            except (signing.BadSignature, ValueError, KeyError, TypeError):
                form.add_error(None, 'La solicitud venció o no es válida. Abra una nueva prueba.')
            else:
                try:
                    firmar_y_guardar_sandbox(form.cleaned_data['documento'].read(), request.user.pk, operacion,
                                            apariencia=form.apariencia())
                except OperacionRepetida as exc:
                    form.add_error(None, str(exc))
                    estado = 409
                except ErrorFirma as exc:
                    form.add_error(None, str(exc))
                    estado = 502
                else:
                    return redirect('firmas:resultado', operacion=operacion)
    return render(request, 'firmas/prueba/sandbox.html', {
        'form': form, 'funcionario_firma': funcionario, 'error_funcionario': error_funcionario,
    }, status=estado)


@login_required
@never_cache
@require_GET
def resultado(request, operacion):
    _autorizar(request)
    carpeta = carpeta_operacion(request.user.pk, operacion)
    if not (carpeta / 'original.pdf').is_file() or not (carpeta / 'firmado.pdf').is_file():
        raise Http404
    return render(request, 'firmas/prueba/resultado_sandbox.html', {'operacion': operacion})


@login_required
@never_cache
@require_GET
def descargar(request, operacion, tipo):
    _autorizar(request)
    if tipo not in ('original', 'firmado'):
        raise Http404
    archivo = carpeta_operacion(request.user.pk, operacion) / f'{tipo}.pdf'
    try:
        contenido = archivo.open('rb')
    except FileNotFoundError:
        raise Http404 from None
    return FileResponse(contenido, as_attachment=True, filename=f'{tipo}-{operacion}.pdf',
                        content_type='application/pdf')
