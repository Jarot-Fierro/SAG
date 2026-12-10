import base64
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders


def logo_servicio_data_uri():
    """Lee el logo local sin realizar solicitudes HTTP al servidor de estáticos."""
    relative_path = 'core/media/logo_ssa.png'
    candidates = []
    if settings.STATIC_ROOT:
        candidates.append(Path(settings.STATIC_ROOT) / relative_path)
    source_path = finders.find(relative_path)
    if source_path:
        candidates.append(Path(source_path))
    for path in candidates:
        if path.is_file():
            encoded = base64.b64encode(path.read_bytes()).decode('ascii')
            return f'data:image/png;base64,{encoded}'
    raise FileNotFoundError(f'No se encontró el logo del acta: {relative_path}')
