from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory

from .models import DocumentoSolicitudFirma
from .serializers import requires_senior_video, validate_document_file
from .views import finalizar_solicitud_publica


class SeniorVideoRulesTests(SimpleTestCase):
    def test_age_boundary(self):
        today = date(2026, 12, 11)
        self.assertFalse(requires_senior_video(date(1961, 12, 12), today))
        self.assertTrue(requires_senior_video(date(1961, 12, 11), today))

    def test_mp4_is_accepted_only_for_video_document(self):
        video = SimpleUploadedFile(
            'autorizacion.mp4',
            b'\x00\x00\x00\x18ftypisom0000',
            content_type='video/mp4',
        )
        validate_document_file(video, DocumentoSolicitudFirma.TipoDocumento.VIDEO_AUTORIZACION)
        video.seek(0)
        with self.assertRaises(ValidationError):
            validate_document_file(video, DocumentoSolicitudFirma.TipoDocumento.CEDULA_ANVERSO)

    def test_fake_mp4_and_pdf_video_are_rejected(self):
        for name, content_type, content in (
            ('autorizacion.mp4', 'video/mp4', b'not a real mp4'),
            ('autorizacion.pdf', 'application/pdf', b'%PDF-1.4'),
        ):
            with self.subTest(name=name, content=content):
                video = SimpleUploadedFile(name, content, content_type=content_type)
                with self.assertRaises(ValidationError):
                    validate_document_file(video, DocumentoSolicitudFirma.TipoDocumento.VIDEO_AUTORIZACION)

    def test_public_finalize_requires_uploaded_video_for_senior(self):
        request = APIRequestFactory().post(
            '/api/firmas/solicitudes-publicas/23/finalizar/',
            {'request_number': 'FE-2026-000023'},
            format='json',
        )
        solicitud = SimpleNamespace(
            id=23,
            request_number='FE-2026-000023',
            birth_date=date(1950, 1, 1),
            documents=MagicMock(),
        )
        solicitud.documents.filter.return_value.exists.return_value = False
        with patch('apps.firmas.views.get_object_or_404', return_value=solicitud), patch(
            'apps.firmas.views.notificar_solicitud_publica'
        ) as notify:
            response = finalizar_solicitud_publica(request, 23)
        self.assertEqual(response.status_code, 400)
        self.assertIn('video_autorizacion', response.data)
        notify.assert_not_called()
