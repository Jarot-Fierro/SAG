"""Integración con FirmaGob."""

from .apis_firmagob import (
    AparienciaFirma, DatosFuncionario, TitularFirma, ErrorFirma, ErrorGuardadoFirma,
    OperacionRepetida, firmar_pdf, firmar_y_guardar, titular_usuario,
    validar_configuracion, validar_pdf_apariencia, imagen_firma, geometria_pdf,
)
from .integracion import (
    DocumentoParaFirmar, FirmaGuardada, crear_operacion_documento,
    validar_operacion_documento, firmar_documento_formulario,
)

__all__ = [
    'AparienciaFirma', 'DatosFuncionario', 'TitularFirma', 'ErrorFirma',
    'ErrorGuardadoFirma', 'OperacionRepetida', 'firmar_pdf', 'firmar_y_guardar',
    'titular_usuario', 'validar_configuracion', 'validar_pdf_apariencia',
    'imagen_firma', 'geometria_pdf', 'DocumentoParaFirmar', 'FirmaGuardada',
    'crear_operacion_documento', 'validar_operacion_documento', 'firmar_documento_formulario',
]
