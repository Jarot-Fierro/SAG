from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from core.models.establecimientos import Establecimiento
from core.models.usuarios import User
from .models import RecepcionProducto, AjusteRecepcionProducto
from .models.mantenedores import Contrato


class RecepcionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Establecimiento.objects.create(nombre='Organización')
        cls.otra = Establecimiento.objects.create(nombre='Otra')
        cls.user = User.objects.create_user(username='secretaria', establecimiento=cls.org)
        cls.contrato = Contrato.objects.create(nombre='Suministros', establecimiento=cls.org)
        cls.ajeno = Contrato.objects.create(nombre='Ajeno', establecimiento=cls.otra)
        cls.inactivo = Contrato.objects.create(nombre='Inactivo', establecimiento=cls.org, is_active=False)
        cls.recepcion = RecepcionProducto.objects.create(
            producto='Teclados', cantidad_inicial=10, cantidad_registrada=10,
            establecimiento=cls.org, created_by=cls.user,
        )
        cls.recepcion_ajena = RecepcionProducto.objects.create(
            producto='Mouse', cantidad_inicial=5, cantidad_registrada=5, establecimiento=cls.otra,
        )

    def setUp(self):
        self.client.force_login(self.user)
        self.lista = reverse('inventario_tic:recepcion_producto_list')
        self.crear = reverse('inventario_tic:recepcion_producto_create')
        self.ajustar = reverse('inventario_tic:recepcion_producto_ajuste', args=[self.recepcion.pk])

    def test_crea_una_fila_por_llegada_con_y_sin_contrato(self):
        for contrato in ['', self.contrato.pk]:
            response = self.client.post(self.crear, {
                'producto': 'Cable HDMI', 'cantidad_registrada': 12,
                'contrato': contrato, 'observacion': 'Dos cajas',
            })
            self.assertRedirects(response, self.lista)
        rows = RecepcionProducto.objects.filter(producto='Cable HDMI').order_by('pk')
        self.assertEqual(rows.count(), 2)
        self.assertIsNone(rows[0].contrato)
        self.assertEqual(rows[1].contrato, self.contrato)
        for obj in rows:
            self.assertEqual((obj.cantidad_inicial, obj.cantidad_registrada), (12, 12))
            self.assertEqual(obj.establecimiento, self.org)
            self.assertEqual(obj.created_by, self.user)

    def test_cantidades_invalidas_y_contratos_no_disponibles(self):
        initial = RecepcionProducto.objects.count()
        for cantidad in ['0', '-1', '1.5', '2147483648']:
            response = self.client.post(self.crear, {'producto': 'Cable', 'cantidad_registrada': cantidad})
            self.assertTrue(response.context['form'].errors)
        for contrato in [self.ajeno, self.inactivo]:
            response = self.client.post(self.crear, {
                'producto': 'Cable', 'cantidad_registrada': 2, 'contrato': contrato.pk,
            })
            self.assertIn('contrato', response.context['form'].errors)
        self.assertEqual(RecepcionProducto.objects.count(), initial)

    def test_reajuste_conserva_inicial_y_registra_usuario_motivo(self):
        response = self.client.post(self.ajustar, {
            'cantidad_anterior': 10, 'cantidad_nueva': 0, 'motivo': 'Ingreso duplicado',
        })
        self.assertRedirects(response, self.ajustar)
        self.recepcion.refresh_from_db()
        self.assertEqual((self.recepcion.cantidad_inicial, self.recepcion.cantidad_registrada), (10, 0))
        ajuste = self.recepcion.ajustes.get()
        self.assertEqual((ajuste.cantidad_anterior, ajuste.cantidad_nueva), (10, 0))
        self.assertEqual(ajuste.created_by, self.user)
        self.assertEqual(ajuste.motivo, 'Ingreso duplicado')
        self.assertContains(self.client.get(self.ajustar), 'Ingreso duplicado')

    def test_rechaza_reajuste_sin_motivo_sin_cambio_negativo_o_desactualizado(self):
        for data in [
            {'cantidad_anterior': 10, 'cantidad_nueva': 8, 'motivo': '   '},
            {'cantidad_anterior': 10, 'cantidad_nueva': 10, 'motivo': 'Igual'},
            {'cantidad_anterior': 10, 'cantidad_nueva': -1, 'motivo': 'Negativo'},
            {'cantidad_anterior': 9, 'cantidad_nueva': 8, 'motivo': 'Desactualizado'},
        ]:
            response = self.client.post(self.ajustar, data)
            self.assertTrue(response.context['form'].errors)
        self.recepcion.refresh_from_db()
        self.assertEqual(self.recepcion.cantidad_registrada, 10)
        self.assertFalse(self.recepcion.ajustes.exists())

    def test_cambio_e_historial_se_guardan_en_la_misma_transaccion(self):
        with patch.object(RecepcionProducto, 'save', side_effect=RuntimeError('Fallo')):
            with self.assertRaises(RuntimeError):
                self.client.post(self.ajustar, {'cantidad_anterior': 10, 'cantidad_nueva': 8, 'motivo': 'Corrección'})
        self.recepcion.refresh_from_db()
        self.assertEqual(self.recepcion.cantidad_registrada, 10)
        self.assertFalse(AjusteRecepcionProducto.objects.exists())

    def test_aislamiento_listado_busqueda_y_paginacion(self):
        self.assertContains(self.client.get(self.lista), 'recepciones_datatable.js')
        self.assertContains(self.client.get(self.crear), 'Sin contrato')
        response = self.client.post(self.lista, {'action': 'search', 'draw': 'error', 'length': 'error'})
        data = response.json()
        self.assertEqual(data['recordsTotal'], 1)
        self.assertEqual(data['data'][0]['producto'], 'Teclados')
        self.assertEqual(self.client.post(self.lista, {'action': 'search', 'search[value]': 'Mouse'}).json()['recordsFiltered'], 0)
        self.assertEqual(self.client.post(self.lista, {'action': 'search', 'start': 10}).json()['data'], [])
        url = reverse('inventario_tic:recepcion_producto_ajuste', args=[self.recepcion_ajena.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'cantidad_anterior': 5, 'cantidad_nueva': 3, 'motivo': 'Ajeno'}).status_code, 404)

    def test_usuario_sin_establecimiento_y_usuario_anonimo(self):
        self.user.establecimiento = None
        self.user.save()
        self.assertEqual(self.client.post(self.lista, {'action': 'search'}).json()['recordsTotal'], 0)
        response = self.client.post(self.crear, {'producto': 'Cable', 'cantidad_registrada': 2})
        self.assertTrue(response.context['form'].non_field_errors())
        self.client.logout()
        for url in [self.lista, self.crear, self.ajustar]:
            self.assertEqual(self.client.get(url).status_code, 302)
