"""Comportamiento común de los listados y formularios de convenios APS."""
import json
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import JsonResponse
from django.urls import reverse
from django.views.generic import TemplateView, View
from core.standard.views import StandardCreateView, StandardUpdateView


def scoped(queryset, user):
    if user.is_superuser:
        return queryset
    establecimiento_id = getattr(user, 'establecimiento_id', None)
    return queryset.filter(establecimiento_id=establecimiento_id) if establecimiento_id else queryset.none()


def as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class ResourceMixin:
    resource = ''
    model = None

    def get_queryset(self):
        return scoped(self.model.objects.filter(is_active=True), self.request.user)

    def resource_url(self, action, **kwargs):
        return reverse(f'convenios_aps:{self.resource}_{action}', kwargs=kwargs or None)

    def get_list_url(self):
        return self.resource_url('list')

    def get_success_url(self):
        return self.get_list_url()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(title=self.title, list_url=self.get_list_url(),
                       create_url=self.resource_url('create'))
        return context


class ResourceListView(ResourceMixin, LoginRequiredMixin, TemplateView):
    columns = ('nombre',)

    def serialize(self, obj):
        row = {'id': obj.pk}
        for column in self.columns:
            value = obj
            for attr in column.split('__'):
                value = getattr(value, attr, None)
                if value is None:
                    break
            row[column] = str(value) if value is not None else ''
        if self.resource == 'archivo':
            row['download_url'] = reverse('convenios_aps:archivo_download', args=[obj.pk])
        return row

    def post(self, request, *args, **kwargs):
        if request.POST.get('action') != 'search':
            return JsonResponse({'error': 'Acción no válida'}, status=400)
        queryset = self.get_queryset()
        relations = [field.split('__')[0] for field in self.columns if '__' in field]
        if relations:
            queryset = queryset.select_related(*relations)
        total = queryset.count()
        search = request.POST.get('search[value]', '').strip()
        if search:
            filters = Q()
            for field in self.columns:
                filters |= Q(**{f'{field}__icontains': search})
            queryset = queryset.filter(filters)
        filtered = queryset.count()
        index = as_int(request.POST.get('order[0][column]'))
        field = self.columns[index] if 0 <= index < len(self.columns) else self.columns[0]
        if request.POST.get('order[0][dir]') == 'desc':
            field = '-' + field
        queryset = queryset.order_by(field, 'pk')
        start = max(0, as_int(request.POST.get('start')))
        length = as_int(request.POST.get('length'), 10)
        if length != -1:
            length = min(100, max(1, length))
            queryset = queryset[start:start + length]
        return JsonResponse({'draw': max(0, as_int(request.POST.get('draw'), 1)),
                             'recordsTotal': total, 'recordsFiltered': filtered,
                             'data': [self.serialize(obj) for obj in queryset]})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(edit_url_template=self.resource_url('update', pk=0),
                       delete_url_template=self.resource_url('deactivate', pk=0))
        return context


class ResourceFormMixin(ResourceMixin):
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Restringir las opciones al establecimiento, sin filtrar por el select padre.
        for field in form.fields.values():
            if hasattr(field, 'queryset'):
                field.queryset = scoped(field.queryset.filter(is_active=True), self.request.user)
        if 'unidad_operativa' in form.fields:
            unidades = form.fields['unidad_operativa'].queryset
            form.fields['tipo_establecimiento'].widget.attrs['data-unidades-operativas'] = json.dumps(
                list(unidades.values('id', 'nombre', 'tipo_establecimiento_id')))
        return form

    def form_valid(self, form):
        form.instance.updated_by = self.request.user
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['submit_label'] = 'Actualizar' if getattr(self, 'object', None) else 'Guardar'
        if getattr(self, 'object', None) and hasattr(self.object, 'archivos'):
            context['adjuntos_existentes'] = scoped(
                self.object.archivos.filter(is_active=True), self.request.user)
        return context


class ResourceCreateView(ResourceFormMixin, StandardCreateView):
    pass


class ResourceUpdateView(ResourceFormMixin, StandardUpdateView):
    pass


class ResourceDeactivateView(ResourceMixin, LoginRequiredMixin, View):
    http_method_names = ['post', 'options']

    def post(self, request, pk):
        from django.shortcuts import get_object_or_404
        obj = get_object_or_404(self.get_queryset(), pk=pk)
        obj.is_active = False
        obj.updated_by = request.user
        obj.save()
        return JsonResponse({'success': True, 'status': 'success',
                             'message': 'Registro desactivado correctamente.'})
