import tempfile
import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Establecimiento
from .models import ArchivoConvenioAPS, CrearConvenioAPS, TipoConvenioAPS, TipoEstablecimiento


class ConveniosViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro = Establecimiento.objects.create(nombre='Centro A', alias='A')
        cls.otro = Establecimiento.objects.create(nombre='Centro B', alias='B')
        cls.user = get_user_model().objects.create_user(username='aps', establecimiento=cls.centro)
        cls.sin_centro = get_user_model().objects.create_user(username='sincentro')
        cls.tipo = TipoEstablecimiento.objects.create(nombre='Hospital', establecimiento=cls.centro)
        cls.tipo_convenio = TipoConvenioAPS.objects.create(nombre='APS', establecimiento=cls.centro)
        cls.tipo.tipos_convenio.add(cls.tipo_convenio)
        cls.ajeno = TipoConvenioAPS.objects.create(nombre='Otro', establecimiento=cls.otro)

    def setUp(self):
        self.client.force_login(self.user)
        media = tempfile.TemporaryDirectory(prefix='aps_views_')
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def test_listados_formularios_y_datatables(self):
        for resource in ('tipo_convenio', 'tipo_establecimiento', 'archivo', 'convenio'):
            with self.subTest(resource=resource):
                url = reverse(f'convenios_aps:{resource}_list')
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'id="{resource}Table"')
                response = self.client.post(url, {'action': 'search', 'draw': '3', 'length': '10'})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['draw'], 3)
                response = self.client.get(reverse(f'convenios_aps:{resource}_create'))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'multipart/form-data')

    def test_busqueda_y_aislamiento(self):
        url = reverse('convenios_aps:tipo_convenio_list')
        data = self.client.post(url, {'action': 'search'}).json()
        self.assertEqual(data['recordsTotal'], 1)
        self.assertEqual(data['data'][0]['nombre'], 'APS')
        data = self.client.post(url, {'action': 'search', 'search[value]': 'ausente'}).json()
        self.assertEqual(data['recordsFiltered'], 0)
        self.assertEqual(self.client.post(url).status_code, 400)
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.post(url, {'action': 'search'}).json()['recordsTotal'], 0)

    def test_crear_editar_y_desactivar(self):
        response = self.client.post(reverse('convenios_aps:tipo_convenio_create'), {'nombre': 'Nuevo'})
        self.assertEqual(response.status_code, 302)
        obj = TipoConvenioAPS.objects.get(nombre='Nuevo')
        self.assertEqual(obj.created_by, self.user)
        self.assertEqual(obj.establecimiento, self.centro)
        response = self.client.post(reverse('convenios_aps:tipo_convenio_update', args=[obj.pk]), {'nombre': 'Editado'})
        self.assertEqual(response.status_code, 302)
        obj.refresh_from_db()
        self.assertEqual(obj.nombre, 'Editado')
        url = reverse('convenios_aps:tipo_convenio_deactivate', args=[obj.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertTrue(self.client.post(url).json()['success'])
        obj.refresh_from_db()
        self.assertFalse(obj.is_active)
        self.assertEqual(self.client.post(reverse('convenios_aps:tipo_convenio_deactivate', args=[self.ajeno.pk])).status_code, 404)

    def convenio_data(self):
        return {'anexos-TOTAL_FORMS': '1', 'anexos-INITIAL_FORMS': '0',
                'tipo_establecimiento': self.tipo.pk,
                'tipo_convenio': self.tipo_convenio.pk, 'nombre_contacto': 'Contacto',
                'correo_electronico': 'contacto@example.com', 'numero_telefono': '+56912345678'}

    def test_carga_multiple_edicion_y_descarga(self):
        data = self.convenio_data()
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **data, 'anexos-TOTAL_FORMS': '2',
            'anexos-0-archivo': SimpleUploadedFile('uno.pdf', b'PDF'),
            'anexos-1-archivo': SimpleUploadedFile('dos.xlsx', b'Excel'),
        })
        self.assertEqual(response.status_code, 302)
        convenio = CrearConvenioAPS.objects.get()
        self.assertEqual(convenio.archivos.count(), 2)
        archivo = convenio.archivos.first()
        self.assertEqual(archivo.establecimiento, self.centro)
        url = reverse('convenios_aps:convenio_update', args=[convenio.pk])
        response = self.client.get(url)
        self.assertContains(response, 'data-dependent-options')
        self.assertContains(response, 'convenio_form.js')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(convenio.archivos.count(), 2)
        response = self.client.post(url, {
            **data, 'anexos-0-archivo': SimpleUploadedFile('nuevo.docx', b'Word'),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(convenio.archivos.count(), 3)
        response = self.client.get(reverse('convenios_aps:archivo_download', args=[archivo.pk]))
        self.assertEqual(response.status_code, 200)
        response.close()
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.get(reverse('convenios_aps:archivo_download', args=[archivo.pk])).status_code, 404)

    def test_archivo_invalido_no_crea_convenio(self):
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **self.convenio_data(),
            'anexos-TOTAL_FORMS': '2',
            'anexos-0-archivo': SimpleUploadedFile('ok.pdf', b'PDF'),
            'anexos-1-archivo': SimpleUploadedFile('mal.exe', b'EXE'),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('archivo', response.context['anexos_formset'].forms[1].errors)
        self.assertFalse(CrearConvenioAPS.objects.exists())
        self.assertFalse(ArchivoConvenioAPS.objects.exists())

    def test_anexos_quitados_y_filas_vacias_no_se_guardan(self):
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **self.convenio_data(), 'anexos-TOTAL_FORMS': '3',
            'anexos-0-archivo': SimpleUploadedFile('omitido.exe', b'EXE'),
            'anexos-0-DELETE': 'on',
            'anexos-2-archivo': SimpleUploadedFile('valido.csv', b'a,b'),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CrearConvenioAPS.objects.get().archivos.count(), 1)

    def test_formset_sin_management_form_no_guarda(self):
        data = self.convenio_data()
        del data['anexos-TOTAL_FORMS']
        response = self.client.post(reverse('convenios_aps:convenio_create'), data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['anexos_formset'].non_form_errors())
        self.assertFalse(CrearConvenioAPS.objects.exists())

    def test_requiere_autenticacion(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('convenios_aps:convenio_list')).status_code, 302)

    def test_select_directo_por_tipo_y_ambito(self):
        aps = TipoConvenioAPS.objects.create(nombre='Convenio APS', establecimiento=self.centro)
        destinatario = TipoEstablecimiento.objects.create(nombre='Municipalidad A', establecimiento=self.centro)
        destinatario.tipos_convenio.add(aps)
        ajeno = TipoEstablecimiento.objects.create(nombre='Ajeno', establecimiento=self.otro)
        ajeno.tipos_convenio.add(aps)
        response = self.client.get(reverse('convenios_aps:convenio_create'))
        form = response.context['form']
        self.assertEqual(list(form.fields)[:2], ['tipo_convenio', 'tipo_establecimiento'])
        self.assertNotIn('disabled', form.fields['tipo_convenio'].widget.attrs)
        self.assertTrue(form.fields['tipo_establecimiento'].widget.attrs['disabled'])
        self.assertFalse(form.fields['tipo_establecimiento'].disabled)
        options = json.loads(form.fields['tipo_establecimiento'].widget.attrs['data-dependent-options'])
        destinos = {row['id']: row['parents'] for row in options}
        self.assertEqual(destinos[self.tipo.pk], [self.tipo_convenio.pk])
        self.assertEqual(destinos[destinatario.pk], [aps.pk])
        self.assertNotIn(ajeno.pk, destinos)
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **self.convenio_data(), 'tipo_convenio': aps.pk, 'tipo_establecimiento': destinatario.pk,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CrearConvenioAPS.objects.get().tipo_establecimiento, destinatario)

    def test_mantenedor_relaciona_destinatario_con_tipos(self):
        response = self.client.post(reverse('convenios_aps:tipo_establecimiento_create'), {
            'nombre': 'Hospital nuevo', 'tipos_convenio': [self.tipo_convenio.pk],
        })
        self.assertEqual(response.status_code, 302)
        destino = TipoEstablecimiento.objects.get(nombre='Hospital nuevo')
        self.assertEqual(list(destino.tipos_convenio.all()), [self.tipo_convenio])
