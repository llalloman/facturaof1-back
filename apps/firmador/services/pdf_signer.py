import hashlib
import os
import tempfile
import uuid
from io import BytesIO
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError


PDF_HEADER = b'%PDF-'


@dataclass
class SignedPdfResult:
    content: bytes
    original_hash: str
    signed_hash: str
    signed_file_name: str


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def build_signed_pdf_filename(original_file_name: str) -> str:
    original_name = os.path.basename(original_file_name or 'documento.pdf')
    base_name, _ = os.path.splitext(original_name)
    base_name = (base_name or 'documento').strip()
    return f'{base_name}-SIGNED.pdf'


def inspect_signed_pdf(file) -> dict:
    content = _read_file(file)
    result = {
        'file_name': os.path.basename(getattr(file, 'name', '') or 'documento.pdf'),
        'file_size': len(content),
        'sha256': sha256_bytes(content),
        'has_signatures': False,
        'signature_count': 0,
        'signatures': [],
        'validation_available': False,
        'error': '',
    }

    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature
    except ImportError:
        result['error'] = 'La validacion criptografica requiere pyHanko en el backend.'
        return result

    try:
        reader = PdfFileReader(BytesIO(content), strict=False)
        embedded_signatures = list(reader.embedded_signatures)
        result['validation_available'] = True
        result['has_signatures'] = bool(embedded_signatures)
        result['signature_count'] = len(embedded_signatures)
        for embedded_signature in embedded_signatures:
            signature_info = {
                'field_name': getattr(embedded_signature, 'field_name', '') or '',
                'subfilter': str(embedded_signature.sig_object.get('/SubFilter', '')),
                'signer': '',
                'valid': False,
                'trusted': False,
                'intact': False,
                'summary': '',
                'error': '',
            }
            try:
                status = validate_pdf_signature(embedded_signature)
                signing_cert = getattr(status, 'signing_cert', None)
                if signing_cert is not None:
                    signature_info['signer'] = signing_cert.subject.human_friendly
                signature_info['valid'] = bool(getattr(status, 'valid', False))
                signature_info['trusted'] = bool(getattr(status, 'trusted', False))
                signature_info['intact'] = bool(getattr(status, 'intact', False))
                summary = getattr(status, 'summary', None)
                signature_info['summary'] = summary() if callable(summary) else str(status)
            except Exception as exc:
                signature_info['error'] = str(exc)
            result['signatures'].append(signature_info)
    except Exception as exc:
        result['error'] = f'No se pudo leer la firma digital del PDF: {exc}'

    return result


def validate_pdf_upload(file, max_size):
    if file.size > max_size:
        raise ValidationError(f'El PDF supera el tamaño máximo permitido de {max_size // 1024 // 1024} MB.')
    name = (getattr(file, 'name', '') or '').lower()
    content_type = (getattr(file, 'content_type', '') or '').lower()
    if not name.endswith('.pdf') or content_type not in ('', 'application/pdf', 'application/x-pdf'):
        raise ValidationError('Sube un archivo PDF válido.')
    current = file.tell() if hasattr(file, 'tell') else None
    head = file.read(5)
    if current is not None:
        file.seek(current)
    if head != PDF_HEADER:
        raise ValidationError('El archivo no parece ser un PDF válido.')


def validate_certificate_upload(file):
    max_cert_size = int(getattr(settings, 'FIRMADOR_MAX_CERT_SIZE_BYTES', 2 * 1024 * 1024))
    if file.size > max_cert_size:
        raise ValidationError('El certificado no puede superar 2 MB.')
    name = (getattr(file, 'name', '') or '').lower()
    if not name.endswith(('.p12', '.pfx')):
        raise ValidationError('Sube un certificado .p12 o .pfx válido.')


def _read_file(file) -> bytes:
    current = file.tell() if hasattr(file, 'tell') else None
    content = file.read()
    if current is not None:
        file.seek(current)
    return content


