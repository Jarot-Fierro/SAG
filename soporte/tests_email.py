from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from core.models import Establecimiento, User
from core.models.configuracion_correo import ConfiguracionCorreo
from core.models.unidad_organizacional import UnidadOrganizacional
from soporte.models import AreaSoporte, Ticket


class TicketConfirmationTests(TestCase):
    def setUp(self):
        self.establecimiento = Establecimiento.objects.create(nombre='Hospital', alias='CONF')
        self.user = User.objects.create_user(
            username='confirmacion', email='creador@example.com',
            establecimiento=self.establecimiento,
        )
        self.area = AreaSoporte.objects.create(
            nombre='Informática', establecimiento=self.establecimiento,
        )
        self.departamento = UnidadOrganizacional.objects.create(
            nombre='Departamento', es_departamento=True, establecimiento=self.establecimiento,
        )
        self.config = ConfiguracionCorreo.objects.create(
            establecimiento=self.establecimiento, nombre_remitente='Soporte',
            email_remitente='soporte@example.com', smtp_host='smtp.example.com',
            smtp_port=587, smtp_usuario='soporte', activo=True,
        )
        self.client.force_login(self.user)

    def crear_ticket(self):
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(reverse('soporte:create_soportes'), {
                'titulo': 'Problema con impresora', 'descripcion': 'No imprime',
                'area_soporte': self.area.pk, 'nombres': 'Persona Solicitante',
                'correo': 'solicitante@example.com', 'departamento': self.departamento.pk,
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(len(callbacks), 1)
        return Ticket.objects.get()

    @patch('core.services.email_service.EmailService.send_email_with_config', return_value=1)
    def test_confirma_al_correo_del_formulario_con_config_del_establecimiento(self, send):
        ticket = self.crear_ticket()
        send.assert_called_once()
        kwargs = send.call_args.kwargs
        self.assertEqual(kwargs['recipient_list'], ['solicitante@example.com'])
        self.assertEqual(kwargs['config'], self.config)
        self.assertIn(ticket.numero_ticket, kwargs['subject'])
        self.assertEqual(kwargs['context']['nombre_destinatario'], ticket.nombres)
        self.assertEqual(kwargs['context']['departamento'], ticket.departamento)
        self.assertEqual(kwargs['template_name'], 'tickets/emails/ticket_creado.html')

    @patch('core.services.email_service.EmailService.send_email_with_config')
    def test_excepcion_de_envio_conserva_ticket(self, send):
        send.side_effect = RuntimeError('SMTP no disponible')
        with self.assertLogs('soporte.views', level='ERROR'):
            self.crear_ticket()
        send.assert_called_once()

    @patch('core.services.email_service.EmailService.send_email_with_config', return_value=False)
    def test_resultado_fallido_conserva_ticket(self, send):
        self.crear_ticket()
        send.assert_called_once()

    @patch('core.services.email_service.EmailService.send_email_with_config')
    def test_config_inactiva_o_ausente_conserva_ticket_sin_enviar(self, send):
        for eliminar in (False, True):
            with self.subTest(config_ausente=eliminar):
                Ticket.objects.all().delete()
                if eliminar:
                    self.config.delete()
                else:
                    self.config.activo = False
                    self.config.save()
                with self.assertLogs('soporte.views', level='WARNING'):
                    self.crear_ticket()
        send.assert_not_called()
