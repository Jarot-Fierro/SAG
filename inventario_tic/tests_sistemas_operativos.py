from django.db.models.deletion import ProtectedError
from django.test import TestCase

from .forms.computadores import FormComputador
from .models import Computador, Marca, Modelo, SistemaOperativo


class SistemaOperativoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sistema = SistemaOperativo.objects.create(nombre='macOS')
        cls.inactivo = SistemaOperativo.objects.create(nombre='Windows XP', is_active=False)
        marca = Marca.objects.create(nombre='Marca')
        modelo = Modelo.objects.create(nombre='Modelo', marca=marca)
        cls.pc = Computador.objects.create(
            numero_serie='SO-1', marca=marca, modelo=modelo, formato='NOTEBOOK',
        )

    def test_formulario_guarda_sistema_y_su_historial(self):
        form = FormComputador(instance=self.pc, data={
            'numero_serie': self.pc.numero_serie, 'marca': self.pc.marca_id,
            'modelo': self.pc.modelo_id, 'formato': self.pc.formato,
            'sistema_operativo': self.sistema.pk,
        })
        self.assertTrue(form.is_valid(), form.errors)
        pc = form.save()
        pc.refresh_from_db()
        self.assertEqual(pc.sistema_operativo, self.sistema)
        self.assertEqual(pc.history.first().sistema_operativo_id, self.sistema.pk)
        self.assertIn('selected', str(FormComputador(instance=pc)['sistema_operativo']))
        with self.assertRaises(ProtectedError):
            self.sistema.delete()

    def test_selector_opcional_y_excluye_inactivos(self):
        form = FormComputador(instance=self.pc)
        campo = form.fields['sistema_operativo']
        self.assertFalse(campo.required)
        self.assertIsNone(self.pc.sistema_operativo)
        self.assertEqual(list(campo.queryset), [self.sistema])
        self.assertEqual(str(self.sistema), 'macOS')
