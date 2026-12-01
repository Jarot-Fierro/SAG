"""Mail delivery for surveys: establishment settings first, environment fallback."""
import logging
import os
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string

from core.models.configuracion_correo import ConfiguracionCorreo

logger = logging.getLogger(__name__)
SMTP_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'


def _email_setting(name, default=None):
    # Explicit Django settings (including test overrides) take precedence over defaults.
    if settings.is_overridden(name):
        return getattr(settings, name)
    return os.environ.get(name, getattr(settings, name, default))


def _boolean(value):
    if isinstance(value, bool):
        return value
    value = str(value).strip().lower()
    if value not in {'true', 'false', '1', '0', 'yes', 'no', 'on', 'off'}:
        raise ValueError('Configuración SMTP: valor booleano inválido.')
    return value in {'true', '1', 'yes', 'on'}


def _core_config(request, form_info, funcionario):
    # The survey owner's institution determines the sender, not the recipient's domain.
    establecimiento_id = getattr(getattr(form_info, 'creator', None), 'establecimiento_id', None)
    if not establecimiento_id:
        establecimiento_id = getattr(funcionario, 'establecimiento_id', None)
    if not establecimiento_id:
        establecimiento_id = getattr(getattr(request, 'user', None), 'establecimiento_id', None)
    configs = ConfiguracionCorreo.objects.filter(activo=True)
    if establecimiento_id:
        return configs.filter(establecimiento_id=establecimiento_id).first()
    # A single configured sender can be used when there is no institution to resolve.
    candidates = list(configs.order_by('pk')[:2])
    return candidates[0] if len(candidates) == 1 else None


def send_form_email(request, form_info, *, recipient, subject, body, template_name, context, funcionario=None):
    """Return True only when a mail backend accepts the message; log failed attempts."""
    html = render_to_string(template_name, context)
    backend = _email_setting('EMAIL_BACKEND', SMTP_BACKEND)

    def deliver(source, options, sender):
        if options['use_tls'] and options['use_ssl']:
            raise ValueError('TLS y SSL no pueden estar habilitados simultáneamente.')
        timeout = int(_email_setting('EMAIL_TIMEOUT', 15) or 15)
        with get_connection(backend=backend, timeout=timeout, **options) as connection:
            message = EmailMultiAlternatives(subject=subject, body=body, from_email=sender,
                                             to=[recipient], connection=connection)
            message.attach_alternative(html, 'text/html')
            if message.send(fail_silently=False) != 1:
                raise RuntimeError('El backend no aceptó el mensaje.')
        logger.info('Correo de formularios aceptado por el backend. Origen: %s.', source)
        return True

    def log_failure(source, error):
        # Do not log passwords, tokens, message bodies or SMTP authentication payloads.
        logger.error('Falló el envío de formularios. Origen: %s. Error: %s. Código SMTP: %s.',
                     source, type(error).__name__, getattr(error, 'smtp_code', 'no disponible'))

    try:
        config = _core_config(request, form_info, funcionario)
        if config:
            password = config.smtp_password
            if all((config.smtp_host, config.smtp_port, config.smtp_usuario, password, config.email_remitente)):
                return deliver('core.ConfiguracionCorreo', {
                    'host': config.smtp_host, 'port': config.smtp_port,
                    'username': config.smtp_usuario, 'password': password,
                    'use_tls': config.smtp_tls, 'use_ssl': config.smtp_ssl,
                }, formataddr((config.nombre_remitente, config.email_remitente)))
            logger.warning('La configuración de correo de core está incompleta; se intentará el entorno.')
    except Exception as error:
        log_failure('core.ConfiguracionCorreo', error)

    try:
        options = {
            'host': _email_setting('EMAIL_HOST', ''),
            'port': int(_email_setting('EMAIL_PORT', 25)),
            'username': _email_setting('EMAIL_HOST_USER', ''),
            'password': _email_setting('EMAIL_HOST_PASSWORD', ''),
            'use_tls': _boolean(_email_setting('EMAIL_USE_TLS', False)),
            'use_ssl': _boolean(_email_setting('EMAIL_USE_SSL', False)),
        }
        if backend == SMTP_BACKEND and not all((options['host'], options['username'], options['password'])):
            logger.error('No hay credenciales SMTP completas en core ni en las variables de entorno.')
            return False
        sender = _email_setting('DEFAULT_FROM_EMAIL') or options['username']
        return deliver('variables de entorno/settings', options, sender)
    except Exception as error:
        log_failure('variables de entorno/settings', error)
        return False
