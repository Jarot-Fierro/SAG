import csv
import io

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from .models import Funcionario


@override_settings(MIDDLEWARE=[
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
])
class FuncionarioTests(TestCase):
    data = {
        "rut": "12345678", "dv": "5", "nombre_funcionario": "Nombre original",
        "descripcion_planta": "Planta", "descripcion_calidad_juridica": "Titular",
        "genero": "O", "ley": "Ley", "numero_horas": "44",
        "descripcion_establecimiento": "Hospital", "transitorio": "N", "activo": "1",
        "correo": "persona@example.org",
    }

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username="admin", password="test-password")
        self.client.force_login(self.admin)
        self.list_url = reverse("formularios:funcionarios_list")
        self.import_url = reverse("formularios:funcionarios_import")

    def preview(self, *rows, excel=False):
        if excel:
            output = io.BytesIO()
            workbook = Workbook()
            workbook.active.append(list(self.data))
            for row in rows:
                workbook.active.append([row.get(key) for key in self.data])
            workbook.save(output)
            upload = SimpleUploadedFile("funcionarios.xlsx", output.getvalue())
        else:
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=self.data, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
            upload = SimpleUploadedFile("funcionarios.csv", output.getvalue().encode("utf-8-sig"))
        return self.client.post(self.import_url, {"action": "preview", "archivo": upload})

    def confirm(self, preview):
        return self.client.post(self.import_url, {"action": "confirm", "token": preview.context["token"]})

    def test_create_search_edit_and_permissions(self):
        create_url = reverse("formularios:funcionario_create")
        self.assertContains(self.client.get(create_url), "Guardar funcionario")
        self.assertRedirects(self.client.post(create_url, self.data | {"rut": "12.345.678"}), self.list_url)
        funcionario = Funcionario.objects.get()
        self.assertEqual(funcionario.rut, "12345678")
        self.assertContains(self.client.get(self.list_url), "funcionarios_datatable.js")
        result = self.client.post(self.list_url, {"action": "search", "search[value]": "12.345.678-5"}).json()
        self.assertEqual(result["data"][0]["nombre"], "Nombre original")
        edit_url = reverse("formularios:funcionario_edit", args=[funcionario.pk])
        self.assertRedirects(self.client.post(edit_url, self.data | {"nombre_funcionario": "Nuevo nombre"}), self.list_url)
        funcionario.refresh_from_db()
        self.assertEqual(funcionario.nombre_funcionario, "Nuevo nombre")
        self.client.force_login(get_user_model().objects.create_user(username="reader"))
        for url in (self.list_url, create_url, edit_url, self.import_url):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.list_url, {"action": "search"}).status_code, 403)

    def test_datatable_pagination_sorting_and_read_only_permissions(self):
        data = self.data | {"nombre_funcionario": "Alfa"}
        Funcionario.objects.create(**data)
        Funcionario.objects.create(**(data | {"rut": "11111111", "dv": "1", "nombre_funcionario": "Zeta"}))
        reader = get_user_model().objects.create_user(username="reader")
        reader.user_permissions.add(Permission.objects.get(
            content_type__app_label="formularios", codename="view_funcionario",
        ))
        self.client.force_login(reader)
        self.assertNotContains(self.client.get(self.list_url), "data-acciones")
        payload = self.client.post(self.list_url, {
            "action": "search", "draw": 3, "start": 1, "length": 1,
            "order[0][column]": 0, "order[0][dir]": "desc",
        }).json()
        self.assertEqual((payload["draw"], payload["recordsTotal"], payload["recordsFiltered"]), (3, 2, 2))
        self.assertEqual([row["nombre"] for row in payload["data"]], ["Alfa"])
        self.assertIsNone(payload["data"][0]["editar_url"])

    def test_excel_preview_then_create_update_and_reimport(self):
        funcionario = Funcionario.objects.create(**self.data)
        update = self.data | {"nombre_funcionario": "Actualizado", "correo": ""}
        new = self.data | {"rut": "11111111", "dv": "1", "nombre_funcionario": "Nuevo"}
        preview = self.preview(update, new, excel=True)
        self.assertEqual(preview.context["counts"], {"new": 1, "update": 1, "same": 0, "error": 0})
        self.assertEqual(Funcionario.objects.count(), 1)
        self.assertRedirects(self.confirm(preview), self.list_url)
        funcionario.refresh_from_db()
        self.assertEqual(funcionario.nombre_funcionario, "Actualizado")
        self.assertEqual(funcionario.correo, self.data["correo"])
        self.assertEqual(self.preview(update, new).context["counts"]["same"], 2)

    def test_invalid_and_duplicate_rows_block_a_batch(self):
        preview = self.preview(self.data, self.data | {"rut": "12.345.678"}, self.data | {"rut": "11111111", "dv": "9"})
        self.assertEqual(preview.context["counts"]["error"], 2)
        self.assertContains(preview, "RUT está repetido")
        self.assertNotContains(preview, "Confirmar carga")
        self.client.post(self.import_url, {"action": "confirm", "token": "incorrecto"})
        self.assertFalse(Funcionario.objects.exists())

    def test_confirmation_requires_new_review_if_a_record_changes(self):
        funcionario = Funcionario.objects.create(**self.data)
        preview = self.preview(self.data | {"nombre_funcionario": "Importado"})
        funcionario.nombre_funcionario = "Cambio posterior"
        funcionario.save()
        repeated_preview = self.confirm(preview)
        self.assertContains(repeated_preview, "Las fichas cambiaron")
        funcionario.refresh_from_db()
        self.assertEqual(funcionario.nombre_funcionario, "Cambio posterior")
        self.assertRedirects(self.confirm(repeated_preview), self.list_url)

    def test_template_downloads(self):
        url = reverse("formularios:funcionarios_template")
        csv_template = self.client.get(url)
        self.assertIn("rut;dv;nombre_funcionario", csv_template.content.decode("utf-8-sig"))
        xlsx_template = self.client.get(url, {"format": "xlsx"})
        workbook = load_workbook(io.BytesIO(xlsx_template.content))
        self.assertEqual(next(workbook.active.values)[:3], ("rut", "dv", "nombre_funcionario"))
        workbook.close()

    def test_import_guide_lists_real_establishment_ids_and_a_valid_example(self):
        from core.models import Establecimiento
        from .funcionarios import IMPORT_FIELDS, inspect_funcionarios
        establishment = Establecimiento.objects.create(id=73, nombre='Centro <Referencia> & Salud', alias='REF')
        response = self.client.get(self.import_url)
        self.assertContains(response, 'Así debe verse tu Excel')
        self.assertContains(response, 'IDs de establecimientos disponibles')
        self.assertContains(response, 'Centro &lt;Referencia&gt; &amp; Salud')
        columns = response.context['import_columns']
        self.assertEqual([column['name'] for column in columns], list(IMPORT_FIELDS))
        example = {column['name']: column['example'] for column in columns}
        self.assertEqual(example['establecimiento'], str(establishment.pk))
        self.assertEqual(response.context['import_establecimientos'], [
            {'id': establishment.pk, 'nombre': establishment.nombre, 'alias': establishment.alias},
        ])
        inspected = inspect_funcionarios([(2, example)])
        self.assertEqual(inspected[0]['status'], 'new', inspected[0].get('error'))
        self.assertFalse(Funcionario.objects.exists())

    def test_import_guide_shows_choices_and_optional_fields(self):
        response = self.client.get(self.import_url)
        columns = {column['name']: column for column in response.context['import_columns']}
        self.assertEqual([code for code, label in columns['genero']['choices']], ['M', 'F', 'O'])
        self.assertEqual([code for code, label in columns['transitorio']['choices']], ['S', 'N'])
        self.assertEqual([code for code, label in columns['activo']['choices']], ['1', '0'])
        self.assertTrue(columns['nombre_funcionario']['required'])
        self.assertFalse(columns['establecimiento']['required'])
        self.assertFalse(columns['activo']['required'])
        self.assertContains(response, 'No hay establecimientos registrados.')

    def test_import_guide_remains_visible_after_an_invalid_upload(self):
        response = self.client.post(self.import_url, {'action': 'preview'})
        self.assertContains(response, 'Selecciona un archivo')
        self.assertContains(response, 'Así debe verse tu Excel')
        self.assertContains(response, 'IDs de establecimientos disponibles')
