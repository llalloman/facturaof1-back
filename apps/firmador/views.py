import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.core import signing
from django.http import FileResponse, Http404, HttpResponse
from django.utils.http import content_disposition_header
from django.utils import timezone
from django.db import transaction
from django.db.models import Count, Sum, Q
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, parser_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FirmadorCertificado, FirmadorDocumento, FirmadorWorkspace
from .serializers import (
    FirmadorAdminWorkspaceDetailSerializer,
    FirmadorAdminWorkspaceListSerializer,
    FirmadorAdminWorkspaceUpdateSerializer,
    FirmadorCertificadoSerializer,
    FirmadorDocumentoSerializer,
    FirmadorWorkspaceSerializer,
)
from .services.certificates import decrypt_certificate, parse_and_encrypt_certificate
from .services.pdf_signer import (
    build_signed_pdf_filename,
    inspect_signed_pdf,
    sign_pdf_with_pkcs12,
    validate_certificate_upload,
    validate_pdf_upload,
)
from apps.core.permissions import is_global_platform_user, is_platform_user
from apps.core.tenant import active_empresa


logger = logging.getLogger(__name__)
VALIDATION_TOKEN_SALT = 'firmador.documento.validacion'


def _default_limit(name, default_mb):
    return int(getattr(settings, name, default_mb * 1024 * 1024))


def _workspace_defaults():
    return {
        'max_file_size_bytes': _default_limit('FIRMADOR_MAX_FILE_SIZE_BYTES', 25),
        'max_storage_bytes': _default_limit('FIRMADOR_MAX_STORAGE_BYTES_PER_WORKSPACE', 1024),
        'monthly_signature_limit': int(getattr(settings, 'FIRMADOR_MONTHLY_SIGNATURE_LIMIT', 100)),
        'default_retention_days': int(getattr(settings, 'FIRMADOR_DEFAULT_RETENTION_DAYS', 30)),
        'max_retention_days': int(getattr(settings, 'FIRMADOR_MAX_RETENTION_DAYS', 180)),
    }


def _workspace_with_data_order(queryset):
    return (
        queryset
        .annotate(
            documentos_total=Count('documentos', distinct=True),
            certificados_total=Count('certificados', distinct=True),
        )
        .order_by(
            '-activo',
            '-documentos_total',
            '-certificados_total',
            '-is_primary',
            'created_at',
            'id',
        )
    )


def _mark_primary_workspace(workspace):
    if not workspace:
        return None
    FirmadorWorkspace.objects.filter(owner_user=workspace.owner_user, is_primary=True).exclude(pk=workspace.pk).update(is_primary=False)
    if not workspace.is_primary:
        workspace.is_primary = True
        workspace.save(update_fields=['is_primary', 'updated_at'])
    return workspace


def get_or_create_workspace(user, empresa=None):
    user_workspaces = FirmadorWorkspace.objects.filter(owner_user=user)
    if empresa:
        user_workspaces = user_workspaces.filter(empresa=empresa)
    workspace = _workspace_with_data_order(user_workspaces.filter(activo=True)).first()
    if workspace:
        return _mark_primary_workspace(workspace)

    workspace = _workspace_with_data_order(user_workspaces).first()
    if workspace:
        return _mark_primary_workspace(workspace)

    empresa = empresa or getattr(user, 'empresa', None)
    if empresa:
        return FirmadorWorkspace.objects.create(
            owner_user=user,
            empresa=empresa,
            tipo=FirmadorWorkspace.Tipo.EMPRESA_ERP,
            nombre=empresa.razon_social,
            identificacion=empresa.ruc,
            email=empresa.email or user.email,
            is_primary=True,
            **_workspace_defaults(),
        )

    return FirmadorWorkspace.objects.create(
        owner_user=user,
        tipo=FirmadorWorkspace.Tipo.PERSONA_NATURAL,
        nombre=user.get_full_name() or user.email,
        identificacion=getattr(user, 'cedula', '') or '',
        email=user.email,
        is_primary=True,
        **_workspace_defaults(),
    )