def sign_pdf_with_pkcs12(
    *,
    pdf_file,
    certificate_file,
    certificate_password,
    reason='Firmado electrónicamente',
    location='Ecuador',
    visible_signature=False,
    show_date=True,
    signature_page=1,
    signature_box=None,
    signature_type='AVANZADA',
    qr_url='',
) -> SignedPdfResult:
    try:
        from pyhanko import stamp
        from pyhanko.pdf_utils import text
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.sign import fields, signers
    except ImportError as exc:
        raise RuntimeError('El firmador PDF requiere instalar pyHanko en el backend.') from exc

    pdf_content = _read_file(pdf_file)
    cert_content = _read_file(certificate_file)
    original_hash = sha256_bytes(pdf_content)
    signed_file_name = build_signed_pdf_filename(getattr(pdf_file, 'name', '') or 'documento.pdf')

    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as pdf_tmp:
        pdf_tmp.write(pdf_content)
        pdf_path = pdf_tmp.name
    with tempfile.NamedTemporaryFile(suffix='.p12', delete=False) as cert_tmp:
        cert_tmp.write(cert_content)
        cert_path = cert_tmp.name
    out_fd, out_path = tempfile.mkstemp(suffix='.pdf')
    os.close(out_fd)

    try:
        try:
            signer = signers.SimpleSigner.load_pkcs12(
                pfx_file=cert_path,
                passphrase=(certificate_password or '').encode(),
            )
        except ValueError as exc:
            raise ValidationError('No se pudo abrir el certificado. Verifica que sea .p12/.pfx y que la clave sea correcta.') from exc
        if signer is None:
            raise ValidationError('No se pudo abrir el certificado. Verifica que sea .p12/.pfx y que la clave sea correcta.')

        field_name = f'FirmaOF1-{uuid.uuid4().hex[:12]}'
        with open(pdf_path, 'rb') as inf:
            try:
                writer = IncrementalPdfFileWriter(inf, strict=False)
            except Exception as exc:
                raise ValidationError('No se pudo leer la estructura del PDF. Intenta exportarlo nuevamente como PDF y vuelve a firmarlo.') from exc
            if visible_signature:
                box = signature_box or (36, 36, 260, 100)
                fields.append_signature_field(
                    writer,
                    sig_field_spec=fields.SigFieldSpec(
                        sig_field_name=field_name,
                        box=box,
                        on_page=max(int(signature_page or 1) - 1, 0),
                    ),
                )
            meta = signers.PdfSignatureMetadata(
                field_name=field_name,
                reason=reason or 'Firmado electrónicamente',
                location=location or 'Ecuador',
                subfilter=fields.SigSeedSubFilter.PADES,
            )
            with open(out_path, 'wb') as outf:
                if visible_signature:
                    if signature_type == 'QR':
                        stamp_style = stamp.QRStampStyle(
                            border_width=0,
                            background=None,
                            background_opacity=0,
                            text_box_style=text.TextBoxStyle(font_size=6, leading=7, border_width=0),
                            stamp_text='Firmado por:\n%(signer)s' + ('\nFecha: %(ts)s' if show_date else ''),
                            innsep=3,
                            qr_inner_size=58,
                        )
                        pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=stamp_style)
                        pdf_signer.sign_pdf(
                            writer,
                            output=outf,
                            appearance_text_params={'url': qr_url or 'https://firmador.of1solutions.com'},
                        )
                    else:
                        stamp_style = stamp.TextStampStyle(
                            border_width=0,
                            background=None,
                            background_opacity=0,
                            text_box_style=text.TextBoxStyle(font_size=6, leading=7, border_width=0),
                            stamp_text=(
                                'Firmado digitalmente por:\n'
                                '%(signer)s\n'
                                + ('Fecha: %(ts)s\n' if show_date else '')
                                + 'Razon: %(reason)s\n'
                                'Ubicacion: %(location)s'
                            ),
                        )
                        pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=stamp_style)
                        pdf_signer.sign_pdf(
                            writer,
                            output=outf,
                            appearance_text_params={
                                'reason': reason or 'Firmado electronicamente',
                                'location': location or 'Ecuador',
                            },
                        )
                else:
                    signers.sign_pdf(writer, signature_meta=meta, signer=signer, output=outf)

        with open(out_path, 'rb') as signed_file:
            signed_content = signed_file.read()

        return SignedPdfResult(
            content=signed_content,
            original_hash=original_hash,
            signed_hash=sha256_bytes(signed_content),
            signed_file_name=signed_file_name,
        )
    finally:
        for path in (pdf_path, cert_path, out_path):
            try:
                os.remove(path)
            except OSError:
                pass
