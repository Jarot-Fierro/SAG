from ..models import CrearConvenioAPS
from ..forms import FormCrearConvenioAPS
from .base import ResourceListView, ResourceCreateView, ResourceUpdateView, ResourceDeactivateView
from django.db import transaction
from ..forms.convenios import AnexosConvenioFormSet


class AnexosConvenioMixin:
    def get_anexos_formset(self):
        if not hasattr(self, 'anexos_formset'):
            kwargs = {'prefix': 'anexos'}
            if self.request.method == 'POST':
                kwargs.update(data=self.request.POST, files=self.request.FILES)
            self.anexos_formset = AnexosConvenioFormSet(**kwargs)
        return self.anexos_formset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['anexos_formset'] = self.get_anexos_formset()
        return context

    def form_valid(self, form):
        formset = self.get_anexos_formset()
        if not formset.is_valid():
            return self.form_invalid(form)
        with transaction.atomic():
            response = super().form_valid(form)
            for anexo_form in formset:
                if not anexo_form.cleaned_data or anexo_form.cleaned_data.get('DELETE'):
                    continue
                archivo = anexo_form.save(commit=False)
                archivo.establecimiento = self.object.establecimiento
                archivo.created_by = self.request.user
                archivo.updated_by = self.request.user
                archivo.save()
                self.object.archivos.add(archivo)
        return response


class CrearConvenioAPSListView(ResourceListView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    template_name = 'convenios_aps/convenio_list.html'
    columns = ('tipo_convenio__nombre', 'tipo_establecimiento__nombre', 'unidad_operativa__nombre', 'nombre_contacto', 'correo_electronico', 'numero_telefono')


class CrearConvenioAPSCreateView(AnexosConvenioMixin, ResourceCreateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    form_class = FormCrearConvenioAPS
    template_name = 'convenios_aps/convenio_form.html'


class CrearConvenioAPSUpdateView(AnexosConvenioMixin, ResourceUpdateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'
    form_class = FormCrearConvenioAPS
    template_name = 'convenios_aps/convenio_form.html'


class CrearConvenioAPSDeactivateView(ResourceDeactivateView):
    model = CrearConvenioAPS
    resource = 'convenio'
    title = 'Convenios APS'


