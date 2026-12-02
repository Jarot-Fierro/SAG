from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from ..forms.recepciones import FormRecepcionProducto, FormAjusteRecepcionProducto
from ..models import RecepcionProducto, AjusteRecepcionProducto
from .funcionarios import _numero


def visibles(user):
    qs = RecepcionProducto.objects.filter(is_active=True)
    if not user.is_superuser:
        qs = qs.filter(establecimiento_id=user.establecimiento_id) if user.establecimiento_id else qs.none()
    return qs


@login_required
@require_http_methods(['GET', 'POST'])
def listado(request):
    if request.method == 'GET':
        return render(request, 'inventario_tic/recepciones_list.html', {'title': 'Recepción de productos'})
    if request.POST.get('action') != 'search':
        return JsonResponse({'error': 'Acción no válida'}, status=400)
    qs = visibles(request.user).select_related('contrato', 'created_by')
    total = qs.count()
    search = request.POST.get('search[value]', '').strip()
    if search:
        qs = qs.filter(Q(producto__icontains=search) | Q(contrato__nombre__icontains=search))
    filtered = qs.count()
    columns = ['id', 'created_at', 'producto', 'contrato__nombre', 'cantidad_inicial', 'cantidad_registrada']
    index = _numero(request.POST.get('order[0][column]'), 1)
    order = columns[index] if 0 <= index < len(columns) else 'created_at'
    if request.POST.get('order[0][dir]', 'desc') == 'desc':
        order = '-' + order
    start = max(0, _numero(request.POST.get('start'), 0))
    length = max(1, min(100, _numero(request.POST.get('length'), 10)))
    rows = qs.order_by(order, '-pk')[start:start + length]
    return JsonResponse({
        'draw': max(0, _numero(request.POST.get('draw'), 1)), 'recordsTotal': total,
        'recordsFiltered': filtered, 'data': [{
            'id': obj.pk, 'fecha': (timezone.localtime(obj.created_at) if timezone.is_aware(obj.created_at)
                                  else obj.created_at).strftime('%d/%m/%Y %H:%M'),
            'producto': obj.producto, 'contrato': str(obj.contrato) if obj.contrato else 'Sin contrato',
            'cantidad_inicial': obj.cantidad_inicial, 'cantidad_registrada': obj.cantidad_registrada,
            'ajuste_url': reverse('inventario_tic:recepcion_producto_ajuste', args=[obj.pk]),
        } for obj in rows],
    })


@login_required
@require_http_methods(['GET', 'POST'])
def crear(request):
    form = FormRecepcionProducto(request.POST if request.method == 'POST' else None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        if not request.user.establecimiento_id:
            form.add_error(None, 'Debe tener un establecimiento asignado para registrar una llegada.')
        else:
            with transaction.atomic():
                obj = form.save(commit=False)
                obj.cantidad_inicial = obj.cantidad_registrada
                obj.establecimiento_id = request.user.establecimiento_id
                obj.created_by = obj.updated_by = request.user
                obj.save()
            messages.success(request, 'Llegada registrada correctamente.')
            return redirect('inventario_tic:recepcion_producto_list')
    return render(request, 'inventario_tic/recepciones_form.html', {
        'title': 'Registrar llegada de productos', 'form': form,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def reajustar(request, pk):
    obj = get_object_or_404(visibles(request.user).select_related('contrato'), pk=pk)
    form = FormAjusteRecepcionProducto(
        request.POST if request.method == 'POST' else None,
        initial={'cantidad_anterior': obj.cantidad_registrada, 'cantidad_nueva': obj.cantidad_registrada},
    )
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            obj = get_object_or_404(visibles(request.user).select_for_update(), pk=pk)
            if obj.cantidad_registrada != form.cleaned_data['cantidad_anterior']:
                form.add_error(None, 'La cantidad cambió mientras completaba el formulario. Recargue la página antes de reajustar.')
            else:
                AjusteRecepcionProducto.objects.create(
                    recepcion=obj, cantidad_anterior=obj.cantidad_registrada,
                    cantidad_nueva=form.cleaned_data['cantidad_nueva'],
                    motivo=form.cleaned_data['motivo'], created_by=request.user,
                )
                obj.cantidad_registrada = form.cleaned_data['cantidad_nueva']
                obj.updated_by = request.user
                obj.save(update_fields=['cantidad_registrada', 'updated_by', 'updated_at'])
                messages.success(request, 'Cantidad registrada reajustada correctamente.')
                return redirect('inventario_tic:recepcion_producto_ajuste', pk=pk)
    return render(request, 'inventario_tic/recepciones_form.html', {
        'title': 'Consultar y reajustar recepción', 'form': form, 'recepcion': obj,
        'ajustes': obj.ajustes.select_related('created_by'),
    })