def _float_param(data, name, default):
    try:
        return float(data.get(name, default))
    except (TypeError, ValueError):
        return default


def _int_param(data, name, default):
    try:
        return int(data.get(name, default))
    except (TypeError, ValueError):
        return default


def _signature_box_from_percent(pdf_file, page_number, x_percent, y_percent, width_percent, height_percent):
    try:
        from PyPDF2 import PdfReader

        current = pdf_file.tell() if hasattr(pdf_file, 'tell') else None
        reader = PdfReader(pdf_file)
        page_index = min(max(int(page_number or 1) - 1, 0), len(reader.pages) - 1)
        page = reader.pages[page_index]
        page_width = float(page.mediabox.width)
        page_height = float(page.mediabox.height)
        if current is not None:
            pdf_file.seek(current)
    except Exception:
        page_width = 612
        page_height = 792
        if hasattr(pdf_file, 'seek'):
            pdf_file.seek(0)

    x = max(0, min(95, x_percent)) / 100 * page_width
    box_width = max(8, min(95, width_percent)) / 100 * page_width
    box_height = max(6, min(50, height_percent)) / 100 * page_height
    y_top = max(0, min(95, y_percent)) / 100 * page_height
    y = max(0, page_height - y_top - box_height)
    return (int(x), int(y), int(min(x + box_width, page_width)), int(min(y + box_height, page_height)))


def _document_validation_token(documento_id):
    return signing.dumps({'documento': int(documento_id)}, salt=VALIDATION_TOKEN_SALT)


def _is_valid_document_token(documento_id, token):
    if not token:
        return False
    try:
        payload = signing.loads(token, salt=VALIDATION_TOKEN_SALT)
    except signing.BadSignature:
        return False
    return str(payload.get('documento')) == str(documento_id)


def _public_document_payload(documento, token_valid=False, request=None):
    now = timezone.now()
    expired = bool(documento.expires_at and documento.expires_at <= now)
    deleted = documento.status == FirmadorDocumento.Estado.ELIMINADO or documento.deleted_at is not None
    available = bool(documento.keep_file and documento.signed_file and not expired and not deleted)
    if deleted:
        public_status = 'ELIMINADO'
    elif expired:
        public_status = 'EXPIRADO'
    else:
        public_status = documento.status
    return {
        'registered': True,
        'token_valid': token_valid,
        'id': documento.id,
        'file_name': documento.signed_file_name or documento.original_file_name,
        'status': public_status,
        'status_display': dict(FirmadorDocumento.Estado.choices).get(public_status, public_status),
        'signature_type': documento.signature_type,
        'signature_type_display': dict(FirmadorDocumento.TipoFirma.choices).get(documento.signature_type, documento.signature_type),
        'signed_hash': documento.signed_hash,
        'original_hash': documento.original_hash if token_valid else '',
        'signed_at': documento.created_at,
        'expires_at': documento.expires_at,
        'is_expired': expired,
        'is_deleted': deleted,
        'file_available': available,
        'download_url': request.build_absolute_uri(
            f'/api/firmador/validar/{documento.id}/descargar/?token={_document_validation_token(documento.id)}'
        ) if available and token_valid and request else None,
        'certificado_origen': documento.certificado_origen,
        'reason': documento.reason,
        'location': documento.location,
    }


