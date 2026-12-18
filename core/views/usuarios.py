import time

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme

from mfa.services.otp_service import obtener_politica
from mfa.views.verificacion import iniciar_verificacion

from core.filters.usuarios import FiltroUsuarios
from core.forms.usuarios import RegistroForm, UsuarioForm
from core.models import User
from core.models.establecimientos import Establecimiento
from core.standard.views import StandardCreateView, StandardUpdateView, StandardListView


def login_view(request):
    if request.user.is_authenticated:
        return redirect('intranet:index')

    request.session.pop('mfa_pendiente', None)
    next_url = request.GET.get('next') or request.POST.get('next')
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = reverse('intranet:index')
    tipo_acceso = request.POST.get('tipo_acceso', 'PERSONAL')

    if request.method == 'POST':
        # Preparar datos para AuthenticationForm según tipo_acceso
        post_data = request.POST.copy()
        if tipo_acceso == 'DEPARTAMENTO':
            alias = post_data.get('alias', '').strip().upper()
            if alias:
                post_data['username'] = alias

        form = AuthenticationForm(request, data=post_data)
        if form.is_valid():
            user = form.get_user()
            politica = obtener_politica(user)
            if politica and politica.doble_factor_activo:
                return iniciar_verificacion(request, user, next_url, politica)
            login(request, user)

            # Lógica de "Recuérdame"
            if request.POST.get('remember_me'):
                # Si marca recuérdame, la sesión dura 2 semanas (valor por defecto de Django si no se especifica) 
                # o podemos dejar que use el SESSION_COOKIE_AGE definido si es persistente.
                # Al no llamar a set_expiry(0), se usa el valor de SESSION_COOKIE_AGE.
                request.session.set_expiry(None)
            else:
                # Si no marca recuérdame, la sesión expira al cerrar el navegador
                request.session.set_expiry(0)

            messages.success(request, 'Inicio de sesión exitoso')

            return redirect(next_url)
        else:
            messages.error(request, 'Credenciales invalidas')
    else:
        form = AuthenticationForm()

    return render(request, 'base_login.html', {
        'form': form,
        'next': next_url,
        'tipo_acceso': tipo_acceso
    })


def logout_view(request):
    logout(request)
    return redirect('usuarios:login')


@login_required
def perfil_view(request):
    user = request.user
    if request.method == 'POST':
        user.first_name = request.POST.get('first_name', '').upper()
        user.last_name = request.POST.get('last_name', '').upper()
        user.email = request.POST.get('email', '').lower()
        user.save()
        messages.success(request, 'Perfil actualizado correctamente.')
        return redirect('usuarios:perfil')

    modulos = user.modulos.all()
    return render(request, 'usuarios/perfil.html', {
        'user': user,
        'modulos': modulos
    })


@login_required
def cambiar_password_view(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request,
                                     user)  # Importante para no desloguear si no se quiere, pero el usuario pidió que se desloguee.
            # El usuario pidió: "al cambiarla se desloguea de la sessión"
            logout(request)
            messages.success(request, 'Contraseña cambiada correctamente. Por favor, inicia sesión de nuevo.')
            return redirect('usuarios:login')
    else:
        form = PasswordChangeForm(request.user)

    return render(request, 'usuarios/cambiar_password.html', {'form': form})


def registro_view(request):
    if request.user.is_authenticated:
        return redirect('intranet:index')

    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            form.save()
            messages.info(request,
                          'Su cuenta quedará inactiva hasta que un administrador apruebe su registro. Mientras tanto no puede iniciar sesión.')
            return redirect('usuarios:login')
    else:
        form = RegistroForm()

    return render(request, 'usuarios/registro.html', {'form': form})


