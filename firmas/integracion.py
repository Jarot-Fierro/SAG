"""Vista extensible para firmar documentos de otras apps sin copiar el flujo HTTP."""

from io import BytesIO

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.views import View
from django.views.decorators.cache import never_cache

from .forms import AparienciaFirmaForm, FirmaDocumentoForm
from .servicios import (
    DocumentoParaFirmar, ErrorFirma, ErrorGuardadoFirma, OperacionRepetida,
    crear_operacion_documento, firmar_documento_formulario, geometria_pdf,
    imagen_firma, titular_usuario, validar_configuracion,
)
from .servicios.apis_firmagob import CERTIFICACION


@method_decorator(never_cache, name='dispatch')
class FirmaDocumentoView(LoginRequiredMixin, UserPassesTestMixin, View):
    """Cada app debe autorizar el objeto y obtener sus bytes actuales en el servidor.

    Sobrescribir test_func(), obtener_documento() y, para asociar el resultado,
    firma_realizada(). No se registra automáticamente en firmas.urls.
    """

    template_name = 'firmas/documento.html'
    form_class = FirmaDocumentoForm
    titulo_pagina = 'Firmar documento'
    volver_url = None
    http_method_names = ['get', 'post', 'head', 'options']

    def test_func(self):
        # Ninguna app obtiene permiso implícito por heredar esta vista.
        return False

    def obtener_documento(self):
        raise NotImplementedError('La app debe devolver un DocumentoParaFirmar autorizado.')

    @cached_property
    def documento(self):
        documento = self.obtener_documento()
        if not isinstance(documento, DocumentoParaFirmar):
            raise TypeError('obtener_documento() debe devolver DocumentoParaFirmar.')
        return documento

    def _url(self, accion):
        return f'{self.request.path}?accion={accion}'

    def _contexto(self, *, vinculado=False):
        datos = None
        error = ''
        try:
            validar_configuracion()
            datos = titular_usuario(self.request.user).datos
        except ErrorFirma as exc:
            error = str(exc)
        form = self.form_class(
            self.request.POST if vinculado else None, pdf=self.documento.contenido, funcionario=datos,
            initial={'operacion': crear_operacion_documento(self.request.user, self.documento)},
        )
        return {
            'form': form, 'funcionario_firma': datos, 'error_funcionario': error,
            'certificacion': settings.FIRMAGOB_URL == CERTIFICACION,
            'documento_nombre': self.documento.nombre, 'titulo_pagina': self.titulo_pagina,
            'documento_url': self._url('pdf'), 'etiqueta_url': self._url('etiqueta'),
            'geometria_url': self._url('geometria'), 'form_action': self.request.path,
            'nuevo_documento_url': self.request.path, 'volver_url': self.volver_url,
        }

    def get(self, request, *args, **kwargs):
        accion = request.GET.get('accion', '')
        if accion == 'pdf':
            return FileResponse(BytesIO(self.documento.contenido), as_attachment=False,
                                filename=self.documento.nombre, content_type='application/pdf')
        if accion:
            raise Http404
        return render(request, self.template_name, self._contexto())

    def post(self, request, *args, **kwargs):
        accion = request.GET.get('accion', '')
        if accion == 'etiqueta':
            try:
                # Comprobar también acceso al documento en cada operación del visor.
                self.documento
                datos = titular_usuario(request.user).datos
                form = AparienciaFirmaForm(request.POST, funcionario=datos)
                if not form.is_valid():
                    return JsonResponse({'errors': form.errors.get_json_data()}, status=400)
                return HttpResponse(imagen_firma(form.apariencia()), content_type='image/png')
            except ErrorFirma as exc:
                return JsonResponse({'error': str(exc)}, status=400)
        if accion == 'geometria':
            try:
                return JsonResponse({'paginas': geometria_pdf(self.documento.contenido)})
            except ErrorFirma as exc:
                return JsonResponse({'error': str(exc)}, status=400)
        if accion:
            raise Http404
        contexto = self._contexto(vinculado=True)
        form = contexto['form']
        valido = form.is_valid()
        if contexto['error_funcionario']:
            form.add_error(None, contexto['error_funcionario'])
        if not valido or contexto['error_funcionario']:
            return render(request, self.template_name, contexto, status=400)
        try:
            resultado = firmar_documento_formulario(form, request.user, self.documento)
        except ErrorGuardadoFirma as exc:
            return FileResponse(BytesIO(exc.contenido), as_attachment=True,
                                filename='firmado-recuperar.pdf', content_type='application/pdf')
        except ErrorFirma as exc:
            form.add_error(None, str(exc))
            estado = 409 if isinstance(exc, OperacionRepetida) else 502
            return render(request, self.template_name, contexto, status=estado)
        return self.firma_realizada(resultado)

    def firma_realizada(self, resultado):
        """El módulo puede guardar su relación y redirigir a su propia pantalla de éxito."""
        return FileResponse(resultado.firmado.open('rb'), as_attachment=True,
                            filename='firmado.pdf', content_type='application/pdf')
