import csv
import io
import re
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .models import Funcionario
from .rut import _validate_rut


def normalizar_rut(rut):
    return re.sub(r"[.\s]", "", str(rut)).lstrip("0")


def funcionarios_por_rut(ruts, lock=False):
    queryset = Funcionario.objects.order_by("pk")
    candidates = set(ruts)
    legacy_ids = [
        pk for pk, rut in queryset.values_list("pk", "rut").iterator()
        if rut not in candidates and normalizar_rut(rut) in candidates
    ]
    queryset = queryset.filter(Q(rut__in=candidates) | Q(pk__in=legacy_ids))
    return queryset.select_for_update() if lock else queryset


class FuncionarioForm(forms.ModelForm):
    rut = forms.CharField(label="RUT", max_length=20, help_text="Cuerpo del RUT, sin dígito verificador.")
    activo = forms.TypedChoiceField(
        choices=[("1", "Sí"), ("0", "No")], coerce=lambda value: value == "1",
        initial="1", label="Activo",
    )

    class Meta:
        model = Funcionario
        fields = (
            "rut", "dv", "nombre_funcionario", "correo", "descripcion_planta",
            "descripcion_calidad_juridica", "genero", "descripcion_isapre", "descripcion",
            "ley", "numero_horas", "descripcion_establecimiento", "establecimiento",
            "fecha_nacimiento", "fecha_inicio_contrato", "fecha_termino_contrato",
            "fecha_alejamiento", "transitorio", "activo",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["activo"] = "1" if self.instance.activo else "0"
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            if isinstance(field, forms.DateField):
                field.input_formats = ("%Y-%m-%d", "%d/%m/%Y")
                field.widget = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date", "class": "form-control"})

    def clean_rut(self):
        rut = normalizar_rut(self.cleaned_data["rut"])
        if not re.fullmatch(r"[0-9]{1,12}", rut):
            raise ValidationError("Ingresa el cuerpo del RUT con números.")
        if not getattr(self, "importing", False) and funcionarios_por_rut([rut]).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Ya existe un funcionario con este RUT.")
        return rut

    def clean_dv(self):
        return self.cleaned_data["dv"].upper()

    def clean(self):
        cleaned = super().clean()
        rut, dv = cleaned.get("rut"), cleaned.get("dv")
        if rut and dv and not _validate_rut(f"{rut}-{dv}"):
            self.add_error("dv", "El dígito verificador no corresponde al RUT.")
        return cleaned


IMPORT_FIELDS = FuncionarioForm.Meta.fields
MODEL_ATTRIBUTES = [Funcionario._meta.get_field(name).attname for name in IMPORT_FIELDS]
MAX_ROWS = 2000
MAX_FILE_BYTES = 2 * 1024 * 1024


def funcionario_import_guide():
    """Describe the actual import form, including current establishment IDs."""
    form = FuncionarioForm()
    establecimientos = list(form.fields['establecimiento'].queryset.order_by('nombre', 'pk')
                            .values('id', 'nombre', 'alias'))
    first = establecimientos[0] if establecimientos else None
    examples = {
        'rut': '12345678', 'dv': '5', 'nombre_funcionario': 'Persona de ejemplo',
        'correo': 'persona@example.org', 'descripcion_planta': 'Profesionales',
        'descripcion_calidad_juridica': 'Titular', 'genero': 'O',
        'descripcion_isapre': 'Fonasa', 'descripcion': 'Ejemplo de carga',
        'ley': '18.834', 'numero_horas': '44',
        'descripcion_establecimiento': first['nombre'] if first else 'Hospital de ejemplo',
        'establecimiento': str(first['id']) if first else '',
        'fecha_nacimiento': '1990-05-20', 'fecha_inicio_contrato': '2026-01-15',
        'fecha_termino_contrato': '', 'fecha_alejamiento': '',
        'transitorio': 'N', 'activo': '1',
    }
    columns = []
    for name in IMPORT_FIELDS:
        field = form.fields[name]
        choices = []
        if name == 'establecimiento':
            description = 'ID numérico de un establecimiento de la tabla de referencia. No escribas su nombre en esta columna.'
        elif isinstance(field, forms.ChoiceField):
            choices = [(str(value), label) for value, label in field.choices if str(value)]
            description = 'Usa uno de los códigos indicados.'
        elif isinstance(field, forms.DateField):
            description = 'Fecha AAAA-MM-DD o DD/MM/AAAA. En Excel también puedes usar una celda de fecha.'
        elif name == 'rut':
            description = 'Cuerpo del RUT, sin guion ni dígito verificador. Se recomienda formato de celda Texto.'
        elif name == 'dv':
            description = 'Dígito verificador válido para el RUT: 0 a 9 o K.'
        elif name == 'correo':
            description = 'Dirección de correo válida. Aunque es opcional en la carga, se necesita para validar identidad y recibir tokens.'
        elif isinstance(field, forms.IntegerField):
            description = 'Número entero.'
        else:
            description = 'Texto libre; no corresponde a un ID.'
        if name == 'activo':
            description = 'Por defecto 1 en registros nuevos. También acepta true/false, sí/no o si/no.'
        columns.append({
            'name': name, 'label': field.label,
            'required': field.required and name != 'activo',
            'example': examples[name], 'description': description, 'choices': choices,
            'max_length': getattr(field, 'max_length', None),
        })
    return {'import_columns': columns, 'import_establecimientos': establecimientos}


def _cell_text(value):
    if isinstance(value, datetime):
        value = value.date()
    return "" if value is None else str(value).strip()


def _read_rows(source, csv_file=False):
    reader = iter(source)
    headers = [_cell_text(value).lower() for value in next(reader, ())]
    while headers and not headers[-1]:
        headers.pop()
    if len(headers) != len(set(headers)) or set(headers) - set(IMPORT_FIELDS) or "rut" not in headers:
        raise ValidationError("Usa los encabezados de la plantilla e incluye la columna rut.")

    rows = []
    for index, values in enumerate(reader, start=2):
        line = source.line_num if csv_file else index
        if index > MAX_ROWS + 1:
            raise ValidationError(f"El archivo admite hasta {MAX_ROWS} filas de datos.")
        values = [_cell_text(value) for value in values]
        if not any(values):
            continue
        if any(values[len(headers):]):
            raise ValidationError(f"La fila {line} contiene datos en columnas sin encabezado.")
        rows.append((line, dict(zip(headers, values))))
    if not rows:
        raise ValidationError("El archivo no contiene filas de datos.")
    return rows


def read_funcionarios(upload):
    if not upload or upload.size > MAX_FILE_BYTES:
        raise ValidationError("Selecciona un archivo de hasta 2 MB.")
    extension = Path(upload.name).suffix.lower()
    try:
        if extension == ".csv":
            content = upload.read().decode("utf-8-sig")
            header = content.split("\n", 1)[0]
            delimiter = ";" if ";" in header else ","
            return _read_rows(csv.reader(io.StringIO(content, newline=""), delimiter=delimiter, strict=True), True)
        if extension == ".xlsx":
            with ZipFile(upload) as archive:
                if sum(entry.file_size for entry in archive.infolist()) > 20 * 1024 * 1024:
                    raise ValidationError("El contenido del archivo Excel supera el límite de 20 MB.")
            upload.seek(0)
            workbook = load_workbook(upload, read_only=True, keep_links=False)
            try:
                if not workbook.worksheets:
                    raise ValidationError("El archivo Excel debe contener una hoja de datos.")
                sheet = workbook.worksheets[0]
                sheet.reset_dimensions()
                return _read_rows(sheet.values)
            finally:
                workbook.close()
    except (ValueError, OSError, BadZipFile, KeyError, ParseError, InvalidFileException, csv.Error) as exc:
        raise ValidationError("No se pudo leer el archivo. Usa Excel .xlsx o CSV codificado en UTF-8.") from exc
    raise ValidationError("Selecciona un archivo .xlsx o .csv.")


def inspect_funcionarios(rows, lock=False):
    ruts = [normalizar_rut(data.get("rut", "")) for _, data in rows]
    existing = {}
    for funcionario in funcionarios_por_rut(ruts, lock=lock):
        existing.setdefault(normalizar_rut(funcionario.rut), []).append(funcionario)

    result = []
    seen = set()
    for (line, source), rut in zip(rows, ruts):
        row = {"line": line, "rut": rut, "name": source.get("nombre_funcionario"), "status": "error"}
        result.append(row)
        matches = existing.get(rut, [])
        if rut and rut in seen:
            row["error"] = "El RUT está repetido en el archivo."
            continue
        seen.add(rut)
        if len(matches) > 1:
            row["error"] = "Hay varias fichas con este RUT. Revisa los registros existentes."
            continue
        instance = matches[0] if matches else None
        initial = FuncionarioForm(instance=instance).initial if instance else {"activo": "1"}
        data = dict(initial)
        for name, value in source.items():
            if value or name == "rut" or FuncionarioForm.base_fields[name].required and name != "activo":
                data[name] = value
        if isinstance(data.get("activo"), str):
            data["activo"] = {"true": "1", "false": "0", "sí": "1", "si": "1", "no": "0"}.get(
                data["activo"].lower(), data["activo"],
            )
        for name in ("genero", "transitorio"):
            if name in data:
                data[name] = data[name].upper()
        version = [instance.pk, instance.ultima_actualizacion.isoformat()] if instance else None
        before = [getattr(instance, attr) for attr in MODEL_ATTRIBUTES] if instance else None
        form = FuncionarioForm(data, instance=instance)
        form.importing = True
        if not form.is_valid():
            row["error"] = " ".join(f"{form.fields[key].label if key in form.fields else 'Fila'}: {', '.join(errors)}"
                                    for key, errors in form.errors.items())
            continue
        after = [getattr(form.instance, attr) for attr in MODEL_ATTRIBUTES]
        status = "new" if instance is None else "update" if before != after else "same"
        row.update(name=form.cleaned_data["nombre_funcionario"], status=status, version=version, form=form)
    return result
