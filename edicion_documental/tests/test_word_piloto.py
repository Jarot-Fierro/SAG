from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import jwt
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from edicion_documental.models import WordPiloto
from edicion_documental.vistas_word import GRUPO_EDITORES

from .test_importacion import word_prueba

CLAVE_PRUEBA = 'firma-de-prueba-exclusiva-del-entorno-de-tests'


@override_settings(
    ONLYOFFICE_BROWSER_SECRET=CLAVE_PRUEBA,
    ONLYOFFICE_OUTBOX_SECRET=CLAVE_PRUEBA,
    ONLYOFFICE_SAG_URL='http://localhost:8001',
)
class WordPilotoTests(TestCase):
    def test_flujo_word_y_permisos(self):
        usuario = get_user_model().objects.create_user(username='editor')
        self.client.force_login(usuario)
        lista = reverse('word_piloto:lista')
        self.assertEqual(self.client.post(lista, {'archivo': word_prueba()}).status_code, 403)
        usuario.groups.add(Group.objects.get(name=GRUPO_EDITORES))

        archivo = word_prueba()
        original = archivo.read()
        archivo.seek(0)
        respuesta = self.client.post(lista, {'archivo': archivo})
        word = WordPiloto.objects.get()
        self.assertRedirects(respuesta, reverse('word_piloto:editor', args=[word.pk]))
        config = self.client.get(respuesta.url).context['config']
        self.assertEqual(config['editorConfig']['lang'], 'es')
        self.assertEqual(jwt.decode(config['token'], CLAVE_PRUEBA, algorithms=['HS256'])['document'],
                         config['document'])

        fuente = reverse('word_piloto:fuente', args=[word.pk, word.clave_editor])
        self.assertEqual(self.client.get(fuente).status_code, 403)
        token = self.firmar('download', {'url': config['document']['url']})
        self.assertEqual(b''.join(self.client.get(fuente, headers=token).streaming_content), original)

        callback = reverse('word_piloto:callback', args=[word.pk])
        self.assertEqual(self.client.post(callback).status_code, 403)
        datos = {'key': word.clave_editor.hex, 'status': 2, 'url': 'http://localhost/cache/files/demo.docx'}
        token = self.firmar('callback', datos)
        buffer = BytesIO()
        with ZipFile(BytesIO(original)) as fuente_zip, ZipFile(buffer, 'w') as copia_zip:
            for nombre in fuente_zip.namelist():
                contenido = fuente_zip.read(nombre)
                if nombre == 'word/document.xml':
                    contenido = contenido.replace(b'Contenido importado', b'Contenido corregido')
                copia_zip.writestr(nombre, contenido)
        copia = buffer.getvalue()
        with patch('edicion_documental.vistas_word.recuperar_word', return_value=copia) as recuperar:
            self.assertEqual(self.client.post(callback, headers=token).json(), {'error': 0})
            self.assertEqual(self.client.post(callback, headers=token).json(), {'error': 0})
            recuperar.assert_called_once()
            self.assertEqual(self.client.post(
                callback, headers=self.firmar('callback', {**datos, 'status': 6}),
            ).json(), {'error': 0})
            recuperar.assert_called_once()
        word.refresh_from_db()
        self.assertEqual(bytes(word.original), original)
        descarga = reverse('word_piloto:descargar', args=[word.pk])
        self.assertEqual(b''.join(self.client.get(descarga).streaming_content), copia)
        usuario.groups.clear()
        self.assertEqual(self.client.get(respuesta.url).status_code, 403)
        self.assertEqual(self.client.get(descarga).status_code, 403)

    def firmar(self, operacion, payload):
        token = jwt.encode({'operation': operacion, 'payload': payload}, CLAVE_PRUEBA, algorithm='HS256')
        return {'Authorization': f'Bearer {token}'}
