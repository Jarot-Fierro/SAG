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

    @override_settings(ONLYOFFICE_BROWSER_SECRET='secret-editor-de-prueba-de-32-bytes',
                       ONLYOFFICE_OUTBOX_SECRET='secret-outbox-de-prueba-de-32-bytes')
    def test_word_se_vincula_desde_el_formulario_de_convenio(self):
        from django.contrib.auth.models import Group
        from edicion_documental.tests.test_importacion import word_prueba

        crear = reverse('convenios_aps:convenio_create')
        subir = reverse('convenios_aps:word_subir')
        self.assertEqual(self.client.post(subir, {'archivo': word_prueba()}).status_code, 403)
        grupo = Group.objects.get(name='Editores documentales')
        self.user.groups.add(grupo)
        self.assertContains(self.client.get(crear), 'Abrir Word')
        response = self.client.post(subir, {'archivo': word_prueba()})
        self.assertEqual(response.status_code, 200)
        word = response.json()
        self.assertEqual(word['config']['editorConfig']['lang'], 'es')
        self.assertNotContains(self.client.get(reverse('word_piloto:lista')), 'documento.docx')
        error = self.client.post(crear, {**self.convenio_data(), 'word': word['id'], 'nombre_contacto': ''})
        self.assertEqual(error.context['word_inicial']['id'], word['id'])
        self.assertEqual(self.client.post(crear, {**self.convenio_data(), 'word': word['id']}).status_code, 302)
        convenio = CrearConvenioAPS.objects.get()
        self.assertEqual(convenio.word_id, word['id'])
        editar = reverse('convenios_aps:convenio_update', args=[convenio.pk])
        self.assertContains(self.client.get(editar), 'aps-word-inicial')
        self.assertEqual(self.client.post(crear, {**self.convenio_data(), 'word': word['id']}).status_code, 200)
        ajeno = get_user_model().objects.create_user(username='otro-editor', establecimiento=self.otro)
        ajeno.groups.add(grupo)
        self.client.force_login(ajeno)
        self.assertEqual(self.client.get(word['estado']).status_code, 404)


    def test_adjunta_pdf_con_nombre_largo_y_puntos_a_dos_convenios(self):
        nombre = '1.01 - Fundamentos de Seguridad de la Información y Ciberseguridad.pdf'
        crear = reverse('convenios_aps:convenio_create')
        for _ in range(2):
            respuesta = self.client.post(crear, {
                **self.convenio_data(),
                'anexos-0-archivo': SimpleUploadedFile(nombre, b'%PDF-1.7'),
            })
            self.assertEqual(respuesta.status_code, 302)

        nombres = list(ArchivoConvenioAPS.objects.values_list('archivo', flat=True))
        self.assertEqual(len(set(nombres)), 2)
        self.assertTrue(all(ruta.endswith('.pdf') and len(ruta) > 100 for ruta in nombres))
        self.assertEqual(CrearConvenioAPS.objects.filter(archivos__isnull=False).count(), 2)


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
        data['revision'] = str(convenio.history.latest().history_id)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(convenio.archivos.count(), 2)
        data['revision'] = str(convenio.history.latest().history_id)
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

    def crear_borrador(self, html='<p>Primera versión</p>'):
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **self.convenio_data(), 'documento_principal': html,
        })
        self.assertEqual(response.status_code, 302)
        return CrearConvenioAPS.objects.get()

    def test_documento_guardar_reabrir_historial_y_restaurar(self):
        convenio = self.crear_borrador('<p>Primera versión</p><script>alert(1)</script>')
        primera = convenio.history.latest()
        self.assertNotIn('<script', convenio.documento_principal)
        url = reverse('convenios_aps:convenio_update', args=[convenio.pk])
        response = self.client.get(url)
        self.assertContains(response, 'Primera versión')
        self.assertContains(response, 'name="documento_principal"')
        response = self.client.post(url, {
            **self.convenio_data(), 'revision': primera.history_id,
            'nombre_contacto': 'Contacto nuevo', 'documento_principal': '<p>Segunda versión</p>',
        })
        self.assertEqual(response.status_code, 302)
        convenio.refresh_from_db()
        segunda = convenio.history.latest()
        self.assertEqual(segunda.history_user, self.user)
        self.assertEqual(convenio.history.count(), 2)
        historial = reverse('convenios_aps:documento_historial', args=[convenio.pk])
        self.assertContains(self.client.get(historial), 'Segunda versión')
        restaurar = reverse('convenios_aps:documento_restaurar', args=[convenio.pk, primera.history_id])
        self.assertEqual(self.client.get(restaurar).status_code, 405)
        response = self.client.post(restaurar, {'revision': segunda.history_id})
        self.assertEqual(response.status_code, 302)
        convenio.refresh_from_db()
        self.assertEqual(convenio.documento_principal, '<p>Primera versión</p>')
        self.assertEqual(convenio.nombre_contacto, 'Contacto nuevo')
        self.assertEqual(convenio.history.count(), 3)
        self.assertEqual(self.client.post(restaurar, {'revision': segunda.history_id}).status_code, 409)

    def test_conflicto_no_sobrescribe_contenido(self):
        convenio = self.crear_borrador()
        anterior = convenio.history.latest().history_id
        convenio.documento_principal = '<p>Edición de otra persona</p>'
        convenio.save()
        response = self.client.post(reverse('convenios_aps:convenio_update', args=[convenio.pk]), {
            **self.convenio_data(), 'revision': anterior, 'documento_principal': '<p>Mi edición</p>',
        })
        self.assertContains(response, 'El convenio cambió')
        self.assertContains(response, 'Mi edición')
        convenio.refresh_from_db()
        self.assertEqual(convenio.documento_principal, '<p>Edición de otra persona</p>')
        self.assertEqual(convenio.history.count(), 2)

    def test_documento_exige_datos_obligatorios(self):
        data = self.convenio_data()
        del data['nombre_contacto']
        response = self.client.post(reverse('convenios_aps:convenio_create'), {
            **data, 'documento_principal': '<p>Contenido sin contacto</p>',
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('nombre_contacto', response.context['form'].errors)
        self.assertFalse(CrearConvenioAPS.objects.exists())

    def test_importar_no_persiste_y_respeta_acceso(self):
        from edicion_documental.tests.test_importacion import word_prueba
        url = reverse('convenios_aps:documento_importar')
        response = self.client.post(url, {'archivo': word_prueba()})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Contenido importado', response.json()['html'])
        self.assertFalse(CrearConvenioAPS.objects.exists())
        self.assertFalse(ArchivoConvenioAPS.objects.exists())
        self.assertEqual(self.client.post(url, {'archivo': SimpleUploadedFile('mal.docx', b'mal')}).status_code, 400)
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.post(url, {'archivo': word_prueba()}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 302)

    def test_descargar_html_adjunto_conserva_conversion_y_no_persiste(self):
        from edicion_documental.servicios import importar_docx
        from edicion_documental.tests.test_importacion import word_con_imagen_y_tab
        esperado = importar_docx(word_con_imagen_y_tab()).html
        url = reverse('convenios_aps:documento_descargar_html')
        response = self.client.post(url, {'archivo': word_con_imagen_y_tab()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/html; charset=utf-8')
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertIn('imagen_conversion.html', response['Content-Disposition'])
        self.assertIn('no-store', response['Cache-Control'])
        cuerpo = response.content.decode('utf-8').split('<body>\n', 1)[1].split('\n</body>', 1)[0]
        self.assertEqual(cuerpo, esperado)
        self.assertFalse(CrearConvenioAPS.objects.exists())
        self.assertFalse(CrearConvenioAPS.history.exists())
        pagina = self.client.get(reverse('convenios_aps:convenio_create'))
        self.assertNotContains(pagina, 'data-download-url="' + url + '"')
        self.assertNotContains(pagina, 'importador.js?v=html-adjunto-2')

    def test_descargar_html_valida_archivo_acceso_y_csrf(self):
        from django.test import Client
        url = reverse('convenios_aps:documento_descargar_html')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        self.assertEqual(self.client.post(url, {'archivo': SimpleUploadedFile('mal.docx', b'mal')}).status_code, 400)
        protegido = Client(enforce_csrf_checks=True)
        protegido.force_login(self.user)
        self.assertEqual(protegido.post(url).status_code, 403)
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 302)

    def test_historial_y_restauracion_aislados_por_establecimiento(self):
        convenio = self.crear_borrador()
        revision = convenio.history.latest().history_id
        otra_user = get_user_model().objects.create_user(username='otro', establecimiento=self.otro)
        self.client.force_login(otra_user)
        self.assertEqual(self.client.get(reverse('convenios_aps:documento_historial', args=[convenio.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('convenios_aps:documento_restaurar', args=[convenio.pk, revision]), {'revision': revision}).status_code, 404)

    def test_importacion_y_restauracion_exigen_csrf(self):
        from django.test import Client
        convenio = self.crear_borrador()
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.user)
        self.assertEqual(cliente.post(reverse('convenios_aps:documento_importar')).status_code, 403)
        self.assertEqual(cliente.post(reverse('convenios_aps:documento_restaurar', args=[convenio.pk, convenio.history.latest().history_id])).status_code, 403)

    def test_descargar_pdf_usa_contenido_guardado_sin_modificar_historial(self):
        from io import BytesIO
        from pypdf import PdfReader
        convenio = self.crear_borrador('<h1>Acuerdo vigente</h1><p>Versión guardada con atención y gestión.</p><table><tr><td>Compromiso aprobado</td></tr></table>')
        historial = convenio.history.count()
        actualizado = convenio.updated_at
        url = reverse('convenios_aps:documento_pdf', args=[convenio.pk])
        self.assertContains(self.client.get(reverse('convenios_aps:convenio_update', args=[convenio.pk])), url)
        response = self.client.get(url, {'documento_principal': '<p>Contenido sin guardar</p>'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['Content-Disposition'], f'attachment; filename="convenio_{convenio.pk}.pdf"')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertTrue(response.content.startswith(b'%PDF-'))
        texto = '\n'.join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)
        self.assertIn('Acuerdo vigente', texto)
        self.assertIn('atención y gestión', texto)
        self.assertIn('Compromiso aprobado', texto)
        self.assertNotIn('Contenido sin guardar', texto)
        convenio.refresh_from_db()
        self.assertEqual(convenio.updated_at, actualizado)
        self.assertEqual(convenio.history.count(), historial)
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_pdf_restringe_acceso_y_registros_inactivos(self):
        convenio = self.crear_borrador()
        url = reverse('convenios_aps:documento_pdf', args=[convenio.pk])
        for user in [self.sin_centro, get_user_model().objects.create_user(username='pdf_otro', establecimiento=self.otro)]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        convenio.is_active = False
        convenio.save()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_imagen_y_tabulaciones_sobreviven_guardado_historial_y_pdf(self):
        from io import BytesIO
        from pypdf import PdfReader
        from edicion_documental.tests.test_importacion import word_con_imagen_y_tab
        resultado = self.client.post(reverse('convenios_aps:documento_importar'), {'archivo': word_con_imagen_y_tab()})
        self.assertEqual(resultado.status_code, 200)
        html = resultado.json()['html']
        convenio = self.crear_borrador(html)
        primera = convenio.history.latest()
        self.assertEqual(convenio.documento_principal, html)
        url = reverse('convenios_aps:convenio_update', args=[convenio.pk])
        self.assertContains(self.client.get(url), 'data:image/png;base64,')
        response = self.client.post(url, {**self.convenio_data(), 'revision': primera.history_id,
                                         'documento_principal': html + '<p>Cambio posterior</p>'})
        self.assertEqual(response.status_code, 302)
        convenio.refresh_from_db()
        restaurar = reverse('convenios_aps:documento_restaurar', args=[convenio.pk, primera.history_id])
        self.assertEqual(self.client.post(restaurar, {'revision': convenio.history.latest().history_id}).status_code, 302)
        convenio.refresh_from_db()
        self.assertEqual(convenio.documento_principal, html)
        self.assertEqual(convenio.history.count(), 3)
        historial = self.client.get(reverse('convenios_aps:documento_historial', args=[convenio.pk]))
        self.assertContains(historial, '[imagen embebida]')
        self.assertNotContains(historial, 'data:image/png;base64,')
        pdf = self.client.get(reverse('convenios_aps:documento_pdf', args=[convenio.pk]))
        self.assertEqual(pdf.status_code, 200)
        reader = PdfReader(BytesIO(pdf.content))
        self.assertGreater(len(reader.pages[0].images), 0)
        self.assertIn('Texto', reader.pages[0].extract_text())

    def test_preview_pdf_antes_de_crear_no_exige_datos_ni_persiste(self):
        from io import BytesIO
        from pypdf import PdfReader
        from edicion_documental.servicios import importar_docx
        from edicion_documental.tests.test_importacion import word_con_imagen_y_tab
        formulario = self.client.get(reverse('convenios_aps:convenio_create'))
        self.assertNotContains(formulario, 'data-documental-preview')
        self.assertNotContains(formulario, 'Vista previa PDF')
        self.assertNotContains(formulario, 'preview_pdf.js')
        html = importar_docx(word_con_imagen_y_tab()).html
        response = self.client.post(reverse('convenios_aps:documento_previsualizar_pdf'), {'contenido': html})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('no-store', response['Cache-Control'])
        reader = PdfReader(BytesIO(response.content))
        self.assertIn('Texto', reader.pages[0].extract_text())
        self.assertGreater(len(reader.pages[0].images), 0)
        self.assertFalse(CrearConvenioAPS.objects.exists())
        self.assertFalse(CrearConvenioAPS.history.exists())
        self.assertFalse(ArchivoConvenioAPS.objects.exists())

    def test_preview_muestra_cambios_sin_modificar_convenio_ni_historial(self):
        from io import BytesIO
        from pypdf import PdfReader
        convenio = self.crear_borrador('<p>Contenido guardado</p>')
        historial = convenio.history.count()
        actualizado = convenio.updated_at
        url = reverse('convenios_aps:documento_previsualizar_pdf')
        response = self.client.post(url, {'contenido': '<p>Cambio pendiente</p><script>Contenido peligroso</script>', 'registro_id': convenio.pk})
        self.assertEqual(response.status_code, 200)
        texto = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
        self.assertIn('Cambio pendiente', texto)
        self.assertNotIn('Contenido guardado', texto)
        self.assertNotIn('Contenido peligroso', texto)
        convenio.refresh_from_db()
        self.assertEqual(convenio.documento_principal, '<p>Contenido guardado</p>')
        self.assertEqual(convenio.updated_at, actualizado)
        self.assertEqual(convenio.history.count(), historial)
        descarga = self.client.get(reverse('convenios_aps:documento_pdf', args=[convenio.pk]))
        self.assertIn('Contenido guardado', PdfReader(BytesIO(descarga.content)).pages[0].extract_text())

    def test_preview_pdf_permisos_validacion_y_csrf(self):
        from django.test import Client
        convenio = self.crear_borrador()
        url = reverse('convenios_aps:documento_previsualizar_pdf')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        self.assertEqual(self.client.post(url, {'contenido': '<p>Texto</p>', 'registro_id': 'invalido'}).status_code, 400)
        protegido = Client(enforce_csrf_checks=True)
        protegido.force_login(self.user)
        self.assertEqual(protegido.post(url, {'contenido': '<p>Texto</p>'}).status_code, 403)
        otro = get_user_model().objects.create_user(username='preview_otro', establecimiento=self.otro)
        self.client.force_login(otro)
        self.assertEqual(self.client.post(url, {'contenido': '<p>Texto</p>', 'registro_id': convenio.pk}).status_code, 404)
        self.client.force_login(self.sin_centro)
        self.assertEqual(self.client.post(url, {'contenido': '<p>Texto</p>'}).status_code, 403)
        self.client.force_login(self.user)
        convenio.is_active = False
        convenio.save()
        self.assertEqual(self.client.post(url, {'contenido': '<p>Texto</p>', 'registro_id': convenio.pk}).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(url, {'contenido': '<p>Texto</p>'}).status_code, 302)
