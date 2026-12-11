"""Regression checks with a throwaway certificate; no production keys or PDFs."""

from datetime import datetime, timedelta, timezone
from io import BytesIO

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from django.core.files.base import ContentFile
from django.test import SimpleTestCase
from PyPDF2 import PdfWriter
from pyhanko.pdf_utils.reader import PdfFileReader

from .services.pdf_signer import inspect_signed_pdf, sha256_bytes, sign_pdf_with_pkcs12


class PdfMultiSignatureTests(SimpleTestCase):
    def test_two_signatures_remain_intact_in_incremental_pdf(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'OF1 test signer')])
        now = datetime.now(timezone.utc)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ), critical=True)
            .sign(key, hashes.SHA256())
        )
        p12 = pkcs12.serialize_key_and_certificates(
            b'OF1 test', key, certificate, None,
            serialization.BestAvailableEncryption(b'test-password'),
        )
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        source = BytesIO()
        writer.write(source)
        original = source.getvalue()
        current = ContentFile(original, name='sample.pdf')
        first_original_hash = None
        for box in ((36, 36, 210, 90), (240, 36, 414, 90)):
            result = sign_pdf_with_pkcs12(
                pdf_file=current,
                certificate_file=ContentFile(p12, name='test.p12'),
                certificate_password='test-password',
                visible_signature=True,
                signature_page=1,
                signature_box=box,
                signature_type='AVANZADA',
            )
            if first_original_hash is None:
                first_original_hash = result.original_hash
            current = ContentFile(result.content, name='sample.pdf')

        report = inspect_signed_pdf(current)
        signed_reader = PdfFileReader(BytesIO(result.content))
        subfilters = [str(signature.sig_object['/SubFilter']) for signature in signed_reader.embedded_signatures]
        self.assertEqual(first_original_hash, sha256_bytes(original))
        self.assertEqual(report['signature_count'], 2)
        self.assertEqual(subfilters, ['/ETSI.CAdES.detached', '/ETSI.CAdES.detached'])
        self.assertEqual([item['subfilter'] for item in report['signatures']], subfilters)
        self.assertTrue(all(signature['intact'] for signature in report['signatures']), report)
        self.assertEqual(len({item['field_name'] for item in report['signatures']}), 2)

        second_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        second_subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'Second test signer')])
        second_certificate = (
            x509.CertificateBuilder()
            .subject_name(second_subject)
            .issuer_name(second_subject)
            .public_key(second_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.KeyUsage(
                digital_signature=True, content_commitment=True, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=False,
                crl_sign=False, encipher_only=False, decipher_only=False,
            ), critical=True)
            .sign(second_key, hashes.SHA256())
        )
        second_p12 = pkcs12.serialize_key_and_certificates(
            b'Second test', second_key, second_certificate, None,
            serialization.BestAvailableEncryption(b'second-password'),
        )
        third = sign_pdf_with_pkcs12(
            pdf_file=current,
            certificate_file=ContentFile(second_p12, name='second.p12'),
            certificate_password='second-password',
            visible_signature=True,
            signature_page=1,
            signature_box=(36, 120, 210, 174),
            signature_type='AVANZADA',
        )
        third_report = inspect_signed_pdf(ContentFile(third.content, name='sample.pdf'))
        self.assertEqual(third_report['signature_count'], 3)
        self.assertTrue(all(signature['intact'] for signature in third_report['signatures']), third_report)
        self.assertEqual(len({item['signer'] for item in third_report['signatures']}), 2)
