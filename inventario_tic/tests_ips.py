from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.test import RequestFactory, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from core.models.unidad_organizacional import UnidadOrganizacional
from . import tests_asignados as fixtures
from .forms.computadores import FormComputador
from .forms.impresora import FormImpresora
from .forms.mantenedores import FormIps
from .models import Computador, Impresora, Ips


class AsignacionIpTests(TestCase):
    setUpTestData = classmethod(fixtures.AsignadosTests.setUpTestData.__func__)

    def setUp(self):
        self.pc = Computador.objects.get(numero_serie='PC-1')
        self.ip = Ips.objects.create(ip='10.1.1.1', establecimiento=self.org)
        self.other = Ips.objects.create(ip='10.1.1.2', establecimiento=self.org)
        self.reserved = Ips.objects.create(ip='10.1.1.3', asignado=True, establecimiento=self.org)
        self.printer = Impresora.objects.create(
            numero_serie='IMP-1', hh='HH', marca=self.pc.marca, modelo=self.pc.modelo,
            departamento=UnidadOrganizacional.objects.create(nombre='TI', establecimiento=self.org),
            establecimiento=self.org,
        )
        self.request = RequestFactory().get('/')
        self.request.user = self.user

    def occupied(self, ip):
        ip.refresh_from_db()
        return ip.asignado

    def test_selectores_renderizan_opciones_y_seleccion_actual(self):
        for form_class, equipment in ((FormComputador, self.pc), (FormImpresora, self.printer)):
            form = form_class(request=self.request)
            html = str(form['ip'])
            self.assertIn(f'value="{self.ip.pk}"', html)
            self.assertIn(self.ip.ip, html)
            self.assertNotIn(self.reserved.ip, html)
            self.assertIn('tom-select', html)
            equipment.ip = self.ip
            equipment.save()
            form = form_class(instance=equipment, request=self.request)
            self.assertIn(f'value="{self.ip.pk}" selected', str(form['ip']))
            equipment.ip = None
            equipment.save()

    def test_listados_incluyen_ip_y_permiten_buscar_y_ordenar(self):
        self.client.force_login(self.user)
        for equipment, name, column in ((self.pc, 'computador', 12), (self.printer, 'impresora', 10)):
            equipment.ip = self.ip
            equipment.save()
            url = reverse(f'inventario_tic:{name}_list')
            data = self.client.post(url, {'action': 'search', 'search[value]': self.ip.ip,
                                         'order[0][column]': column}).json()
            self.assertEqual(data['recordsFiltered'], 1)
            self.assertEqual(data['data'][0]['ip__ip'], self.ip.ip)
            data = self.client.post(url, {'action': 'search', 'search[value]': '10.99.99.99'}).json()
            self.assertEqual(data['recordsFiltered'], 0)
            equipment.ip = None
            equipment.save()
            data = self.client.post(url, {'action': 'search'}).json()
            row = next(row for row in data['data'] if row['id'] == equipment.pk)
            self.assertIsNone(row['ip__ip'])

    def test_optional_and_available_choices_keep_current_ip(self):
        self.assertIsNone(self.pc.ip_id)
        self.pc.ip = self.ip
        self.pc.save()
        for form_class in (FormComputador, FormImpresora):
            form = form_class(request=self.request)
            self.assertFalse(form.fields['ip'].required)
            self.assertEqual(list(form.fields['ip'].queryset), [self.other])
        form = FormComputador(instance=self.pc, request=self.request)
        self.assertEqual(form['ip'].value(), self.ip.pk)
        self.assertEqual(set(form.fields['ip'].queryset), {self.ip, self.other})
        self.pc.observacion = 'Editado'
        self.pc.save()
        self.pc.refresh_from_db()
        self.assertEqual(self.pc.ip_id, self.ip.pk)

    def test_exclusivity_between_types_and_existing_reservations(self):
        self.pc.ip = self.ip
        self.pc.save()
        for ip in (self.ip, self.reserved):
            self.printer.ip = ip
            with self.assertRaises(ValidationError):
                self.printer.save()
        self.printer.refresh_from_db()
        self.assertIsNone(self.printer.ip_id)
        self.assertTrue(self.occupied(self.reserved))

    def test_change_clear_and_deactivate_both_types(self):
        for equipment in (self.pc, self.printer):
            equipment.ip = self.ip
            equipment.save()
            self.assertTrue(self.occupied(self.ip))
            equipment.ip = self.other
            equipment.save(update_fields=['ip'])
            self.assertFalse(self.occupied(self.ip))
            self.assertTrue(self.occupied(self.other))
            equipment.ip = None
            equipment.save()
            self.assertFalse(self.occupied(self.other))
            equipment.ip = self.ip
            equipment.save()
            equipment.is_active = False
            equipment.save(update_fields=['is_active'])
            equipment.refresh_from_db()
            self.assertIsNone(equipment.ip_id)
            self.assertFalse(self.occupied(self.ip))

    def test_failed_save_rolls_back_reservation(self):
        self.pc.ip = self.ip
        with patch('core.standard.models.StandardModelEstablishment.save', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.pc.save()
        self.assertFalse(self.occupied(self.ip))

    def test_maintenance_cannot_release_linked_ip_and_delete_releases(self):
        self.pc.ip = self.ip
        self.pc.save()
        self.assertTrue(FormIps(instance=self.ip).fields['asignado'].disabled)
        self.ip.asignado = False
        self.ip.save()
        self.assertTrue(self.occupied(self.ip))
        self.pc.delete()
        self.assertFalse(self.occupied(self.ip))

    def test_forms_reject_occupied_ip_and_views_handle_late_conflict(self):
        self.pc.ip = self.ip
        self.pc.save()
        self.client.force_login(self.user)
        data = dict(numero_serie=self.printer.numero_serie, hh='HH',
                    marca=self.pc.marca_id, modelo=self.pc.modelo_id,
                    departamento=self.printer.departamento_id, ip=self.ip.pk)
        form = FormImpresora(data, instance=self.printer, request=self.request)
        self.assertFalse(form.is_valid())
        self.assertIn('ip', form.errors)
        data['ip'] = self.other.pk
        url = reverse('inventario_tic:impresora_update', args=[self.printer.pk])
        with patch.object(Impresora, 'save', side_effect=ValidationError({'ip': 'IP ocupada'})):
            response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'IP ocupada')

    def test_deactivation_endpoints_release_ip(self):
        self.client.force_login(self.user)
        for equipment, name in ((self.pc, 'computador'), (self.printer, 'impresora')):
            equipment.ip = self.ip
            equipment.save()
            response = self.client.post(reverse(f'inventario_tic:{name}_eliminar', args=[equipment.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertFalse(self.occupied(self.ip))

    def test_listado_identifica_equipo_reservas_y_busqueda(self):
        self.pc.ip = self.ip
        self.pc.save()
        self.printer.ip = self.other
        self.printer.save()
        free = Ips.objects.create(ip='10.1.1.4', establecimiento=self.org)
        self.client.force_login(self.user)
        url = reverse('inventario_tic:ips_list')
        response = self.client.post(url, {'action': 'search'})
        self.assertEqual(response.status_code, 200)
        rows = {row['id']: row for row in response.json()['data']}
        self.assertEqual(rows[self.ip.pk]['equipo_asignado'],
                         f'Computador: {self.pc.codigo_inventario} / Serie: PC-1')
        self.assertEqual(rows[self.other.pk]['equipo_asignado'], 'Impresora: IMP-1')
        self.assertEqual(rows[self.reserved.pk]['equipo_asignado'], 'Reservada sin equipo vinculado')
        self.assertEqual(rows[free.pk]['equipo_asignado'], 'Sin equipo asignado')
        for search in (self.pc.codigo_inventario, 'PC-1', 'IMP-1'):
            data = self.client.post(url, {'action': 'search', 'search[value]': search}).json()
            self.assertEqual(data['recordsFiltered'], 1)
        self.pc.ip = None
        self.pc.save()
        data = self.client.post(url, {'action': 'search', 'order[0][column]': 6}).json()
        rows = {row['id']: row for row in data['data']}
        self.assertEqual(rows[self.ip.pk]['equipo_asignado'], 'Sin equipo asignado')


class AsignacionIpConcurrenteTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_computador_e_impresora_compiten_por_la_misma_ip(self):
        fixtures.AsignadosTests.setUpTestData.__func__(type(self))
        pc = Computador.objects.get(numero_serie='PC-1')
        printer = Impresora.objects.create(
            numero_serie='IMP-CONCURRENTE', hh='HH', marca=pc.marca, modelo=pc.modelo,
            departamento=UnidadOrganizacional.objects.create(nombre='TI', establecimiento=self.org),
            establecimiento=self.org,
        )
        ip = Ips.objects.create(ip='10.1.2.1', establecimiento=self.org)
        barrier = Barrier(2)

        def claim(model, pk):
            close_old_connections()
            try:
                equipment = model.objects.get(pk=pk)
                equipment.ip_id = ip.pk
                barrier.wait(timeout=10)
                try:
                    equipment.save()
                    return True
                except ValidationError:
                    return False
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda item: claim(*item),
                                        [(Computador, pc.pk), (Impresora, printer.pk)]))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(Computador.objects.filter(ip=ip).count()
                         + Impresora.objects.filter(ip=ip).count(), 1)
