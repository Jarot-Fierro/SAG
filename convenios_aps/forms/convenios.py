"""Formulario de convenio con unidades dependientes y carga múltiple."""

import json

from django import forms

from ..models import CrearConvenioAPS, UnidadOperativa
from .mantenedores import FormArchivoConvenioAPS


AnexosConvenioFormSet = forms.formset_factory(
    FormArchivoConvenioAPS, extra=1, can_delete=True,
)


class FormCrearConvenioAPS(forms.ModelForm):
    class Meta:
        model = CrearConvenioAPS
        fields = [
            'tipo_establecimiento', 'unidad_operativa', 'tipo_convenio',
            'nombre_contacto', 'correo_electronico', 'numero_telefono',
        ]
        widgets = {
            'tipo_establecimiento': forms.Select(attrs={'class': 'form-select'}),
            'unidad_operativa': forms.Select(attrs={'class': 'form-select'}),
            'tipo_convenio': forms.Select(attrs={'class': 'form-select'}),
            'nombre_contacto': forms.TextInput(attrs={'class': 'form-control'}),
            'correo_electronico': forms.EmailInput(attrs={'class': 'form-control'}),
            'numero_telefono': forms.TextInput(attrs={'class': 'form-control', 'type': 'tel'}),
        }

    class Media:
        js = ('convenios_aps/js/convenio_form.js',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        unidades = UnidadOperativa.objects.order_by('nombre')
        self.fields['unidad_operativa'].queryset = unidades
        self.fields['unidad_operativa'].empty_label = 'Seleccione una unidad operativa'
        self.fields['tipo_establecimiento'].widget.attrs.update({
            'data-unidades-operativas': json.dumps(list(unidades.values(
                'id', 'nombre', 'tipo_establecimiento_id',
            ))),
            'data-unidad-field': self.add_prefix('unidad_operativa'),
        })
