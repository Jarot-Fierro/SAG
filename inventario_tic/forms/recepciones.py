from django import forms

from ..models import RecepcionProducto
from ..models.mantenedores import Contrato


class FormRecepcionProducto(forms.ModelForm):
    cantidad_registrada = forms.IntegerField(label='Cantidad recibida', min_value=1, max_value=2147483647)

    class Meta:
        model = RecepcionProducto
        fields = ['producto', 'cantidad_registrada', 'contrato', 'observacion']
        widgets = {'observacion': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        contratos = Contrato.objects.filter(is_active=True)
        if not user.is_superuser:
            contratos = contratos.filter(establecimiento_id=user.establecimiento_id) if user.establecimiento_id else contratos.none()
        self.fields['contrato'].queryset = contratos.order_by('nombre')
        self.fields['contrato'].empty_label = 'Sin contrato'
        for name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-select tom-select' if name == 'contrato' else 'form-control'


class FormAjusteRecepcionProducto(forms.Form):
    cantidad_anterior = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    cantidad_nueva = forms.IntegerField(
        label='Nueva cantidad registrada', min_value=0, max_value=2147483647,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    motivo = forms.CharField(label='Motivo del reajuste', widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}))

    def clean(self):
        data = super().clean()
        if 'cantidad_nueva' in data and data.get('cantidad_anterior') == data['cantidad_nueva']:
            self.add_error('cantidad_nueva', 'La nueva cantidad debe ser distinta de la actual.')
        return data
