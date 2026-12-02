import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Establecimiento
from .models import ArchivoConvenioAPS, CrearConvenioAPS, TipoConvenioAPS, TipoEstablecimiento, UnidadOperativa


class ConveniosViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro = Establecimiento.objects.create(nombre='Centro A', alias='A')
        cls.otro = Establecimiento.objects.create(nombre='Centro B', alias='B')
        cls.user = get_user_model().objects.create_user(username='aps', establecimiento=cls.centro)
        cls.sin_centro = get_user_model().objects.create_user(username='sincentro')
        cls.tipo = TipoEstablecimiento.objects.create(nombre='Hospital', establecimiento=cls.centro)
        cls.unidad = UnidadOperativa.objects.create(nombre='Unidad A', tipo_establecimiento=cls.tipo, establecimiento=cls.centro)
        cls.tipo_convenio = TipoConvenioAPS.objects.create(nombre='APS', establecimiento=cls.centro)
        cls.ajeno = TipoConvenioAPS.objects.create(nombre='Otro', establecimiento=cls.otro)

    def setUp(self):
        self.client.force_login(self.user)
        media = tempfile.TemporaryDirectory(prefix='aps_views_')
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def test_listados_formularios_y_datatables(self):
        for resource in ('tipo_convenio', 'tipo_establecimiento', 'unidad_operativa', 'archivo', 'convenio'):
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
        return {'tipo_establecimiento': self.tipo.pk, 'unidad_operativa': self.unidad.pk,
                'tipo_convenio': self.tipo_convenio.pk, 'nombre_contacto': 'Contacto',
                'correo_electronico': 'contacto@example.com', 'numero_telefono': '+56912345678'}

    def test_carga_multiple_edicion_y_descarga(self):
        data = self.convenio_data()
        files = [SimpleUploadedFile('uno.pdf', b'PDF'), SimpleUploadedFile('dos.xlsx', b'Excel')]
        response = self.client.post(reverse('convenios_aps:convenio_create'), {**data, 'adjuntos': files})
        self.assertEqual(response.status_code, 302)
        convenio = CrearConvenioAPS.objects.get()
        self.assertEqual(convenio.archivos.count(), 2)
        archivo = convenio.archivos.first()
        self.assertEqual(archivo.establecimiento, self.centro)
        url = reverse('convenios_aps:convenio_update', args=[convenio.pk])
        response = self.client.get(url)
        self.assertContains(response, 'data-unidades-operativas')
        self.assertContains(response, 'convenio_form.js')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(convenio.archivos.count(), 2)
        response = self.client.get(reverse('convenios_aps:archivo_download', args=[archivo.pk]))
        self.assertEqual(response.status_code, 200)
        response.close()
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.get(reverse('convenios_aps:archivo_download', args=[archivo.pk])).status_code, 404)

    def test_archivo_invalido_no_crea_convenio(self):
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **self.convenio_data(),
            'adjuntos': [SimpleUploadedFile('ok.pdf', b'PDF'), SimpleUploadedFile('mal.exe', b'EXE')],
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('adjuntos', response.context['form'].errors)
        self.assertFalse(CrearConvenioAPS.objects.exists())
        self.assertFalse(ArchivoConvenioAPS.objects.exists())

    def test_requiere_autenticacion(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('convenios_aps:convenio_list')).status_code, 302)
