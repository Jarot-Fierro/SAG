from base64 import b64encode
from math import ceil
from secrets import token_urlsafe
from time import time

from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from core.models import User
from mfa.models import ConfiguracionSeguridad, DispositivoTOTP, VerificacionOTP
from mfa.services.otp_service import ErrorOTP, enviar_otp, obtener_politica, validar_otp
from mfa.services.totp_service import (
    ErrorTOTP, VIGENCIA_REGISTRO, confirmar_registro, iniciar_registro, validar_totp,
)


def _volver(request, mensaje):
    request.session.pop('mfa_pendiente', None)
    messages.error(request, mensaje)
    return redirect('usuarios:login')


def _enviar(request, usuario_id, anterior=None):
    return enviar_otp(
        usuario_id, request.session.session_key, reenviar_id=anterior,
        ip=request.META.get('REMOTE_ADDR'), user_agent=request.headers.get('User-Agent', ''),
    )


def iniciar_verificacion(request, usuario, destino, politica):
    """Solo después de que AuthenticationForm haya validado la contraseña."""
    request.session.cycle_key()
    pendiente = {
        'destino': destino, 'backend': usuario.backend, 'metodo': politica.metodo,
        'recordar': bool(request.POST.get('remember_me')),
    }
    if politica.metodo == ConfiguracionSeguridad.Metodo.TOTP:
        dispositivo = DispositivoTOTP.objects.filter(usuario=usuario).first()
        pendiente.update({
            'id': token_urlsafe(), 'usuario': usuario.pk, 'centro': usuario.establecimiento_id,
            'firma': usuario.get_session_auth_hash(), 'vence': time() + VIGENCIA_REGISTRO.total_seconds(),
            'registro': not dispositivo or not dispositivo.confirmado,
            'dispositivo': dispositivo.pk if dispositivo else None,
        })
    else:
        try:
            pendiente['id'] = str(_enviar(request, usuario.pk))
        except ErrorOTP as error:
            return _volver(request, str(error))
    request.session['mfa_pendiente'] = pendiente
    request.session.set_expiry(0)
    return redirect('mfa:verificar')


def _completar(request, usuario, pendiente):
    request.session.pop('mfa_pendiente')
    login(request, usuario, backend=pendiente['backend'])
    request.session.set_expiry(None if pendiente['recordar'] else 0)
    messages.success(request, 'Inicio de sesión exitoso')
    return redirect(pendiente['destino'])


@transaction.atomic
def _verificar_totp(request, pendiente):
    usuario = User.objects.select_for_update().filter(pk=pendiente['usuario'], is_active=True).first()
    if (time() >= pendiente['vence'] or not usuario or usuario.establecimiento_id != pendiente['centro']
            or not constant_time_compare(usuario.get_session_auth_hash(), pendiente['firma'])):
        return _volver(request, 'La solicitud venció o cambió tu cuenta. Inicia sesión nuevamente.')
    politica = obtener_politica(usuario)
    if not politica or not politica.doble_factor_activo or politica.metodo != pendiente['metodo']:
        return _volver(request, 'Cambió la configuración de acceso. Inicia sesión nuevamente.')

    registro = pendiente['registro']
    dispositivo = DispositivoTOTP.objects.filter(usuario=usuario).first()
    if 'dispositivo' not in pendiente or pendiente['dispositivo'] != (dispositivo.pk if dispositivo else None):
        return _volver(request, 'Cambió el dispositivo vinculado. Inicia sesión nuevamente.')
    sesion = request.session.session_key
    error = ''
    qr = None
    try:
        if request.method == 'POST':
            if request.POST.get('solicitud') != pendiente['id']:
                return redirect('mfa:verificar')
            codigo = request.POST.get('codigo')
            if registro:
                valido = confirmar_registro(usuario.pk, sesion, codigo)
            else:
                valido = validar_totp(usuario.pk, codigo)
            if valido:
                return _completar(request, usuario, pendiente)
            error = 'Código incorrecto o ya utilizado. Prueba con el siguiente código de SAG.'
        if DispositivoTOTP.objects.filter(usuario=usuario, bloqueado_hasta__gt=timezone.now()).exists():
            return _volver(request, 'Verificación bloqueada temporalmente por exceso de intentos.')
        if registro:
            qr = b64encode(iniciar_registro(usuario.pk, sesion)).decode('ascii')
            if not dispositivo:
                request.session['mfa_pendiente'] = {
                    **pendiente, 'dispositivo': DispositivoTOTP.objects.get(usuario=usuario).pk,
                }
    except ErrorTOTP as exc:
        return _volver(request, str(exc))
    return render(request, 'seguridad/verificar_totp.html', {
        'qr': qr,
        'solicitud': pendiente['id'], 'error': error,
    })


