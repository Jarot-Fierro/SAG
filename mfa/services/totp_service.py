"""Segundo factor para uso interno tras comprobar la contraseña del usuario.

La vista debe obtener el usuario de la sesión temporal, nunca del formulario.
El PNG es confidencial y solo debe mostrarse sin caché durante el registro.
"""
from datetime import timedelta
from io import BytesIO
from time import time

import pyotp
import qrcode
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_variables

from core.models import User
from core.utils.encryption import decrypt_value, encrypt_value
from mfa.models import ConfiguracionSeguridad, DispositivoTOTP, EventoSeguridad
from mfa.services.otp_service import obtener_politica

INTERVALO = 30
VIGENCIA_REGISTRO = timedelta(minutes=10)
Evento = EventoSeguridad.Evento


class ErrorTOTP(Exception):
    """La operación no está disponible. Nunca concede acceso."""


def _cuenta(usuario_id):
    usuario = User.objects.select_for_update().filter(pk=usuario_id, is_active=True).first()
    if not usuario:
        raise ErrorTOTP('Cuenta no disponible.')
    politica = obtener_politica(usuario)
    if not politica or not politica.doble_factor_activo or politica.metodo != ConfiguracionSeguridad.Metodo.TOTP:
        raise ErrorTOTP('Autenticador no habilitado.')
    dispositivo = DispositivoTOTP.objects.select_for_update().filter(usuario=usuario).first()
    ahora = timezone.now()
    if dispositivo and dispositivo.bloqueado_hasta:
        if dispositivo.bloqueado_hasta > ahora:
            raise ErrorTOTP('Verificación bloqueada temporalmente.')
        dispositivo.intentos = 0
        dispositivo.bloqueado_hasta = None
    return usuario, politica, dispositivo, ahora


def _evento(usuario, evento, exitoso):
    EventoSeguridad.objects.create(
        usuario=usuario, establecimiento_id=usuario.establecimiento_id,
        evento=evento, exitoso=exitoso, detalle='TOTP',
    )


def _firma(usuario, sesion):
    if not sesion:
        raise ErrorTOTP('Se requiere una sesión temporal.')
    datos = (usuario.pk, usuario.establecimiento_id, usuario.get_session_auth_hash(), sesion)
    return salted_hmac('mfa.registro_totp', repr(datos), algorithm='sha256').hexdigest()


@sensitive_variables()
def _generador(dispositivo):
    datos = decrypt_value(dispositivo.secreto_cifrado)
    cuenta, _, secreto = datos.partition(':')
    if cuenta != str(dispositivo.usuario_id) or not secreto:
        raise ErrorTOTP('No se pudo leer el dispositivo.')
    return pyotp.TOTP(secreto, digits=6, interval=INTERVALO)


@sensitive_variables()
@transaction.atomic
def iniciar_registro(usuario_id, sesion):
    """Devuelve el PNG del QR. Nunca reemplaza un dispositivo confirmado."""
    usuario, _, dispositivo, ahora = _cuenta(usuario_id)
    firma = _firma(usuario, sesion)
    if dispositivo and dispositivo.confirmado:
        raise ErrorTOTP('Ya existe un dispositivo confirmado.')
    if dispositivo and dispositivo.registro_expira and dispositivo.registro_expira > ahora:
        if not constant_time_compare(dispositivo.sesion_hash, firma):
            raise ErrorTOTP('Hay un registro pendiente en otra sesión.')
    else:
        dispositivo = dispositivo or DispositivoTOTP(usuario=usuario)
        dispositivo.secreto_cifrado = encrypt_value(f'{usuario.pk}:{pyotp.random_base32()}')
        dispositivo.sesion_hash = firma
        dispositivo.registro_expira = ahora + VIGENCIA_REGISTRO
        dispositivo.save()
        _evento(usuario, Evento.CONFIGURACION, True)

    uri = _generador(dispositivo).provisioning_uri(usuario.username.replace(':', '-'), issuer_name='SAG')
    imagen = BytesIO()
    qrcode.make(uri).save(imagen, format='PNG')
    return imagen.getvalue()


@sensitive_variables()
def confirmar_registro(usuario_id, sesion, codigo):
    return _verificar(usuario_id, codigo, registro=True, sesion=sesion)


@sensitive_variables()
def validar_totp(usuario_id, codigo):
    return _verificar(usuario_id, codigo, registro=False)


@sensitive_variables()
@transaction.atomic
def _verificar(usuario_id, codigo, *, registro, sesion=None):
    usuario, politica, dispositivo, ahora = _cuenta(usuario_id)
    if not dispositivo or dispositivo.confirmado == registro:
        raise ErrorTOTP('Estado de registro no válido.')
    if registro:
        if not dispositivo.registro_expira or dispositivo.registro_expira <= ahora:
            raise ErrorTOTP('El registro expiró. Solicita un nuevo QR.')
        if not constant_time_compare(dispositivo.sesion_hash, _firma(usuario, sesion)):
            raise ErrorTOTP('Sesión de registro no válida.')

    generador = _generador(dispositivo)
    actual = int(time()) // INTERVALO
    aceptado = None
    if isinstance(codigo, str) and len(codigo) == 6 and codigo.isascii() and codigo.isdigit():
        # Un intervalo de tolerancia por desfase del reloj del teléfono.
        for contador in (actual - 1, actual, actual + 1):
            if constant_time_compare(generador.generate_otp(contador), codigo):
                aceptado = contador
    valido = aceptado is not None and (
        dispositivo.ultimo_contador is None or aceptado > dispositivo.ultimo_contador
    )
    if valido:
        dispositivo.ultimo_contador = aceptado
        dispositivo.ultimo_uso = ahora
        dispositivo.intentos = 0
        if registro:
            dispositivo.fecha_confirmacion = ahora
            dispositivo.registro_expira = None
            dispositivo.sesion_hash = ''
    else:
        dispositivo.intentos += 1
        if dispositivo.intentos >= politica.max_intentos:
            dispositivo.bloqueado_hasta = ahora + timedelta(minutes=politica.tiempo_bloqueo)
            _evento(usuario, Evento.BLOQUEO, True)
    dispositivo.save()
    _evento(usuario, Evento.CONFIGURACION if registro else Evento.VALIDACION, valido)
    return valido
