from ..models import TipoConvenioAPS
from ..models import TipoEstablecimiento
from ..models import UnidadOperativa
from ..models import ArchivoConvenioAPS
from ..forms import FormTipoConvenioAPS
from ..forms import FormTipoEstablecimiento
from ..forms import FormUnidadOperativa
from ..forms import FormArchivoConvenioAPS
from .base import ResourceListView, ResourceCreateView, ResourceUpdateView, ResourceDeactivateView
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from .base import scoped


class TipoConvenioAPSListView(ResourceListView):
    model = TipoConvenioAPS
    resource = 'tipo_convenio'
    title = 'Tipos de convenio APS'
    template_name = 'convenios_aps/tipo_convenio_list.html'
    columns = ('nombre',)


class TipoConvenioAPSCreateView(ResourceCreateView):
    model = TipoConvenioAPS
    resource = 'tipo_convenio'
    title = 'Tipos de convenio APS'
    form_class = FormTipoConvenioAPS
    template_name = 'convenios_aps/tipo_convenio_form.html'


class TipoConvenioAPSUpdateView(ResourceUpdateView):
    model = TipoConvenioAPS
    resource = 'tipo_convenio'
    title = 'Tipos de convenio APS'
    form_class = FormTipoConvenioAPS
    template_name = 'convenios_aps/tipo_convenio_form.html'


class TipoConvenioAPSDeactivateView(ResourceDeactivateView):
    model = TipoConvenioAPS
    resource = 'tipo_convenio'
    title = 'Tipos de convenio APS'




class TipoEstablecimientoListView(ResourceListView):
    model = TipoEstablecimiento
    resource = 'tipo_establecimiento'
    title = 'Tipos de establecimiento'
    template_name = 'convenios_aps/tipo_establecimiento_list.html'
    columns = ('nombre',)


class TipoEstablecimientoCreateView(ResourceCreateView):
    model = TipoEstablecimiento
    resource = 'tipo_establecimiento'
    title = 'Tipos de establecimiento'
    form_class = FormTipoEstablecimiento
    template_name = 'convenios_aps/tipo_establecimiento_form.html'


class TipoEstablecimientoUpdateView(ResourceUpdateView):
    model = TipoEstablecimiento
    resource = 'tipo_establecimiento'
    title = 'Tipos de establecimiento'
    form_class = FormTipoEstablecimiento
    template_name = 'convenios_aps/tipo_establecimiento_form.html'


class TipoEstablecimientoDeactivateView(ResourceDeactivateView):
    model = TipoEstablecimiento
    resource = 'tipo_establecimiento'
    title = 'Tipos de establecimiento'




class UnidadOperativaListView(ResourceListView):
    model = UnidadOperativa
    resource = 'unidad_operativa'
    title = 'Unidades operativas'
    template_name = 'convenios_aps/unidad_operativa_list.html'
    columns = ('nombre', 'tipo_establecimiento__nombre')


class UnidadOperativaCreateView(ResourceCreateView):
    model = UnidadOperativa
    resource = 'unidad_operativa'
    title = 'Unidades operativas'
    form_class = FormUnidadOperativa
    template_name = 'convenios_aps/unidad_operativa_form.html'


class UnidadOperativaUpdateView(ResourceUpdateView):
    model = UnidadOperativa
    resource = 'unidad_operativa'
    title = 'Unidades operativas'
    form_class = FormUnidadOperativa
    template_name = 'convenios_aps/unidad_operativa_form.html'


class UnidadOperativaDeactivateView(ResourceDeactivateView):
    model = UnidadOperativa
    resource = 'unidad_operativa'
    title = 'Unidades operativas'





@login_required
@require_GET
def archivo_descargar(request, pk):
    archivo = get_object_or_404(scoped(
        ArchivoConvenioAPS.objects.filter(is_active=True), request.user), pk=pk)
    try:
        contenido = archivo.archivo.open('rb')
    except (FileNotFoundError, OSError, ValueError):
        raise Http404('Archivo no disponible.')
    return FileResponse(contenido, as_attachment=True,
                        filename=archivo.archivo.name.rsplit('/', 1)[-1])

class ArchivoConvenioAPSListView(ResourceListView):
    model = ArchivoConvenioAPS
    resource = 'archivo'
    title = 'Archivos de convenios APS'
    template_name = 'convenios_aps/archivo_list.html'
    columns = ('archivo',)


class ArchivoConvenioAPSCreateView(ResourceCreateView):
    model = ArchivoConvenioAPS
    resource = 'archivo'
    title = 'Archivos de convenios APS'
    form_class = FormArchivoConvenioAPS
    template_name = 'convenios_aps/archivo_form.html'


class ArchivoConvenioAPSUpdateView(ResourceUpdateView):
    model = ArchivoConvenioAPS
    resource = 'archivo'
    title = 'Archivos de convenios APS'
    form_class = FormArchivoConvenioAPS
    template_name = 'convenios_aps/archivo_form.html'


class ArchivoConvenioAPSDeactivateView(ResourceDeactivateView):
    model = ArchivoConvenioAPS
    resource = 'archivo'
    title = 'Archivos de convenios APS'


