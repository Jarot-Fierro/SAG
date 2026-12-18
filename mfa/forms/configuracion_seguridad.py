from django import forms

from mfa.models.configuracion_seguridad import ConfiguracionSeguridad


class ConfiguracionSeguridadForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionSeguridad
        fields = (
            'establecimiento', 'metodo', 'vigencia_codigo',
            'max_intentos', 'tiempo_bloqueo', 'tiempo_reenvio', 'max_reenvios',
        )
        labels = {
            'max_intentos': 'Máximo de intentos fallidos',
            'max_reenvios': 'Máximo de reenvíos',
        }
        help_texts = {
            'metodo': 'Sin doble factor permite el acceso solo con contraseña, incluso si la política global exige MFA.',
            'establecimiento': 'La configuración global se aplica solo cuando el establecimiento no tiene una propia.',
            'max_reenvios': 'Usa 0 para deshabilitar los reenvíos.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['establecimiento'].empty_label = 'Global'

    def clean_establecimiento(self):
        establecimiento = self.cleaned_data['establecimiento']
        if establecimiento is None:
            globales = ConfiguracionSeguridad.objects.filter(establecimiento__isnull=True)
            if globales.exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError('Ya existe una configuración global. Edita la existente.')
        return establecimiento
