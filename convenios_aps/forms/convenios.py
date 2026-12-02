"""Formulario de convenio con unidades dependientes y carga múltiple."""

import json

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction

from ..models import ArchivoConvenioAPS, CrearConvenioAPS, UnidadOperativa


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return [] if not self.required else super().clean(data, initial)
        files = data if isinstance(data, (list, tuple)) else [data]
        cleaned, errors = [], []
        model_field = ArchivoConvenioAPS._meta.get_field('archivo')
        for uploaded in files:
            try:
                uploaded = super().clean(uploaded, initial)
                model_field.run_validators(uploaded)
                cleaned.append(uploaded)
            except ValidationError as exc:
                errors.extend(exc.error_list)
        if errors:
            raise ValidationError(errors)
        return cleaned


class FormCrearConvenioAPS(forms.ModelForm):
    adjuntos = MultipleFileField(
        label='Archivos adjuntos', required=False,
        widget=MultipleFileInput(attrs={
            'class': 'form-control',
            'accept': '.xlsx,.xls,.csv,.pdf,.doc,.docx',
        }),
        help_text='Puede seleccionar varios archivos Excel, CSV, PDF o Word.',
    )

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

    def _save_m2m(self):
        super()._save_m2m()
        if getattr(self, '_adjuntos_guardados', False):
            return
        for uploaded in self.cleaned_data.get('adjuntos', []):
            archivo = ArchivoConvenioAPS.objects.create(
                archivo=uploaded,
                establecimiento=self.instance.establecimiento,
                created_by=self.instance.created_by,
                updated_by=self.instance.updated_by,
            )
            self.instance.archivos.add(archivo)
        self._adjuntos_guardados = True

    def save(self, commit=True):
        # Con commit=False, guardar la instancia y luego llamar save_m2m().
        with transaction.atomic():
            return super().save(commit=commit)
