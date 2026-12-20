import base64
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient


class PayPhoneConfigurationTests(SimpleTestCase):
    @override_settings(PAYPHONE_TOKEN='test-token', PAYPHONE_STORE_ID='')
    def test_single_store_can_use_default_without_store_id(self):
        from apps.firmas.services.payphone_service import _payphone_settings

        token, store_id, _timeout, _currency = _payphone_settings()
        self.assertEqual(token, 'test-token')
        self.assertEqual(store_id, '')


@override_settings(
    PAGOPLUX_WEBHOOK_USER='merchant',
    PAGOPLUX_WEBHOOK_SECRET='test-secret',
    PAGOPLUX_PLANS_ENABLED=True,
    PAGOPLUX_SIGNATURES_ENABLED=True,
)
class PagoPluxWebhookTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = '/api/suscripciones/pagoplux/webhook/'
        credentials = base64.b64encode(b'merchant:test-secret').decode()
        self.client.credentials(HTTP_AUTHORIZATION=f'Basic {credentials}')

    def test_rechaza_notificacion_sin_credenciales(self):
        self.client.credentials()
        response = self.client.post(self.url, {'extras': 'FIRMA-PLUX-123'}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_extrae_referencia_del_detalle_si_no_hay_extras(self):
        from .pagoplux import referencia_pago
        payload = {'detail': 'Firma electrónica REF:FIRMA-PLUX-a1b2c3d4'}
        self.assertEqual(referencia_pago(payload), 'FIRMA-PLUX-a1b2c3d4')

    @patch('apps.firmas.services.pagoplux_service.aplicar_webhook_firma')
    def test_dirige_firma_al_aplicador_correcto(self, aplicar):
        aplicar.return_value = (SimpleNamespace(id=5, status='PAID'), True)
        response = self.client.post(self.url, {'extras': 'FIRMA-PLUX-123'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['estado'], 'PAID')
        aplicar.assert_called_once()

    @patch('apps.suscripciones.views.aplicar_webhook_pago_plan')
    def test_dirige_plan_al_aplicador_correcto(self, aplicar):
        aplicar.return_value = (SimpleNamespace(id='plan-123', estado='APROBADO'), True)
        response = self.client.post(self.url, {'extras': 'plan-123'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['estado'], 'APROBADO')
        aplicar.assert_called_once()


class PlanPaymentApplicationTests(TestCase):
    def setUp(self):
        from apps.empresas.models import Empresa
        from .models import IntentoPagoPlan, PlanSuscripcion

        self.empresa = Empresa.objects.create(
            ruc='1790000000201', razon_social='Empresa de prueba',
            direccion_matriz='Matriz', telefono='0990000000', email='test@example.com',
        )
        self.plan = PlanSuscripcion.objects.create(
            nombre='Plan de prueba', codigo='PLAN-PAYMENT-TEST', tipo='BASICO',
            periodo='MENSUAL', precio=Decimal('11.50'), facturas_mensuales=100,
            usuarios_permitidos=2,
        )
        self.intento = IntentoPagoPlan.objects.create(
            empresa=self.empresa, plan=self.plan, monto=self.plan.precio, proveedor='PAGOPLUX',
        )

    def test_aplica_una_vez_y_conserva_precio_final(self):
        from apps.pagos.models import PagoOnline
        from .models import Pago, Suscripcion
        from .pagoplux import aplicar_webhook_pago_plan

        payload = {'state': 'PAGADO', 'extras': str(self.intento.id),
                   'amount': '11.50', 'id_transaccion': 'tx-123'}
        intent, applied = aplicar_webhook_pago_plan(payload)
        self.assertTrue(applied)
        self.assertEqual(intent.estado, 'APROBADO')
        self.assertEqual(Pago.objects.count(), 1)
        self.assertEqual(Suscripcion.objects.count(), 1)
        self.assertEqual(PagoOnline.objects.get().total_amount, Decimal('11.50'))
        _intent, applied_again = aplicar_webhook_pago_plan(payload)
        self.assertFalse(applied_again)
        self.assertEqual(Pago.objects.count(), 1)

    def test_rechaza_monto_distinto_sin_activar(self):
        from .models import Suscripcion
        from .pagoplux import aplicar_webhook_pago_plan

        with self.assertRaises(ValueError):
            aplicar_webhook_pago_plan({'state': 'PAGADO', 'extras': str(self.intento.id),
                                      'amount': '10.50', 'id_transaccion': 'tx-124'})
        self.assertFalse(Suscripcion.objects.exists())

    def test_conserva_desglose_de_cargo_en_pago_online(self):
        from apps.pagos.models import PagoOnline
        from .pagoplux import aplicar_webhook_pago_plan

        self.intento.monto = Decimal('12.04')
        self.intento.save(update_fields=['monto'])
        PagoOnline.objects.create(
            empresa=self.empresa, origen=PagoOnline.Origen.SUSCRIPCION,
            provider='PAGOPLUX', estado=PagoOnline.Estado.PENDING,
            client_transaction_id=str(self.intento.id),
            base_amount=Decimal('11.50'), processing_fee=Decimal('0.47'),
            processing_fee_tax=Decimal('0.07'), total_amount=Decimal('12.04'),
        )
        aplicar_webhook_pago_plan({'state': 'PAGADO', 'extras': str(self.intento.id),
                                    'amount': '12.04', 'id_transaccion': 'tx-fee'})
        pago = PagoOnline.objects.get(client_transaction_id=str(self.intento.id))
        self.assertEqual((pago.base_amount, pago.processing_fee, pago.processing_fee_tax, pago.total_amount),
                         (Decimal('11.50'), Decimal('0.47'), Decimal('0.07'), Decimal('12.04')))

    def test_payphone_aplica_con_proveedor_y_metodo_correctos(self):
        from apps.pagos.models import PagoOnline
        from .pagoplux import aplicar_webhook_pago_plan

        self.intento.proveedor = 'PAYPHONE'
        self.intento.save(update_fields=['proveedor'])
        payload = {'state': 'PAGADO', 'extras': str(self.intento.id),
                   'amount': '11.50', 'id_transaccion': 'payphone-test'}
        intento, aplicado = aplicar_webhook_pago_plan(payload, proveedor='PAYPHONE')
        self.assertTrue(aplicado)
        self.assertEqual(intento.estado, 'APROBADO')
        pago = PagoOnline.objects.get(client_transaction_id=str(self.intento.id))
        self.assertEqual(pago.provider, 'PAYPHONE')
        self.assertEqual(pago.metodo, PagoOnline.Metodo.PAYPHONE)
