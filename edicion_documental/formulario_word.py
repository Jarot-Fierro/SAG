from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from django import forms
from django.core.exceptions import ValidationError

from .servicios.importacion import MAX_DOCX_BYTES, MAX_UNCOMPRESSED_BYTES


def validar_word(datos):
    if len(datos) > MAX_DOCX_BYTES:
        raise ValidationError('El Word supera el máximo de 10 MB.')
    try:
        with ZipFile(BytesIO(datos)) as paquete:
            if not {'[Content_Types].xml', 'word/document.xml'}.issubset(paquete.namelist()):
                raise ValidationError('Seleccione un documento Word válido.')
            archivos = paquete.infolist()
            if len(archivos) > 2000 or sum(item.file_size for item in archivos) > MAX_UNCOMPRESSED_BYTES:
                raise ValidationError('El contenido descomprimido del Word es demasiado grande.')
            if any(item.flag_bits & 1 for item in archivos):
                raise ValidationError('No se admiten documentos cifrados.')
    except BadZipFile as exc:
        raise ValidationError('El archivo no es un DOCX válido.') from exc


class SubirWordForm(forms.Form):
    archivo = forms.FileField(label='Documento Word', widget=forms.ClearableFileInput(
        attrs={'accept': '.docx', 'class': 'form-control'},
    ))

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        if Path(archivo.name).suffix.lower() != '.docx':
            raise ValidationError('Seleccione un archivo .docx.')
        validar_word(archivo.read(MAX_DOCX_BYTES + 1))
        archivo.seek(0)
        return archivo
