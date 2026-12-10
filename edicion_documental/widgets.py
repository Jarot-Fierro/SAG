from django import forms
from django.templatetags.static import static


class EditorDocumentalWidget(forms.Textarea):
    """Textarea con TinyMCE; funciona también como texto sin JavaScript."""
    def __init__(self, attrs=None):
        super().__init__({'class': 'form-control', 'rows': 18,
                          'data-editor-documental': 'true', **(attrs or {})})

    @property
    def media(self):
        return forms.Media(
            css={'all': (static('edicion_documental/css/preview_pdf.css'),)},
            js=(static('core/libs/tinymce/js/tinymce/tinymce.min.js'),
                static('edicion_documental/js/paginacion.js'),
                static('edicion_documental/js/editor.js'),
                static('edicion_documental/js/importador.js') + '?v=html-adjunto-2',
                static('edicion_documental/js/preview_pdf.js')),
        )
