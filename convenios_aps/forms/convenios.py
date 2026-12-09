"""Formulario de convenio con destinatarios dependientes y carga múltiple."""

import json

from django import forms
from edicion_documental.forms import ContenidoHTMLField
from edicion_documental.widgets import EditorDocumentalWidget

from ..models import CrearConvenioAPS
from .mantenedores import FormArchivoConvenioAPS


AnexosConvenioFormSet = forms.formset_factory(
    FormArchivoConvenioAPS, extra=1, can_delete=True,
)


class FormCrearConvenioAPS(forms.ModelForm):
    documento_principal = ContenidoHTMLField(required=False, label='Contenido del convenio',
                                             widget=EditorDocumentalWidget())
    revision = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = CrearConvenioAPS
        fields = [
            'tipo_convenio', 'tipo_establecimiento',
            'nombre_contacto', 'correo_electronico', 'numero_telefono',
            'documento_principal',
        ]
        widgets = {
            'tipo_establecimiento': forms.Select(attrs={'class': 'form-select'}),
            'tipo_convenio': forms.Select(attrs={'class': 'form-select'}),
            'nombre_contacto': forms.TextInput(attrs={'class': 'form-control'}),
            'correo_electronico': forms.EmailInput(attrs={'class': 'form-control'}),
            'numero_telefono': forms.TextInput(attrs={'class': 'form-control', 'type': 'tel'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and not self.is_bound:
            self.fields['revision'].initial = str(self.instance.history.latest().history_id)
        self.configure_dependent_selects()

    def configure_dependent_selects(self):
        """Preparar opciones para el frontend después de aplicar el ámbito del usuario."""
        field = self.fields['tipo_establecimiento']
        destinatarios = field.queryset.order_by('nombre').prefetch_related('tipos_convenio')
        options = [
            {'id': obj.pk, 'nombre': obj.nombre,
             'parents': [tipo.pk for tipo in obj.tipos_convenio.all()]}
            for obj in destinatarios
        ]
        field.empty_label = 'Seleccione un hospital o municipalidad'
        field.widget.attrs.update({
            'disabled': True,
            'aria-disabled': 'true',
            'data-dependent-options': json.dumps(options),
            'data-parent-field': self.add_prefix('tipo_convenio'),
            'data-placeholder': field.empty_label,
        })