class FirmadorDocumentoViewSet(viewsets.ModelViewSet):
    serializer_class = FirmadorDocumentoSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        qs = FirmadorDocumento.objects.select_related('workspace', 'user', 'certificado').exclude(status=FirmadorDocumento.Estado.ELIMINADO)
        if is_global_platform_user(user):
            return qs
        empresa = active_empresa(self.request)
        if is_platform_user(user, 'firmador') and empresa:
            return qs.filter(workspace__empresa=empresa)
        return qs.filter(workspace__owner_user=user)

    @action(detail=True, methods=['get'], url_path='descargar')
    def descargar(self, request, pk=None):
        documento = self.get_object()
        if not documento.signed_file:
            raise Http404
        return FileResponse(
            documento.signed_file.open('rb'),
            as_attachment=True,
            filename=documento.signed_file_name or build_signed_pdf_filename(documento.original_file_name),
            content_type='application/pdf',
        )

    def destroy(self, request, *args, **kwargs):
        documento = self.get_object()
        if documento.original_file:
            documento.original_file.delete(save=False)
        if documento.signed_file:
            documento.signed_file.delete(save=False)
        documento.status = FirmadorDocumento.Estado.ELIMINADO
        documento.deleted_at = timezone.now()
        documento.keep_file = False
        documento.stored_bytes = 0
        documento.save(update_fields=['status', 'deleted_at', 'keep_file', 'stored_bytes', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class FirmadorCertificadoViewSet(viewsets.ModelViewSet):
    serializer_class = FirmadorCertificadoSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        workspace = get_or_create_workspace(self.request.user, active_empresa(self.request))
        return FirmadorCertificado.objects.filter(workspace=workspace, active=True)

    def create(self, request, *args, **kwargs):
        workspace = get_or_create_workspace(request.user, active_empresa(request))
        cert_file = request.FILES.get('certificate')
        password = request.data.get('certificate_password', '')
        alias = (request.data.get('alias') or '').strip()

        if not cert_file:
            return Response({'certificate': 'Este campo es requerido.'}, status=status.HTTP_400_BAD_REQUEST)
        if not password:
            return Response({'certificate_password': 'Ingresa la clave del certificado.'}, status=status.HTTP_400_BAD_REQUEST)
        if workspace.certificados.filter(active=True).count() >= 2:
            return Response({'detail': 'Puedes almacenar hasta 2 certificados digitales.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_certificate_upload(cert_file)
            content = cert_file.read()
            info = parse_and_encrypt_certificate(content, password)
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0] if hasattr(exc, 'messages') else str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if info.expires_at <= timezone.now():
            return Response({'detail': 'El certificado esta vencido.'}, status=status.HTTP_400_BAD_REQUEST)

        if FirmadorCertificado.objects.filter(workspace=workspace, fingerprint=info.fingerprint, active=True).exists():
            return Response({'detail': 'Este certificado ya fue cargado.'}, status=status.HTTP_400_BAD_REQUEST)

        certificado = FirmadorCertificado.objects.create(
            workspace=workspace,
            user=request.user,
            alias=alias or getattr(cert_file, 'name', '') or 'Certificado digital',
            original_file_name=getattr(cert_file, 'name', '') or 'certificado.p12',
            encrypted_content=info.encrypted_content,
            file_size=len(content),
            fingerprint=info.fingerprint,
            subject=info.subject,
            issuer=info.issuer,
            expires_at=info.expires_at,
        )
        return Response(self.get_serializer(certificado).data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        certificado = self.get_object()
        certificado.active = False
        certificado.save(update_fields=['active', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


def _is_super_admin_user(user):
    return bool(user and user.is_authenticated and is_platform_user(user, 'firmador'))


class FirmadorAdminWorkspaceViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        if not _is_super_admin_user(self.request.user):
            return FirmadorWorkspace.objects.none()
        qs = (
            FirmadorWorkspace.objects
            .select_related('owner_user', 'empresa', 'solicitud_firma')
            .annotate(
                documentos_count=Count('documentos', filter=~Q(documentos__status=FirmadorDocumento.Estado.ELIMINADO), distinct=True),
                certificados_count=Count('certificados', filter=Q(certificados__active=True), distinct=True),
            )
            .order_by('-created_at')
        )
        if not is_global_platform_user(self.request.user):
            empresa = active_empresa(self.request)
            if not empresa:
                return qs.none()
            qs = qs.filter(empresa=empresa)
        search = (self.request.query_params.get('search') or '').strip()
        estado = (self.request.query_params.get('estado') or '').strip().lower()
        tipo = (self.request.query_params.get('tipo') or '').strip()
        if search:
            qs = qs.filter(
                Q(nombre__icontains=search)
                | Q(email__icontains=search)
                | Q(identificacion__icontains=search)
                | Q(owner_user__email__icontains=search)
                | Q(owner_user__first_name__icontains=search)
                | Q(owner_user__last_name__icontains=search)
            )
        if estado == 'activo':
            qs = qs.filter(activo=True, owner_user__is_active=True)
        elif estado == 'inactivo':
            qs = qs.filter(Q(activo=False) | Q(owner_user__is_active=False))
        if tipo:
            qs = qs.filter(tipo=tipo)
        return qs

    def get_serializer_class(self):
        if self.action in ('partial_update', 'update'):
            return FirmadorAdminWorkspaceUpdateSerializer
        if self.action == 'retrieve':
            return FirmadorAdminWorkspaceDetailSerializer
        return FirmadorAdminWorkspaceListSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not _is_super_admin_user(request.user):
            self.permission_denied(request, message='No tienes permiso para administrar el firmador.')

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        detail_serializer = FirmadorAdminWorkspaceDetailSerializer(instance, context=self.get_serializer_context())
        return Response(detail_serializer.data)

    @action(detail=True, methods=['post'], url_path='marcar-principal')
    def marcar_principal(self, request, pk=None):
        workspace = self.get_object()
        with transaction.atomic():
            FirmadorWorkspace.objects.filter(owner_user=workspace.owner_user).exclude(pk=workspace.pk).update(is_primary=False)
            workspace.is_primary = True
            workspace.activo = True
            workspace.save(update_fields=['is_primary', 'activo', 'updated_at'])
        serializer = FirmadorAdminWorkspaceDetailSerializer(workspace, context=self.get_serializer_context())
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='metricas')
    def metricas(self, request):
        qs = self.get_queryset()
        workspace_ids = qs.values('id')
        documentos = FirmadorDocumento.objects.filter(workspace_id__in=workspace_ids).exclude(status=FirmadorDocumento.Estado.ELIMINADO)
        certificados = FirmadorCertificado.objects.filter(workspace_id__in=workspace_ids, active=True)
        return Response({
            'workspaces': qs.count(),
            'workspaces_activos': qs.filter(activo=True, owner_user__is_active=True).count(),
            'documentos': documentos.count(),
            'documentos_qr': documentos.filter(signature_type=FirmadorDocumento.TipoFirma.QR).count(),
            'certificados': certificados.count(),
            'storage_bytes': documentos.filter(keep_file=True, deleted_at__isnull=True).aggregate(total=Sum('stored_bytes')).get('total') or 0,
        })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def perfil_firmador(request):
    workspace = get_or_create_workspace(request.user, active_empresa(request))
    return Response(FirmadorWorkspaceSerializer(workspace).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def firmar_documento(request):
    workspace = get_or_create_workspace(request.user, active_empresa(request))
    pdf_file = request.FILES.get('pdf')
    cert_file = request.FILES.get('certificate')
    certificate_id = request.data.get('certificate_id')
    password = request.data.get('certificate_password', '')
    keep_file = str(request.data.get('keep_file', 'false')).lower() in ('true', '1', 'yes', 'on')
    visible_signature = str(request.data.get('visible_signature', 'false')).lower() in ('true', '1', 'yes', 'on')
    show_date = str(request.data.get('show_date', 'true')).lower() in ('true', '1', 'yes', 'on')
    signature_type = (request.data.get('signature_type') or FirmadorDocumento.TipoFirma.AVANZADA).strip().upper()
    signature_type_aliases = {
        'ADVANCED': FirmadorDocumento.TipoFirma.AVANZADA,
        'AVANZADO': FirmadorDocumento.TipoFirma.AVANZADA,
        'VISIBLE': FirmadorDocumento.TipoFirma.AVANZADA,
        'QRCODE': FirmadorDocumento.TipoFirma.QR,
        'CODIGO_QR': FirmadorDocumento.TipoFirma.QR,
        'CODIGO QR': FirmadorDocumento.TipoFirma.QR,
    }
    signature_type = signature_type_aliases.get(signature_type, signature_type)
    if signature_type not in FirmadorDocumento.TipoFirma.values:
        signature_type = FirmadorDocumento.TipoFirma.AVANZADA
    if signature_type == FirmadorDocumento.TipoFirma.SIMPLE:
        visible_signature = False
    if signature_type == FirmadorDocumento.TipoFirma.QR:
        visible_signature = True
        keep_file = True
    signature_page = max(_int_param(request.data, 'signature_page', 1), 1)
    signature_x = max(0, min(95, _float_param(request.data, 'signature_x', 6)))
    signature_y = max(0, min(95, _float_param(request.data, 'signature_y', 72)))
    signature_width = max(8, min(95, _float_param(request.data, 'signature_width', 36)))
    signature_height = max(6, min(50, _float_param(request.data, 'signature_height', 10)))
    placements_raw = request.data.get('signature_placements')
    if placements_raw:
        if not visible_signature:
            return Response({'detail': 'Las firmas repetidas requieren una marca visible por cada firma.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            placements = json.loads(placements_raw)
            if not isinstance(placements, list) or not 2 <= len(placements) <= 5:
                raise ValueError
            for placement in placements:
                if not isinstance(placement, dict) or not all(key in placement for key in ('page', 'x', 'y', 'width', 'height')):
                    raise ValueError
                page = int(placement['page'])
                x, y, width, height = (float(placement[key]) for key in ('x', 'y', 'width', 'height'))
                if page < 1 or not (0 <= x <= 95 and 0 <= y <= 95 and 8 <= width <= 95 and 6 <= height <= 50 and x + width <= 100 and y + height <= 100):
                    raise ValueError
        except (ValueError, TypeError, OverflowError):
            return Response({'detail': 'Define entre 2 y 5 ubicaciones válidas para las firmas.'}, status=status.HTTP_400_BAD_REQUEST)
    else:
        placements = [{'page': signature_page, 'x': signature_x, 'y': signature_y, 'width': signature_width, 'height': signature_height}]
    reason = request.data.get('reason', 'Firmado electrónicamente')
    location = request.data.get('location', 'Ecuador')
    retention_days = int(request.data.get('retention_days') or workspace.default_retention_days)
    retention_days = min(max(retention_days, 1), workspace.max_retention_days)

    if not pdf_file:
        return Response({'pdf': 'Este campo es requerido.'}, status=status.HTTP_400_BAD_REQUEST)
    certificado = None
    if certificate_id:
        certificado = FirmadorCertificado.objects.filter(id=certificate_id, workspace=workspace, active=True).first()
        if not certificado:
            return Response({'certificate_id': 'El certificado seleccionado no existe.'}, status=status.HTTP_400_BAD_REQUEST)
        if certificado.expires_at <= timezone.now():
            return Response({'certificate_id': 'El certificado seleccionado esta vencido.'}, status=status.HTTP_400_BAD_REQUEST)

        cert_file = ContentFile(decrypt_certificate(bytes(certificado.encrypted_content)), name=certificado.original_file_name)

    if not cert_file:
        return Response({'certificate': 'Este campo es requerido.'}, status=status.HTTP_400_BAD_REQUEST)
    if not password:
        return Response({'certificate_password': 'Ingresa la clave del certificado.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        validate_pdf_upload(pdf_file, workspace.max_file_size_bytes)
        validate_certificate_upload(cert_file)
    except DjangoValidationError as exc:
        return Response({'detail': exc.messages[0] if hasattr(exc, 'messages') else str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    prior_signatures = inspect_signed_pdf(pdf_file)
    if prior_signatures['has_signatures'] and (
        prior_signatures['error'] or any(not item['intact'] for item in prior_signatures['signatures'])
    ):
        return Response(
            {'detail': 'El PDF contiene firmas previas cuya integridad no se pudo confirmar. No se agregó una nueva firma.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if workspace.monthly_signatures_used() >= workspace.monthly_signature_limit:
        return Response({'detail': 'Alcanzaste el límite mensual de documentos firmados.'}, status=status.HTTP_402_PAYMENT_REQUIRED)

    estimated_signed_size = pdf_file.size * 2
    projected_storage = workspace.active_storage_bytes() + (estimated_signed_size if keep_file else 0)
    if keep_file and projected_storage > workspace.max_storage_bytes:
        return Response({'detail': 'No tienes espacio suficiente para guardar este documento. Actualiza tu plan o descarga sin guardar.'}, status=status.HTTP_402_PAYMENT_REQUIRED)

    documento = FirmadorDocumento.objects.create(
        workspace=workspace,
        user=request.user,
        certificado=certificado,
        original_file_name=getattr(pdf_file, 'name', '') or 'documento.pdf',
        original_size=pdf_file.size,
        keep_file=keep_file,
        retention_days=retention_days if keep_file else 0,
        expires_at=timezone.now() + timedelta(days=retention_days) if keep_file else None,
        certificado_origen=FirmadorDocumento.CertificadoOrigen.GUARDADO if certificado else FirmadorDocumento.CertificadoOrigen.TEMPORAL,
        signature_type=signature_type,
        signature_page=signature_page,
        signature_x=round(signature_x),
        signature_y=round(signature_y),
        signature_width=round(signature_width),
        signature_height=round(signature_height),
        reason=reason,
        location=location,
        visible_signature=visible_signature,
    )

    try:
        current_pdf = pdf_file
        first_original_hash = ''
        for placement in placements:
            page = int(placement['page'])
            result = sign_pdf_with_pkcs12(
                pdf_file=current_pdf,
                certificate_file=cert_file,
                certificate_password=password,
                reason=reason,
                location=location,
                visible_signature=visible_signature,
                show_date=show_date,
                signature_page=page,
                signature_box=_signature_box_from_percent(current_pdf, page, float(placement['x']), float(placement['y']), float(placement['width']), float(placement['height'])) if visible_signature else None,
                signature_type=signature_type,
                qr_url=(
                    f"{(getattr(settings, 'FIRMADOR_PUBLIC_BASE_URL', '') or 'https://firmador.of1solutions.com').rstrip('/')}"
                    f"/firmador/validar?documento={documento.id}&token={_document_validation_token(documento.id)}"
                ),
            )
            if not first_original_hash:
                first_original_hash = result.original_hash
            current_pdf = ContentFile(result.content, name=getattr(pdf_file, 'name', 'documento.pdf'))
        documento.original_hash = first_original_hash
        documento.signed_hash = result.signed_hash
        documento.signed_file_name = result.signed_file_name
        documento.signed_size = len(result.content)
        if keep_file and workspace.active_storage_bytes() + documento.original_size + documento.signed_size > workspace.max_storage_bytes:
            documento.status = FirmadorDocumento.Estado.ERROR
            documento.error_message = 'No tienes espacio suficiente para guardar este documento.'
            documento.save(update_fields=['original_hash', 'signed_hash', 'signed_file_name', 'signed_size', 'status', 'error_message', 'updated_at'])
            return Response(
                {'detail': 'No tienes espacio suficiente para guardar este documento. Actualiza tu plan o descarga sin guardar.'},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )
        if keep_file:
            pdf_file.seek(0)
            documento.original_file.save(documento.original_file_name, pdf_file, save=False)
            documento.signed_file.save(result.signed_file_name, ContentFile(result.content), save=False)
            documento.stored_bytes = documento.original_size + documento.signed_size
        documento.status = FirmadorDocumento.Estado.FIRMADO
        documento.save()
    except Exception as exc:
        logger.exception('Error firmando PDF. workspace_id=%s documento_id=%s', workspace.id, documento.id)
        documento.status = FirmadorDocumento.Estado.ERROR
        if isinstance(exc, DjangoValidationError):
            message = exc.messages[0] if hasattr(exc, 'messages') else str(exc)
        else:
            message = str(exc)
        documento.error_message = message
        documento.save(update_fields=['status', 'error_message', 'updated_at'])
        return Response({'detail': message}, status=status.HTTP_400_BAD_REQUEST)

    response = HttpResponse(result.content, content_type='application/pdf')
    response['Content-Disposition'] = content_disposition_header(True, result.signed_file_name)
    response['X-Firmador-Document-Id'] = str(documento.id)
    response['X-Firmador-Keep-File'] = 'true' if keep_file else 'false'
    response['X-Firmador-Signature-Count'] = str(len(placements))
    return response


@api_view(['GET'])
@permission_classes([])
def validar_documento_publico(request, pk):
    token = request.query_params.get('token', '')
    token_valid = _is_valid_document_token(pk, token)
    if not token_valid:
        return Response(
            {'registered': False, 'token_valid': False, 'detail': 'El enlace de validacion no es valido.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    documento = FirmadorDocumento.objects.filter(pk=pk).first()
    if not documento:
        return Response(
            {'registered': False, 'token_valid': True, 'detail': 'No se encontro el documento.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    return Response(_public_document_payload(documento, token_valid=True, request=request))


@api_view(['GET'])
@permission_classes([])
def descargar_documento_publico(request, pk):
    token = request.query_params.get('token', '')
    if not _is_valid_document_token(pk, token):
        return Response({'detail': 'El enlace de descarga no es valido.'}, status=status.HTTP_403_FORBIDDEN)

    documento = FirmadorDocumento.objects.filter(pk=pk).first()
    if not documento:
        raise Http404

    payload = _public_document_payload(documento, token_valid=True, request=request)
    if not payload['file_available'] or not documento.signed_file:
        return Response({'detail': 'El documento no esta disponible para descarga.'}, status=status.HTTP_404_NOT_FOUND)

    return FileResponse(
        documento.signed_file.open('rb'),
        as_attachment=True,
        filename=documento.signed_file_name or build_signed_pdf_filename(documento.original_file_name),
        content_type='application/pdf',
    )


@api_view(['POST'])
@permission_classes([])
@parser_classes([MultiPartParser, FormParser])
def validar_documentos_pdf(request):
    is_authenticated = bool(request.user and request.user.is_authenticated)
    workspace = get_or_create_workspace(request.user, active_empresa(request)) if is_authenticated else None
    max_file_size = workspace.max_file_size_bytes if workspace else _default_limit('FIRMADOR_MAX_FILE_SIZE_BYTES', 25)
    files = request.FILES.getlist('documents') or request.FILES.getlist('pdfs') or request.FILES.getlist('files')
    if not files and request.FILES.get('document'):
        files = [request.FILES.get('document')]
    if not files:
        return Response({'documents': 'Sube al menos un PDF firmado.'}, status=status.HTTP_400_BAD_REQUEST)
    if len(files) > 10:
        return Response({'documents': 'Puedes validar hasta 10 documentos por vez.'}, status=status.HTTP_400_BAD_REQUEST)

    results = []
    for file in files:
        try:
            validate_pdf_upload(file, max_file_size)
            inspected = inspect_signed_pdf(file)
            document = FirmadorDocumento.objects.filter(signed_hash=inspected['sha256']).first()
            inspected['of1_registered'] = bool(document)
            inspected['of1_document'] = _public_document_payload(document, token_valid=False) if document else None
            if is_authenticated and document and document.signed_file and workspace and (
                document.workspace_id == workspace.id
                or is_platform_user(request.user, 'firmador')
            ):
                inspected['download_url'] = request.build_absolute_uri(f'/api/firmador/documentos/{document.id}/descargar/')
            results.append(inspected)
        except DjangoValidationError as exc:
            results.append({
                'file_name': getattr(file, 'name', '') or 'documento.pdf',
                'file_size': getattr(file, 'size', 0),
                'sha256': '',
                'has_signatures': False,
                'signature_count': 0,
                'signatures': [],
                'validation_available': False,
                'of1_registered': False,
                'of1_document': None,
                'error': exc.messages[0] if hasattr(exc, 'messages') else str(exc),
            })
    return Response({'results': results})