@sensitive_post_parameters('codigo')
@never_cache
@require_http_methods(['GET', 'POST'])
def verificar_otp(request):
    if request.user.is_authenticated:
        return redirect('intranet:index')
    pendiente = request.session.get('mfa_pendiente')
    if not pendiente:
        return redirect('usuarios:login')
    if pendiente.get('metodo') == ConfiguracionSeguridad.Metodo.TOTP:
        return _verificar_totp(request, pendiente)
    otp = VerificacionOTP.objects.select_related('usuario').filter(
        pk=pendiente['id'], estado=VerificacionOTP.Estado.PENDIENTE,
        usuario__is_active=True, ultimo_envio__isnull=False,
    ).first()
    if not otp or otp.is_expired():
        return _volver(request, 'El código ya no está vigente. Inicia sesión nuevamente.')

    usuario = otp.usuario
    politica = obtener_politica(usuario)
    if not politica or not politica.doble_factor_activo or politica.metodo != ConfiguracionSeguridad.Metodo.EMAIL:
        return _volver(request, 'Cambió la configuración de acceso. Inicia sesión nuevamente.')

    error = ''
    if request.method == 'POST':
        if request.POST.get('solicitud') != str(otp.pk):
            return redirect('mfa:verificar')
        if request.POST.get('accion') == 'reenviar':
            try:
                nuevo = _enviar(request, usuario.pk, otp.pk)
            except ErrorOTP as exc:
                if not VerificacionOTP.objects.filter(pk=otp.pk, estado=VerificacionOTP.Estado.PENDIENTE).exists():
                    return _volver(request, str(exc))
                error = str(exc)
            else:
                request.session['mfa_pendiente'] = {**pendiente, 'id': str(nuevo)}
                messages.success(request, 'Enviamos un nuevo código. Usa el correo más reciente.')
                return redirect('mfa:verificar')
        else:
            try:
                valido = validar_otp(usuario.pk, request.session.session_key, otp.pk, request.POST.get('codigo'))
            except ErrorOTP as exc:
                return _volver(request, str(exc))
            if valido:
                return _completar(request, usuario, pendiente)
            otp.refresh_from_db()
            if otp.estado == VerificacionOTP.Estado.BLOQUEADO:
                return _volver(request, 'Demasiados intentos. La verificación está bloqueada temporalmente.')
            if otp.estado != VerificacionOTP.Estado.PENDIENTE:
                return _volver(request, 'El código ya no está vigente. Inicia sesión nuevamente.')
            error = 'Código incorrecto. Revisa los seis dígitos e inténtalo nuevamente.'

    nombre, _, dominio = usuario.email.partition('@')
    ahora = timezone.now()
    return render(request, 'seguridad/verificar_otp.html', {
        'correo': f'{nombre[:1]}***@{dominio}', 'solicitud': otp.pk, 'error': error,
        'vigencia': max(0, ceil((otp.fecha_expiracion - ahora).total_seconds())),
        'espera': max(0, politica.tiempo_reenvio - int((ahora - otp.fecha_creacion).total_seconds())),
        'puede_reenviar': otp.reenvios < politica.max_reenvios,
    })
