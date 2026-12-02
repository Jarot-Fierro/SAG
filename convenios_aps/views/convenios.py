from ..models import CrearConvenioAPS
from ..forms import FormCrearConvenioAPS
from .base import ResourceListView, ResourceCreateView, ResourceUpdateView, ResourceDeactivateView


class CrearConvenioAPSListView(ResourceListView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    template_name = 'convenios_aps/convenio_list.html'
    columns = ('tipo_convenio__nombre', 'tipo_establecimiento__nombre', 'unidad_operativa__nombre', 'nombre_contacto', 'correo_electronico', 'numero_telefono')


class CrearConvenioAPSCreateView(ResourceCreateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    form_class = FormCrearConvenioAPS
    template_name = 'convenios_aps/convenio_form.html'


class CrearConvenioAPSUpdateView(ResourceUpdateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    form_class = FormCrearConvenioAPS
    template_name = 'convenios_aps/convenio_form.html'


class CrearConvenioAPSDeactivateView(ResourceDeactivateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'


