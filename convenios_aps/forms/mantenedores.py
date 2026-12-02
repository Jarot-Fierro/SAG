"""Formularios de mantenedores de convenios APS."""

from django import forms

from ..models import ArchivoConvenioAPS, TipoConvenioAPS, TipoEstablecimiento, UnidadOperativa


class FormTipoConvenioAPS(forms.ModelForm):
    class Meta:
        model = TipoConvenioAPS
        fields = ['nombre']
        widgets = {'nombre': forms.TextInput(attrs={'class': 'form-control'})}


class FormTipoEstablecimiento(forms.ModelForm):
    class Meta:
        model = TipoEstablecimiento
        fields = ['nombre']
        widgets = {'nombre': forms.TextInput(attrs={'class': 'form-control'})}


class FormUnidadOperativa(forms.ModelForm):
    class Meta:
        model = UnidadOperativa
        fields = ['nombre', 'tipo_establecimiento']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'tipo_establecimiento': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_establecimiento'].required = True


class FormArchivoConvenioAPS(forms.ModelForm):
    class Meta:
        model = ArchivoConvenioAPS
        fields = ['archivo']
        widgets = {
            'archivo': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.xlsx,.xls,.csv,.pdf,.doc,.docx',
            }),
        }
