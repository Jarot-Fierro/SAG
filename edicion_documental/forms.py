from django import forms

from .servicios import importar_docx, sanear_html


class ImportarDocumentoForm(forms.Form):
    archivo = forms.FileField(label='Archivo Word', widget=forms.ClearableFileInput(
        attrs={'accept': '.docx', 'class': 'form-control'}))

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        self.resultado = importar_docx(archivo)
        return archivo


class ContenidoHTMLField(forms.CharField):
    """Campo reutilizable que aplica la política HTML al validar el formulario."""
    def clean(self, value):
        return sanear_html(super().clean(value))


class PrevisualizarDocumentoForm(forms.Form):
    contenido = ContenidoHTMLField(label='Contenido del documento')
    registro_id = forms.IntegerField(required=False, min_value=1)
