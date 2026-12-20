from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory

from apps.automation.views import InboundTaxDocumentView
from apps.empresas.models import Empresa

from .models import BuzonFiscal, DocumentoRecibidoSRI


@override_settings(AUTOMATION_API_TOKEN='test-automation-token')
class InboundTaxDocumentTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(
            ruc='1719304188001', razon_social='Empresa de prueba',
            direccion_matriz='Quito', telefono='0999999999', email='prueba@example.com',
        )
        self.buzon = BuzonFiscal.objects.create(
            empresa=self.empresa, direccion='Facturas@Example.com', proveedor='IMAP', activo=True,
        )
        self.factory = APIRequestFactory()
        self.view = InboundTaxDocumentView.as_view()

    def _xml(self, receptor):
        return (
            '<factura><infoTributaria><codDoc>01</codDoc><ruc>1799999999001</ruc>'
            '<razonSocial>Proveedor</razonSocial><estab>001</estab><ptoEmi>001</ptoEmi>'
            '<secuencial>000000001</secuencial><claveAcceso>' + '1' * 49 + '</claveAcceso>'
            '</infoTributaria><infoFactura><fechaEmision>20/12/2026</fechaEmision>'
            '<identificacionComprador>' + receptor + '</identificacionComprador>'
            '<importeTotal>10.00</importeTotal></infoFactura></factura>'
        ).encode()

    def _post(self, receptor, token='test-automation-token', mailbox='facturas@example.com'):
        request = self.factory.post(
            '/api/automation/inbound-tax-documents/',
            {
                'mailbox': mailbox,
                'message_id': '<mail-1@example.com>',
                'archivo': SimpleUploadedFile('factura.xml', self._xml(receptor), content_type='application/xml'),
            },
            format='multipart',
            HTTP_X_AUTOMATION_TOKEN=token,
        )
        return self.view(request)

    def test_requires_token_and_configured_mailbox(self):
        self.assertEqual(self._post(self.empresa.ruc, token='wrong').status_code, 403)
        self.assertEqual(self._post(self.empresa.ruc, mailbox='otra@example.com').status_code, 404)
        self.assertFalse(DocumentoRecibidoSRI.objects.exists())

    def test_import_is_idempotent_and_scoped_to_mailbox(self):
        first = self._post(self.empresa.ruc)
        second = self._post(self.empresa.ruc)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data['resultados'][0]['resultado'], 'creados')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data['resultados'][0]['resultado'], 'duplicados')
        self.assertEqual(DocumentoRecibidoSRI.objects.count(), 1)
        doc = DocumentoRecibidoSRI.objects.get()
        self.assertEqual(doc.empresa, self.empresa)
        self.assertEqual(doc.metadata['procedencia']['mailbox'], self.buzon.direccion)

    def test_other_receptor_requires_review(self):
        response = self._post('1799999999001')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(DocumentoRecibidoSRI.objects.get().estado_interno, 'REQUIERE_REVISION')

    def test_disabled_mailbox_and_invalid_file_do_not_import(self):
        self.buzon.activo = False
        self.buzon.save(update_fields=['activo'])
        self.assertEqual(self._post(self.empresa.ruc).status_code, 404)
        self.buzon.activo = True
        self.buzon.save(update_fields=['activo'])
        request = self.factory.post(
            '/api/automation/inbound-tax-documents/',
            {
                'mailbox': self.buzon.direccion,
                'message_id': '<mail-2@example.com>',
                'archivo': SimpleUploadedFile('texto.txt', b'hello', content_type='text/plain'),
            },
            format='multipart', HTTP_X_AUTOMATION_TOKEN='test-automation-token',
        )
        self.assertEqual(self.view(request).status_code, 400)
        self.assertFalse(DocumentoRecibidoSRI.objects.exists())
