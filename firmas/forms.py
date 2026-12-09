from django import forms

from .servicios.apis_firmagob import AparienciaFirma, ErrorFirma, MAX_PDF, validar_pdf_apariencia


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


class AutorizacionFirmaForm(AparienciaFirmaForm):
    """Campos comunes de autorización; cada subclase determina el PDF del servidor."""

    operacion = forms.CharField(widget=forms.HiddenInput)
    otp = forms.RegexField(
        label='OTP del funcionario', regex=r'^[0-9]{6}$',
        widget=forms.PasswordInput(attrs={'autocomplete': 'off', 'inputmode': 'numeric', 'maxlength': '6'}),
        error_messages={'invalid': 'Ingrese los seis d\u00edgitos del OTP vigente.'},
    )
    consentimiento = forms.BooleanField(label='He revisado el PDF y autorizo su firma con mi certificado.')

    def obtener_pdf(self):
        raise NotImplementedError

    def clean(self):
        datos = super().clean()
        if not self.errors:
            try:
                validar_pdf_apariencia(self.obtener_pdf(), self.apariencia())
            except ErrorFirma as exc:
                self.add_error(None, str(exc))
        return datos


class FirmaDocumentoForm(AutorizacionFirmaForm):
    """Firma un PDF existente suministrado por la app; el POST no puede sustituirlo."""

    def __init__(self, *args, pdf, **kwargs):
        super().__init__(*args, **kwargs)
        if not isinstance(pdf, (bytes, bytearray, memoryview)):
            raise TypeError('pdf debe contener los bytes del documento autorizado por el servidor.')
        self._pdf = bytes(pdf)

    def obtener_pdf(self):
        return self._pdf


class FirmaForm(AutorizacionFirmaForm):
    """Pantalla independiente: el usuario selecciona y sube su PDF."""

    documento = forms.FileField(
        label='PDF a firmar',
        widget=forms.ClearableFileInput(attrs={'accept': '.pdf,application/pdf', 'class': 'form-control'}),
    )

    def obtener_pdf(self):
        documento = self.cleaned_data['documento']
        documento.seek(0)
        try:
            return documento.read()
        finally:
            documento.seek(0)

    def clean_documento(self):
        documento = self.cleaned_data['documento']
        if documento.size > MAX_PDF:
            raise forms.ValidationError('Seleccione un PDF de hasta 3,7 MB.')
        if documento.read(5) != b'%PDF-':
            raise forms.ValidationError('El archivo no contiene una cabecera PDF válida.')
        documento.seek(0)
        return documento
