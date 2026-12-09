"""Persistencia documental propia de convenios; reutiliza la política HTML."""
from django.core.exceptions import ValidationError
from edicion_documental.servicios import sanear_html


def comprobar_revision(convenio, revision):
    actual = str(convenio.history.latest().history_id)
    if str(revision or '') != actual:
        raise ValidationError('El convenio cambió desde que lo abrió. Copie su contenido y recargue la página antes de guardar.')


def preparar_documento(convenio, usuario, motivo='Guardado de borrador'):
    """Preparar antes de save(); el llamador conserva su transacción y permisos."""
    convenio.documento_principal = sanear_html(convenio.documento_principal)
    convenio.updated_by = usuario
    convenio._history_user = usuario
    convenio._change_reason = motivo


def restaurar_documento(convenio, revision_historica, usuario):
    """Restaurar solo HTML; save() crea una revisión sin borrar las anteriores."""
    convenio.documento_principal = revision_historica.documento_principal
    preparar_documento(convenio, usuario, f'Restauración de contenido: revisión {revision_historica.history_id}')
    convenio.save()