@login_required
def buscar_funcionario_ajax(request):
    """
    Busca funcionarios (usuarios) de forma precisa por nombre + apellido o username (RUT).
    Incluye un delay de 250ms para optimizar las consultas al servidor.
    Permite filtrar por establecimiento del usuario logueado y opcionalmente por departamento.
    """
    time.sleep(0.25)  # Delay de 250ms solicitado

    q = (request.GET.get('q') or request.GET.get('term') or '').upper()
    # Si viene departamento_id en el GET, se usa ese, sino se usa el del usuario logueado.
    departamento_id = request.GET.get('departamento_id') or request.user.departamento_id

    # Base queryset: Usuarios activos
    queryset = User.objects.all()

    # El usuario logueado debe pertenecer a un establecimiento para filtrar, 
    # de lo contrario podría ser un superusuario o alguien sin establecimiento asignado.
    if request.user.establecimiento_id:
        queryset = queryset.filter(establecimiento=request.user.establecimiento)

    # Filtro por departamento
    if departamento_id:
        queryset = queryset.filter(departamento_id=departamento_id)

    if q:
        # Búsqueda por username (RUT), o nombre/apellido (o combinación)
        q_parts = q.split(' ')
        if len(q_parts) > 1:
            # Si hay más de una palabra, buscamos por combinación de nombre y apellido
            queryset = queryset.filter(
                Q(username__icontains=q) |
                (Q(first_name__icontains=q_parts[0]) & Q(last_name__icontains=' '.join(q_parts[1:]))) |
                (Q(first_name__icontains=' '.join(q_parts[:-1])) & Q(last_name__icontains=q_parts[-1]))
            )
        else:
            queryset = queryset.filter(
                Q(username__icontains=q) |
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q)
            )

    results = []
    for user in queryset[:20]:  # Limitar resultados por rendimiento
        results.append({
            'id': user.id,
            'text': f"{user.first_name} {user.last_name}"
        })

    return JsonResponse({'results': results})


@login_required
def cambiar_establecimiento_view(request, establecimiento_id):
    establecimiento = Establecimiento.objects.filter(id=establecimiento_id).first()
    if establecimiento:
        request.user.establecimiento = establecimiento
        request.user.save()
        messages.success(request, f'Se ha cambiado al establecimiento: {establecimiento.nombre}')
    else:
        messages.error(request, 'Establecimiento no encontrado.')

    return redirect(request.META.get('HTTP_REFERER', 'intranet:index'))


@login_required
def list_users(request):
    objects = User.objects.filter(establecimiento=request.user.establecimiento).order_by('id')
    filter_form = FiltroUsuarios(request.GET)

    if request.method == 'GET':
        if filter_form.is_valid():
            data = filter_form.cleaned_data
            if data['username']:
                objects = objects.filter(username__icontains=data['username'])
            if data['first_name']:
                objects = objects.filter(first_name__icontains=data['first_name'])
            if data['last_name']:
                objects = objects.filter(last_name__icontains=data['last_name'])
            if data['email']:
                objects = objects.filter(email__icontains=data['email'])

    paginator = Paginator(objects, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(request, 'usuarios/list_user.html', {
        'page_obj': page_obj,
        'paginator': paginator,
        'is_paginated': page_obj.has_other_pages(),
        'filter_form': filter_form
    })


class UsuarioCreateView(StandardCreateView):
    model = User
    form_class = UsuarioForm
    title = 'Crear Usuario'
    success_url = reverse_lazy('usuarios:list_usuario')
    template_name = 'usuarios/form_create_user.html'

    def get_list_url(self):
        return reverse_lazy('usuarios:list_usuario')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = self.title
        context['submit_label'] = 'Crear'
        return context


class UsuarioUpdateView(StandardUpdateView):
    model = User
    form_class = UsuarioForm
    title = 'Editar Configuración de Usuario'
    success_url = reverse_lazy('usuarios:list_usuario')
    template_name = 'usuarios/form_create_user.html'

    def get_list_url(self):
        return reverse_lazy('usuarios:list_usuario')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = self.title
        context['submit_label'] = 'Actualizar'
        return context


# @require_POST
# def correo_desactivar(request, pk):
#     return catalogo_desactivar(request, pk, ConfiguracionUsuario, 'core:correo_list')


class UserListView(StandardListView):
    model = User
    filter_form_class = FiltroUsuarios
    template_name = "usuarios/list_user.html"

    title = "Usuarios"

    list_url_name = "usuarios:list_usuario"
    create_url_name = "usuarios:crear_usuario"
    update_url_name = "usuarios:actualizar_usuario"
    delete_url_name = "usuarios:update_user"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("establecimiento")

        self.filter_form = self.filter_form_class(self.request.GET)

        if self.filter_form.is_valid():
            data = self.filter_form.cleaned_data

            if data.get("username"):
                queryset = queryset.filter(username__icontains=data["username"])

            if data.get("first_name"):
                queryset = queryset.filter(first_name__icontains=data["first_name"])

            if data.get("last_name"):
                queryset = queryset.filter(last_name__icontains=data["last_name"])

            if data.get("email"):
                queryset = queryset.filter(email__icontains=data["email"])

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_form"] = self.filter_form
        return context
