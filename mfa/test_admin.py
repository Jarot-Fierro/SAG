from django.test import TestCase
from django.urls import reverse

from core.models import Establecimiento, User
from mfa.models import ConfiguracionSeguridad


class ConfiguracionSeguridadAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='admin_mfa', password=None)
        self.client.force_login(self.admin)
        self.alta = reverse('admin:mfa_configuracionseguridad_add')
        self.lista = reverse('admin:mfa_configuracionseguridad_changelist')
        self.datos = {
            'establecimiento': '', 'metodo': 'EMAIL',
            'vigencia_codigo': 5, 'max_intentos': 5, 'tiempo_bloqueo': 15,
            'tiempo_reenvio': 60, 'max_reenvios': 3,
        }

    def test_alta_edicion_y_auditoria(self):
        self.assertRedirects(self.client.post(self.alta, self.datos), self.lista)
        politica = ConfiguracionSeguridad.objects.get()
        self.assertEqual(politica.modificado_por, self.admin)
        self.assertContains(self.client.get(self.lista), 'Global')
        editar = reverse('admin:mfa_configuracionseguridad_change', args=[politica.pk])
        otro = User.objects.create_superuser(username='otro_admin', password=None)
        self.client.force_login(otro)
        datos = dict(self.datos, max_intentos=4, modificado_por=self.admin.pk)
        self.assertRedirects(self.client.post(editar, datos), self.lista)
        politica.refresh_from_db()
        self.assertEqual(politica.max_intentos, 4)
        self.assertEqual(politica.modificado_por, otro)

    def test_duplicados_y_configuracion_local(self):
        ConfiguracionSeguridad.objects.create()
        respuesta = self.client.post(self.alta, self.datos)
        self.assertContains(respuesta, 'Ya existe una configuración global')
        centro = Establecimiento.objects.create(nombre='Centro norte')
        datos = dict(self.datos, establecimiento=centro.pk)
        self.assertRedirects(self.client.post(self.alta, datos), self.lista)
        self.assertContains(self.client.get(self.lista, {'q': 'norte'}), centro.nombre)
        self.assertIn('establecimiento', self.client.post(self.alta, datos).context['adminform'].form.errors)
        self.assertEqual(ConfiguracionSeguridad.objects.count(), 2)

    def test_opciones_por_establecimiento(self):
        from mfa.services.otp_service import obtener_politica

        ConfiguracionSeguridad.objects.create(metodo='EMAIL')
        centro = Establecimiento.objects.create(nombre='Centro local')
        self.admin.establecimiento = centro
        url = self.alta
        for opcion in ['TOTP', 'EMAIL', 'SIN_MFA']:
            with self.subTest(opcion=opcion):
                datos = dict(self.datos, establecimiento=centro.pk, metodo=opcion)
                self.assertRedirects(self.client.post(url, datos), self.lista)
                local = obtener_politica(self.admin)
                self.assertEqual(local.establecimiento_id, centro.pk)
                self.assertEqual(local.doble_factor_activo, opcion != 'SIN_MFA')
                self.assertEqual(local.metodo, opcion)
                url = reverse('admin:mfa_configuracionseguridad_change', args=[local.pk])
                self.assertEqual(self.client.get(url).context['adminform'].form['metodo'].value(), opcion)

    def test_exige_permisos(self):
        self.client.force_login(User.objects.create_user(username='operador', is_staff=True))
        self.assertEqual(self.client.get(self.lista).status_code, 403)
        self.assertEqual(self.client.post(self.alta, self.datos).status_code, 403)
        self.assertFalse(ConfiguracionSeguridad.objects.exists())
