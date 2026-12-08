from django import forms

from .servicios.apis_firmagob_otp import AparienciaFirma, ErrorFirma, MAX_PDF, validar_pdf_apariencia


class AparienciaFirmaForm(forms.Form):
    titulo = forms.CharField(label='Encabezado de la firma', max_length=45, initial='Firmado por:')
    detalle = forms.CharField(label='Texto adicional (opcional)', max_length=70, required=False)
    pagina = forms.RegexField(label='Página', regex=r'^(LAST|[1-9][0-9]{0,3})$', initial='LAST',
                              help_text='LAST para la última página o un número desde 1.')
    x = forms.IntegerField(label='Distancia desde la izquierda (pt)', min_value=0, max_value=2000, initial=45)
    y = forms.IntegerField(label='Distancia desde abajo (pt)', min_value=0, max_value=2000, initial=45)
    ancho = forms.IntegerField(label='Ancho (pt)', min_value=1, max_value=1000, initial=200)
    alto = forms.IntegerField(label='Alto (pt)', min_value=1, max_value=1000, initial=90)

    def __init__(self, *args, funcionario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.funcionario = funcionario

    def apariencia(self):
        return AparienciaFirma(**{campo: self.cleaned_data[campo] for campo in
                                 ('titulo', 'detalle', 'pagina', 'x', 'y', 'ancho', 'alto')},
                               funcionario=self.funcionario)


class FirmaForm(AparienciaFirmaForm):
    documento = forms.FileField(
        label='PDF a firmar',
        widget=forms.ClearableFileInput(attrs={'accept': '.pdf,application/pdf', 'class': 'form-control'}),
    )
    operacion = forms.CharField(widget=forms.HiddenInput)
    otp = forms.RegexField(
        label='OTP del funcionario', regex=r'^[0-9]{6}$',
        widget=forms.PasswordInput(attrs={'autocomplete': 'off', 'inputmode': 'numeric', 'maxlength': '6'}),
        error_messages={'invalid': 'Ingrese los seis d\u00edgitos del OTP vigente.'},
    )
    consentimiento = forms.BooleanField(label='He revisado el PDF y autorizo su firma con mi certificado.')

    def clean(self):
        datos = super().clean()
        if not self.errors:
            documento = datos['documento']
            try:
                validar_pdf_apariencia(documento.read(), self.apariencia())
            except ErrorFirma as exc:
                self.add_error(None, str(exc))
            finally:
                documento.seek(0)
        return datos

    def clean_documento(self):
        documento = self.cleaned_data['documento']
        if documento.size > MAX_PDF:
            raise forms.ValidationError('Seleccione un PDF de hasta 3,7 MB.')
        if documento.read(5) != b'%PDF-':
            raise forms.ValidationError('El archivo no contiene una cabecera PDF válida.')
        documento.seek(0)
        return documento
