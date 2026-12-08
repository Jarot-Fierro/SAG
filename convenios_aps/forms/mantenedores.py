"""Formularios de mantenedores de convenios APS."""

from django import forms

from ..models import ArchivoConvenioAPS, TipoConvenioAPS, TipoEstablecimiento


class FormTipoConvenioAPS(forms.ModelForm):
    class Meta:
        model = TipoConvenioAPS
        fields = ['nombre']
        widgets = {'nombre': forms.TextInput(attrs={'class': 'form-control'})}


class FormTipoEstablecimiento(forms.ModelForm):
    class Meta:
        model = TipoEstablecimiento
        fields = ['nombre', 'tipos_convenio']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'tipos_convenio': forms.SelectMultiple(attrs={'class': 'form-select'}),
        }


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
