from ..models import CrearConvenioAPS
from ..forms import FormCrearConvenioAPS
from .base import ResourceListView, ResourceCreateView, ResourceUpdateView, ResourceDeactivateView
from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.urls import reverse
from edicion_documental.vistas_word import configurar_editor, puede_editar
from .word import words_del_convenio
from django.core.exceptions import PermissionDenied, ValidationError
from ..servicios.documentos import comprobar_revision, preparar_documento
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
        word_id = self.object.word_id if self.object else self.request.POST.get('word')
        context['usar_word'] = not self.object or bool(word_id)
        context['puede_editar_word'] = puede_editar(self.request.user)
        if context['usar_word'] and context['puede_editar_word']:
            context['word_api'] = settings.ONLYOFFICE_URL + '/web-apps/apps/api/documents/api.js'
            if word_id and str(word_id).isascii() and str(word_id).isdigit() and len(str(word_id)) <= 18:
                word = words_del_convenio(self.request.user).defer('original', 'editado').filter(pk=word_id).first()
                if word:
                    context['word_inicial'] = {
                        'id': word.pk, 'config': configurar_editor(self.request.user, word),
                        'estado': reverse('convenios_aps:word_estado', args=[word.pk]),
                        'guardado': word.guardado.isoformat() if word.guardado else None,
                    }
        return context

    def form_valid(self, form):
        formset = self.get_anexos_formset()
        if not formset.is_valid():
            return self.form_invalid(form)
        with transaction.atomic():
            if self.object and self.object.pk:
                actual = self.get_queryset().select_for_update().get(pk=self.object.pk)
                try:
                    comprobar_revision(actual, form.cleaned_data.get('revision'))
                except ValidationError as exc:
                    form.add_error(None, exc)
                    return self.form_invalid(form)
            if not self.object and self.request.POST.get('word'):
                if not puede_editar(self.request.user):
                    raise PermissionDenied
                word_id = self.request.POST['word']
                if not word_id.isascii() or not word_id.isdigit() or len(word_id) > 18:
                    raise Http404
                word = words_del_convenio(self.request.user).filter(
                    convenio_aps__isnull=True, creado_por=self.request.user, pk=word_id,
                ).select_for_update().defer('original', 'editado').first()
                if word is None:
                    form.add_error(None, 'El Word ya no está disponible para este convenio.')
                    return self.form_invalid(form)
                form.instance.word = word
            if form.instance.word_id:
                form.instance.documento_principal = ''
            preparar_documento(form.instance, self.request.user)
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
    columns = ('tipo_convenio__nombre', 'tipo_establecimiento__nombre', 'nombre_contacto', 'correo_electronico', 'numero_telefono')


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


