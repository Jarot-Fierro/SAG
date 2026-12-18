"""OTP por correo. Invocar tras validar la contraseña, con una sesión temporal rotada."""
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from core.models import ConfiguracionCorreo, User
from core.services.email_service import EmailService
from mfa.models import ConfiguracionSeguridad, EventoSeguridad, VerificacionOTP

Estado = VerificacionOTP.Estado
Evento = EventoSeguridad.Evento


class ErrorOTP(Exception):
    """La solicitud no pudo completarse. Nunca autoriza el ingreso."""


def obtener_politica(usuario):
    politicas = ConfiguracionSeguridad.objects
    if usuario.establecimiento_id:
        local = politicas.filter(establecimiento_id=usuario.establecimiento_id).first()
        if local:
            return local
    return politicas.filter(establecimiento=None).first()


def _cuenta(usuario_id, sesion):
    # Todas las operaciones de la cuenta adquieren primero el mismo bloqueo.
    usuario = User.objects.select_for_update().filter(pk=usuario_id, is_active=True).first()
    if not usuario or not sesion:
        raise ErrorOTP('Cuenta o sesión no disponible.')
    politica = obtener_politica(usuario)
    if not politica or not politica.doble_factor_activo or politica.metodo != 'EMAIL':
        raise ErrorOTP('Verificación por correo no habilitada.')
    if usuario.verificaciones_otp.filter(bloqueado_hasta__gt=timezone.now()).exists():
        raise ErrorOTP('Verificación bloqueada temporalmente.')
    return usuario, politica


def _firma_sesion(usuario, sesion):
    datos = (usuario.pk, usuario.establecimiento_id, usuario.email, usuario.get_session_auth_hash(), sesion)
    return salted_hmac('mfa.sesion', repr(datos), algorithm='sha256').hexdigest()


def _firma_codigo(otp, codigo):
    return salted_hmac('mfa.codigo', f'{otp.pk}:{codigo}', algorithm='sha256').hexdigest()


def _evento(otp, tipo, exitoso):
    EventoSeguridad.objects.create(
        usuario_id=otp.usuario_id, establecimiento_id=otp.establecimiento_id,
        verificacion=otp, evento=tipo, exitoso=exitoso,
        ip=otp.ip_solicitud, user_agent=otp.user_agent_solicitud,
    )


def _pendiente(usuario, sesion, identificador):
    otp = usuario.verificaciones_otp.select_for_update().filter(pk=identificador, estado=Estado.PENDIENTE).first()
    if not otp or not constant_time_compare(otp.sesion_hash, _firma_sesion(usuario, sesion)):
        raise ErrorOTP('Solicitud no válida.')
    return otp


def enviar_otp(usuario_id, sesion, *, reenviar_id=None, ip=None, user_agent=''):
    """Devuelve el nuevo UUID que la sesión debe guardar, también al reenviar."""
    with transaction.atomic():
        usuario, politica = _cuenta(usuario_id, sesion)
        try:
            validate_email(usuario.email)
        except ValidationError as exc:
            raise ErrorOTP('Correo no válido.') from exc
        config = ConfiguracionCorreo.objects.select_related('establecimiento').filter(
            establecimiento_id=usuario.establecimiento_id, activo=True,
        ).first()
        if not config:
            raise ErrorOTP('Correo institucional no configurado.')

        ahora = timezone.now()
        vigencia = timedelta(minutes=politica.vigencia_codigo)
        solicitudes = usuario.verificaciones_otp
        anterior = _pendiente(usuario, sesion, reenviar_id) if reenviar_id is not None else None
        if anterior and anterior.reenvios >= politica.max_reenvios:
            raise ErrorOTP('Límite de reenvíos alcanzado.')
        espera = timedelta(seconds=politica.tiempo_reenvio)
        if solicitudes.filter(fecha_creacion__gt=ahora - espera).exists():
            raise ErrorOTP('Espera antes de solicitar otro código.')
        if solicitudes.filter(fecha_creacion__gt=ahora - vigencia).count() >= 1 + politica.max_reenvios:
            raise ErrorOTP('Límite de solicitudes alcanzado.')

        pendientes = solicitudes.filter(estado=Estado.PENDIENTE)
        pendientes.filter(fecha_expiracion__lte=ahora).update(estado=Estado.EXPIRADO)
        pendientes.update(estado=Estado.CANCELADO)
        # No se puede validar hasta que SMTP confirme el envío.
        otp = VerificacionOTP(
            usuario=usuario, establecimiento_id=usuario.establecimiento_id,
            sesion_hash=_firma_sesion(usuario, sesion), fecha_expiracion=ahora + vigencia,
            reenvios=anterior.reenvios + 1 if anterior else 0,
            ip_solicitud=ip, user_agent_solicitud=user_agent[:512],
        )
        codigo = f'{secrets.randbelow(1_000_000):06d}'
        otp.codigo_hash = _firma_codigo(otp, codigo)
        otp.save()

    # No mantener la fila de usuario bloqueada durante la conexión SMTP.
    enviado = bool(EmailService.send_email_with_config(
        config=config, subject='SAG - Código de verificación de acceso',
        recipient_list=[usuario.email], template_name='seguridad/emails/codigo_otp.html',
        context={'codigo': codigo, 'minutos': politica.vigencia_codigo},
    ))
    with transaction.atomic():
        otp = VerificacionOTP.objects.select_for_update().get(pk=otp.pk)
        if otp.estado != Estado.PENDIENTE:
            raise ErrorOTP('Solicitud reemplazada.')
        if not enviado:
            otp.estado = Estado.ERROR_ENVIO
        elif otp.is_expired():
            otp.estado = Estado.EXPIRADO
        else:
            otp.ultimo_envio = timezone.now()
        otp.save(update_fields=['estado', 'ultimo_envio'])
        _evento(otp, Evento.REENVIO if anterior else Evento.ENVIO, enviado)
    if not otp.ultimo_envio:
        raise ErrorOTP('No se pudo entregar un código vigente.')
    return otp.pk


@transaction.atomic
def validar_otp(usuario_id, sesion, identificador, codigo):
    """Consume el código una sola vez. Solo True acredita la verificación."""
    usuario, politica = _cuenta(usuario_id, sesion)
    otp = _pendiente(usuario, sesion, identificador)
    ahora = timezone.now()
    if not otp.ultimo_envio:
        return False
    if otp.fecha_expiracion <= ahora:
        otp.estado = Estado.EXPIRADO
        otp.save(update_fields=['estado'])
        return False

    valido = (isinstance(codigo, str) and len(codigo) == 6 and codigo.isascii() and codigo.isdigit()
              and constant_time_compare(otp.codigo_hash, _firma_codigo(otp, codigo)))
    _evento(otp, Evento.VALIDACION, valido)
    if valido:
        otp.estado = Estado.UTILIZADO
        otp.fecha_utilizacion = ahora
    else:
        otp.intentos += 1
        bloqueo = timedelta(minutes=politica.tiempo_bloqueo)
        # Reiniciar el login o reenviar no borra los fallos recientes de la cuenta.
        fallos = usuario.eventos_mfa.filter(evento=Evento.VALIDACION, exitoso=False, fecha__gte=ahora - bloqueo)
        if otp.intentos >= politica.max_intentos or fallos.count() >= politica.max_intentos:
            otp.estado = Estado.BLOQUEADO
            otp.bloqueado_hasta = ahora + bloqueo
            _evento(otp, Evento.BLOQUEO, True)
    otp.save(update_fields=['estado', 'fecha_utilizacion', 'intentos', 'bloqueado_hasta'])
    return valido
