from rest_framework import viewsets, filters, status
from rest_framework.views import APIView
from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.parsers import JSONParser
from django.core.exceptions import ValidationError
from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from .models import IntentoPagoPlan, Pago, PlanSuscripcion, Suscripcion, ModuloPermiso, ModuloSistema, SeccionModulo, MODULOS_BASE, get_todos_modulos_codigos
from .serializers import PagoSerializer, PlanSuscripcionSerializer, SuscripcionSerializer, ModuloPermisoSerializer, ModuloSistemaSerializer, SeccionModuloSerializer
from apps.core.permissions import IsCompanyAdminOrPlatform, is_global_platform_user, is_platform_user
from apps.core.tenant import active_empresa
from .pagoplux import aplicar_webhook_pago_plan, webhook_autenticado, referencia_pago
from apps.pagos.fees import quote_processing_charge
from apps.pagos.models import PagoOnline
from apps.firmas.services.payphone_service import _payphone_settings, _money_to_cents, _phone, PayPhoneConfigurationError
import requests


def _is_super_admin(user):
    return is_platform_user(user, 'suscripciones')


def _is_catalog_admin(user):
    """Los planes y módulos son catálogo global de OF1 Solutions."""
    return is_global_platform_user(user)


TENANT_BLOCKED_MODULES = {'firmas_electronicas'}


def _tenant_visible_modules(codigos):
    return [codigo for codigo in codigos if codigo not in TENANT_BLOCKED_MODULES]


class PlanSuscripcionViewSet(viewsets.ModelViewSet):
    """Planes de suscripción. Lectura pública; escritura solo SUPER_ADMIN."""
    serializer_class = PlanSuscripcionSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['activo']
    search_fields = ['nombre']
    ordering_fields = ['precio', 'nombre']
    ordering = ['precio']

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [AllowAny()]
        return [IsAuthenticated()]

    @action(detail=True, methods=['get'], url_path='cotizacion-pago')
    def cotizacion_pago(self, request, pk=None):
        plan = self.get_object()
        if not plan.activo or plan.precio <= 0:
            return Response({'detail': 'Plan de pago no disponible.'}, status=status.HTTP_404_NOT_FOUND)
        result = {'precio_base': str(plan.precio)}
        for provider, rate in (('payphone', settings.PAYPHONE_CARD_FEE_PERCENT),
                               ('pagoplux', settings.PAGOPLUX_CARD_FEE_PERCENT)):
            try:
                fee, fee_tax, total = quote_processing_charge(plan.precio, rate, settings.PAYMENT_PROCESSING_FEE_VAT_PERCENT)
            except ValueError:
                return Response({'detail': 'Tarifas de pasarela no configuradas.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            result[provider] = {'processing_fee': str(fee), 'processing_fee_tax': str(fee_tax), 'total': str(total)}
        return Response(result)

    def get_queryset(self):
        # Escritura ve todos; lectura pública solo los activos
        if self.action in ('list', 'retrieve') and not (
            self.request.user.is_authenticated and _is_catalog_admin(self.request.user)
        ):
            return PlanSuscripcion.objects.filter(activo=True)
        return PlanSuscripcion.objects.all()

    def create(self, request, *args, **kwargs):
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    # ── Permisos de módulos del plan ──────────────────────────────────────────
    @action(detail=True, methods=['get', 'put'], url_path='modulos')
    def modulos(self, request, pk=None):
        """
        GET  → Lista de códigos de módulo habilitados para este plan.
        PUT  → Reemplaza la lista completa. Body: { "modulos": ["facturacion", ...] }
        Solo SUPER_ADMIN.
        """
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        plan = self.get_object()
        if request.method == 'GET':
            codigos = list(
                ModuloPermiso.objects.filter(plan=plan).values_list('modulo', flat=True)
            )
            return Response({'plan_id': plan.id, 'modulos': codigos})
        # PUT — bulk replace
        ser = ModuloPermisoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        nuevos = set(_tenant_visible_modules(ser.validated_data['modulos']))
        ModuloPermiso.objects.filter(plan=plan).delete()
        ModuloPermiso.objects.bulk_create([
            ModuloPermiso(plan=plan, modulo=m) for m in nuevos
        ])
        return Response({'plan_id': plan.id, 'modulos': sorted(nuevos)})


class ModuloSistemaViewSet(viewsets.ModelViewSet):
    """Catálogo administrable de módulos/opciones. Solo SUPER_ADMIN."""
    serializer_class = ModuloSistemaSerializer
    permission_classes = [IsAuthenticated]
    queryset = ModuloSistema.objects.select_related('seccion').all().order_by('seccion__orden', 'grupo', 'orden', 'label')
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['activo', 'grupo', 'seccion']
    search_fields = ['codigo', 'label', 'ruta', 'grupo', 'seccion__nombre']
    ordering_fields = ['seccion__orden', 'grupo', 'orden', 'label', 'codigo']
    ordering = ['seccion__orden', 'grupo', 'orden', 'label']

    def get_permissions(self):
        return [IsAuthenticated()]

    def _require_super_admin(self, request):
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return None

    def list(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().retrieve(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        modulo = self.get_object()
        ModuloPermiso.objects.filter(modulo=modulo.codigo).delete()
        return super().destroy(request, *args, **kwargs)


class SeccionModuloViewSet(viewsets.ModelViewSet):
    """Temas principales del catálogo de módulos. Solo SUPER_ADMIN."""
    serializer_class = SeccionModuloSerializer
    permission_classes = [IsAuthenticated]
    queryset = SeccionModulo.objects.all().order_by('orden', 'nombre')
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['activo']
    search_fields = ['codigo', 'nombre']
    ordering_fields = ['orden', 'nombre', 'codigo']
    ordering = ['orden', 'nombre']

    def _require_super_admin(self, request):
        if not _is_catalog_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return None

    def list(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().retrieve(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        blocked = self._require_super_admin(request)
        if blocked:
            return blocked
        seccion = self.get_object()
        total_modulos = seccion.modulos.count()
        if total_modulos:
            return Response(
                {
                    'detail': (
                        f'No se puede eliminar el menú "{seccion.nombre}" porque tiene '
                        f'{total_modulos} submenú(s) asociado(s). Elimina o mueve primero esos submenús.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class SuscripcionViewSet(viewsets.ModelViewSet):
    """
    Suscripciones.
    - Usuarios normales: ven solo la de su empresa.
    - SUPER_ADMIN: ve todas + CRUD completo + acciones de estado.
    """
    serializer_class = SuscripcionSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['estado', 'plan', 'empresa']
    search_fields = ['empresa__razon_social', 'plan__nombre']
    ordering_fields = ['fecha_inicio', 'fecha_fin']
    ordering = ['-fecha_inicio']

    def get_queryset(self):
        user = self.request.user
        qs = Suscripcion.objects.select_related('plan', 'empresa')
        if _is_super_admin(user):
            if getattr(self.request, 'tenant', None):
                return qs.filter(empresa=getattr(self.request, 'tenant'))
            if not is_global_platform_user(user):
                return qs.none()
            empresa_id = self.request.query_params.get('empresa')
            if empresa_id:
                return qs.filter(empresa_id=empresa_id)
            return qs.all()
        empresa = active_empresa(self.request)
        if empresa:
            return qs.filter(empresa=empresa)
        return Suscripcion.objects.none()

    def create(self, request, *args, **kwargs):
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    # ── Endpoint para todos: suscripción vigente de mi empresa ─────────────────
    @action(detail=False, methods=['get'])
    def activa(self, request):
        """Devuelve la suscripción activa/vigente de la empresa del usuario."""
        empresa = active_empresa(request)
        if not empresa:
            return Response(None)
        suscripcion = (
            Suscripcion.objects
            .select_related('plan', 'empresa')
            .filter(empresa=empresa)
            .exclude(estado='CANCELADA')
            .order_by('-fecha_inicio')
            .first()
        )
        if not suscripcion:
            return Response(None)
        return Response(SuscripcionSerializer(suscripcion).data)

    @action(detail=False, methods=['get'], url_path='mis-pagos')
    def mis_pagos(self, request):
        empresa = active_empresa(request)
        if not empresa:
            return Response([])
        pagos = Pago.objects.filter(suscripcion__empresa=empresa).select_related('suscripcion').order_by('-fecha_creacion')[:100]
        return Response(PagoSerializer(pagos, many=True).data)

    @action(detail=False, methods=['post'], url_path='intentos-pago')
    @transaction.atomic
    def crear_intento_pago(self, request):
        empresa = active_empresa(request)
        if not empresa or not IsCompanyAdminOrPlatform().has_permission(request, self):
            return Response({'detail': 'Se requiere administración de la empresa activa.'}, status=status.HTTP_403_FORBIDDEN)
        proveedor = str(request.data.get('proveedor') or 'PAGOPLUX').upper()
        if proveedor not in ('PAGOPLUX', 'PAYPHONE'):
            return Response({'detail': 'Pasarela no disponible.'}, status=status.HTTP_400_BAD_REQUEST)
        if proveedor == 'PAGOPLUX' and (not settings.PAGOPLUX_PLANS_ENABLED or not all((settings.PAGOPLUX_REMAIL, settings.PAGOPLUX_RENAME,
                                                           settings.PAGOPLUX_WEBHOOK_USER, settings.PAGOPLUX_WEBHOOK_SECRET))):
            return Response({'detail': 'El cobro de planes aún no está configurado.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if proveedor == 'PAGOPLUX' and settings.PAGOPLUX_ENVIRONMENT not in ('sandbox', 'prod'):
            return Response({'detail': 'Ambiente PagoPlux no configurado.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if proveedor == 'PAYPHONE':
            if not settings.PAYPHONE_PLANS_ENABLED:
                return Response({'detail': 'PayPhone para planes no está habilitado.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            try:
                token, store_id, _timeout, currency = _payphone_settings()
            except PayPhoneConfigurationError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            if currency != 'USD':
                return Response({'detail': 'PayPhone debe operar en USD.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            plan_id = int(request.data.get('plan_id'))
        except (TypeError, ValueError):
            return Response({'detail': 'plan_id inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        plan = PlanSuscripcion.objects.filter(pk=plan_id, activo=True, precio__gt=0).first()
        if not plan:
            return Response({'detail': 'Plan de pago no disponible.'}, status=status.HTTP_404_NOT_FOUND)
        rate = settings.PAYPHONE_CARD_FEE_PERCENT if proveedor == 'PAYPHONE' else settings.PAGOPLUX_CARD_FEE_PERCENT
        try:
            fee, fee_tax, total = quote_processing_charge(plan.precio, rate, settings.PAYMENT_PROCESSING_FEE_VAT_PERCENT)
        except ValueError:
            return Response({'detail': 'Tarifas de pasarela no configuradas.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        expected_total = request.data.get('expected_total')
        if expected_total is not None:
            try:
                if Decimal(str(expected_total)) != total:
                    return Response({'detail': 'La cotización cambió. Actualiza el plan antes de pagar.'}, status=status.HTTP_409_CONFLICT)
            except (InvalidOperation, ValueError):
                return Response({'detail': 'expected_total inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        pending = IntentoPagoPlan.objects.filter(empresa=empresa, estado=IntentoPagoPlan.Estado.PENDIENTE).first()
        if pending:
            if pending.plan_id != plan.id or pending.proveedor != proveedor:
                return Response({'detail': 'Existe un pago pendiente. Espera su confirmación antes de cambiar de plan o pasarela.'}, status=status.HTTP_409_CONFLICT)
            pago_online = PagoOnline.objects.filter(client_transaction_id=str(pending.id)).first()
            if (pending.monto != total or not pago_online or pago_online.base_amount != plan.precio
                    or pago_online.processing_fee != fee or pago_online.processing_fee_tax != fee_tax):
                return Response({'detail': 'El importe del pago pendiente difiere de la cotización actual. Contacta soporte para conciliarlo.'}, status=status.HTTP_409_CONFLICT)
            intento = pending
        else:
            try:
                intento = IntentoPagoPlan.objects.create(empresa=empresa, plan=plan, monto=total, proveedor=proveedor)
            except IntegrityError:
                return Response({'detail': 'Existe un pago pendiente para esta empresa. Consulta su estado antes de iniciar otro.'}, status=status.HTTP_409_CONFLICT)
            pago_online = PagoOnline.objects.create(
                empresa=empresa, origen=PagoOnline.Origen.SUSCRIPCION,
                origen_id=str(plan.id), provider=proveedor,
                metodo=PagoOnline.Metodo.PAYPHONE if proveedor == 'PAYPHONE' else PagoOnline.Metodo.TARJETA_CREDITO,
                estado=PagoOnline.Estado.PENDING, currency='USD',
                base_amount=plan.precio, processing_fee=fee, processing_fee_tax=fee_tax,
                total_amount=total, client_transaction_id=str(intento.id),
            )
        resultado = {
            'id': str(intento.id), 'estado': intento.estado, 'monto': str(intento.monto),
            'precio_base': str(pago_online.base_amount), 'processing_fee': str(pago_online.processing_fee),
            'processing_fee_tax': str(pago_online.processing_fee_tax),
            'moneda': intento.moneda, 'proveedor': proveedor,
        }
        if proveedor == 'PAGOPLUX':
            resultado['pagoplux'] = {'remail': settings.PAGOPLUX_REMAIL, 'rename': settings.PAGOPLUX_RENAME,
                                     'environment': settings.PAGOPLUX_ENVIRONMENT}
        else:
            try:
                tax_rate = Decimal(str(settings.PAYPHONE_PLAN_TAX_RATE))
                if tax_rate < 0 or tax_rate > 100:
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                return Response({'detail': 'IVA de planes no configurado.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            taxable_base = (intento.monto / (Decimal('1') + tax_rate / Decimal('100'))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            tax_amount = intento.monto - taxable_base
            resultado['payphone'] = {
                'token': token, 'clientTransactionId': str(intento.id),
                'amount': _money_to_cents(intento.monto), 'amountWithTax': _money_to_cents(taxable_base),
                'tax': _money_to_cents(tax_amount), 'amountWithoutTax': 0, 'service': 0, 'tip': 0,
                'currency': 'USD', 'reference': f'Plan OF1 {plan.nombre}', 'lang': 'es',
                'defaultMethod': 'card', 'timeZone': -5, 'optionalParameter': str(intento.id),
                'email': request.user.email,
            }
            if store_id:
                resultado['payphone']['storeId'] = store_id
        return Response(resultado, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='intentos-pago/estado')
    def estado_intento_pago(self, request):
        empresa = active_empresa(request)
        if not empresa:
            return Response({'detail': 'Empresa requerida.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            intento = IntentoPagoPlan.objects.filter(pk=request.query_params.get('id'), empresa=empresa).first()
        except (ValueError, ValidationError):
            intento = None
        if not intento:
            return Response({'detail': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({'id': str(intento.id), 'estado': intento.estado, 'suscripcion_id': intento.suscripcion_id})


    # ── Resumen general para el panel SUPER_ADMIN ──────────────────────────────
    @action(detail=False, methods=['get'], url_path='resumen-admin')
    def resumen_admin(self, request):
        """
        Vista consolidada: cada empresa con su suscripción más reciente.
        Solo accesible por SUPER_ADMIN.
        """
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)

        from apps.empresas.models import Empresa
        # Un rol de plataforma acotado puede consultar únicamente el tenant
        # activo; solo ADMIN_GLOBAL/SUPER_ADMIN puede ver el consolidado.
        empresa_activa = active_empresa(request)
        if empresa_activa:
            empresas = Empresa.objects.filter(pk=empresa_activa.pk).order_by('razon_social')
        elif not is_global_platform_user(request.user):
            return Response(
                {'detail': 'Seleccione una empresa activa para consultar este resumen.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        else:
            empresas = Empresa.objects.all().order_by('razon_social')

        resultado = []
        for emp in empresas:
            sus = (
                Suscripcion.objects
                .filter(empresa=emp)
                .exclude(estado='CANCELADA')
                .select_related('plan')
                .order_by('-fecha_inicio')
                .first()
            )
            resultado.append({
                'empresa_id': emp.id,
                'empresa_ruc': emp.ruc,
                'empresa_nombre': emp.razon_social,
                'empresa_activa': emp.activa,
                'suscripcion': SuscripcionSerializer(sus).data if sus else None,
            })

        return Response(resultado)

    # ── SUPER_ADMIN: crear período de prueba para una empresa ─────────────────
    @action(detail=False, methods=['post'], url_path='crear-trial')
    def crear_trial(self, request):
        """
        Crea una suscripción en estado PRUEBA (30 días) para una empresa.
        Requiere: { empresa_id, plan_id, dias_prueba (opcional, default 30) }
        Solo SUPER_ADMIN.
        """
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)

        from apps.empresas.models import Empresa
        empresa_id = request.data.get('empresa_id')
        plan_id = request.data.get('plan_id')
        dias = int(request.data.get('dias_prueba', 30))

        if not empresa_id or not plan_id:
            return Response({'error': 'empresa_id y plan_id son requeridos.'}, status=status.HTTP_400_BAD_REQUEST)

        empresa_activa = active_empresa(request)
        if empresa_activa and str(empresa_id) != str(empresa_activa.id):
            return Response(
                {'detail': 'La empresa indicada no coincide con el contexto activo.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not empresa_activa and not is_global_platform_user(request.user):
            return Response(
                {'detail': 'Seleccione una empresa activa antes de crear la suscripción.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            empresa = Empresa.objects.get(id=empresa_id)
            plan = PlanSuscripcion.objects.get(id=plan_id)
        except (Empresa.DoesNotExist, PlanSuscripcion.DoesNotExist) as e:
            return Response({'error': str(e)}, status=status.HTTP_404_NOT_FOUND)

        # Cancelar suscripción anterior si existe
        Suscripcion.objects.filter(
            empresa=empresa,
            estado__in=['ACTIVA', 'PRUEBA', 'SUSPENDIDA']
        ).update(estado='CANCELADA')

        ahora = timezone.now()
        suscripcion = Suscripcion.objects.create(
            empresa=empresa,
            plan=plan,
            fecha_inicio=ahora,
            fecha_fin=ahora + timedelta(days=dias),
            fecha_proximo_pago=ahora + timedelta(days=dias),
            estado=Suscripcion.EstadoChoices.PRUEBA,
            auto_renovar=False,
        )
        # Reactivar la empresa si estaba inactiva
        empresa.activa = True
        empresa.save(update_fields=['activa'])

        return Response(SuscripcionSerializer(suscripcion).data, status=status.HTTP_201_CREATED)

    # ── SUPER_ADMIN: activar suscripción ──────────────────────────────────────
    @action(detail=True, methods=['post'])
    def activar(self, request, pk=None):
        """Activa una suscripción (PRUEBA → ACTIVA). Solo SUPER_ADMIN."""
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        suscripcion = self.get_object()
        suscripcion.estado = Suscripcion.EstadoChoices.ACTIVA
        suscripcion.save(update_fields=['estado'])
        suscripcion.empresa.activa = True
        suscripcion.empresa.save(update_fields=['activa'])
        return Response(SuscripcionSerializer(suscripcion).data)

    # ── SUPER_ADMIN: suspender ────────────────────────────────────────────────
    @action(detail=True, methods=['post'])
    def suspender(self, request, pk=None):
        """Suspende una suscripción y desactiva la empresa. Solo SUPER_ADMIN."""
        if not _is_super_admin(request.user):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        suscripcion = self.get_object()
        suscripcion.suspender()
        suscripcion.empresa.activa = False
        suscripcion.empresa.save(update_fields=['activa'])
        return Response(SuscripcionSerializer(suscripcion).data)

    # ── Renovación manual de plataforma ─────────────────────────────────────
    @action(detail=True, methods=['post'])
    def renovar(self, request, pk=None):
        if not _is_super_admin(request.user):
            return Response({'detail': 'La renovación requiere un cobro confirmado o gestión autorizada de OF1.'}, status=status.HTTP_403_FORBIDDEN)
        suscripcion = self.get_object()
        try:
            suscripcion.renovar()
            suscripcion.empresa.activa = True
            suscripcion.empresa.save(update_fields=['activa'])
            return Response(SuscripcionSerializer(suscripcion).data)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    # ── Cancelar ──────────────────────────────────────────────────────────────
    @action(detail=True, methods=['post'])
    def cancelar(self, request, pk=None):
        if not IsCompanyAdminOrPlatform().has_permission(request, self):
            return Response({'detail': 'Se requiere administración de la empresa activa.'}, status=status.HTTP_403_FORBIDDEN)
        suscripcion = self.get_object()
        suscripcion.cancelar()
        return Response(SuscripcionSerializer(suscripcion).data)

    # ── Cambiar plan (empresa admin) ───────────────────────────────────────────
    @action(detail=False, methods=['post'], url_path='cambiar-plan')
    def cambiar_plan(self, request):
        """
        Cambia el plan de la suscripción activa de la empresa del usuario.
        Requiere: { plan_id }
        Crea una nueva suscripción con el plan elegido (duración según el plan).
        """
        empresa = active_empresa(request)
        if not empresa:
            return Response(None)
        if not IsCompanyAdminOrPlatform().has_permission(request, self):
            return Response({'detail': 'Se requiere administración de la empresa activa.'}, status=status.HTTP_403_FORBIDDEN)

        plan_id = request.data.get('plan_id')
        if not plan_id:
            return Response({'error': 'plan_id es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            plan = PlanSuscripcion.objects.get(id=plan_id, activo=True)
        except PlanSuscripcion.DoesNotExist:
            return Response({'error': 'Plan no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if plan.precio > 0:
            return Response(
                {'detail': 'El cambio a un plan de pago requiere confirmación del cobro. El checkout de planes está en preparación.'},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # Cancelar suscripciones activas anteriores
        Suscripcion.objects.filter(
            empresa=empresa,
            estado__in=['ACTIVA', 'PRUEBA', 'SUSPENDIDA', 'VENCIDA'],
        ).update(estado='CANCELADA')

        ahora = timezone.now()
        dias = plan.get_dias_periodo()
        nueva = Suscripcion.objects.create(
            empresa=empresa,
            plan=plan,
            fecha_inicio=ahora,
            fecha_fin=ahora + timedelta(days=dias),
            fecha_proximo_pago=ahora + timedelta(days=dias),
            estado=Suscripcion.EstadoChoices.ACTIVA,
            auto_renovar=False,
        )
        empresa.activa = True
        empresa.save(update_fields=['activa'])

        return Response(SuscripcionSerializer(nueva).data, status=status.HTTP_201_CREATED)

    # ── Toggle auto-renovar ───────────────────────────────────────────────────
    @action(detail=False, methods=['post'], url_path='toggle-auto-renovar')
    def toggle_auto_renovar(self, request):
        if not IsCompanyAdminOrPlatform().has_permission(request, self):
            return Response({'detail': 'Se requiere administración de la empresa activa.'}, status=status.HTTP_403_FORBIDDEN)
        empresa = active_empresa(request)
        if not empresa:
            return Response(None)

        suscripcion = (
            Suscripcion.objects
            .filter(empresa=empresa)
            .exclude(estado='CANCELADA')
            .order_by('-fecha_inicio')
            .first()
        )
        if not suscripcion:
            return Response({'detail': 'No hay suscripción activa.'}, status=status.HTTP_404_NOT_FOUND)

        enabled = request.data.get('enabled')
        if enabled is None or enabled is True or str(enabled).lower() == 'true':
            return Response(
                {'detail': 'La renovación automática estará disponible al conectar un método de cobro confirmado.'},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        suscripcion.auto_renovar = False
        suscripcion.save(update_fields=['auto_renovar'])

        return Response(SuscripcionSerializer(suscripcion).data)


# ── Endpoints funcionales (no ViewSet) ────────────────────────────────────────

class PagoPluxPlanWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    def post(self, request):
        if not settings.PAGOPLUX_PLANS_ENABLED:
            return Response({'detail': 'Pasarela deshabilitada.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if not webhook_autenticado(request.headers.get('Authorization', '')):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            intento, aplicado = aplicar_webhook_pago_plan(request.data)
        except IntentoPagoPlan.DoesNotExist:
            return Response({'detail': 'Referencia desconocida.'}, status=status.HTTP_404_NOT_FOUND)
        except (ValueError, IntegrityError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(intento.id), 'estado': intento.estado, 'aplicado': aplicado})


class PagoPluxWebhookView(APIView):
    """Entrada única para el URL Hook configurado en el comercio."""
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    def post(self, request):
        if not webhook_autenticado(request.headers.get('Authorization', '')):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        referencia = referencia_pago(request.data)
        from apps.firmas.models import FirmaPagoElectronico
        try:
            if referencia.startswith('FIRMA-PLUX-'):
                if not settings.PAGOPLUX_SIGNATURES_ENABLED:
                    return Response({'detail': 'Pasarela deshabilitada.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
                from apps.firmas.services.pagoplux_service import aplicar_webhook_firma
                payment, aplicado = aplicar_webhook_firma(request.data)
                return Response({'id': payment.id, 'estado': payment.status, 'aplicado': aplicado})
            if not settings.PAGOPLUX_PLANS_ENABLED:
                return Response({'detail': 'Pasarela deshabilitada.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            intento, aplicado = aplicar_webhook_pago_plan(request.data)
            return Response({'id': str(intento.id), 'estado': intento.estado, 'aplicado': aplicado})
        except (IntentoPagoPlan.DoesNotExist, FirmaPagoElectronico.DoesNotExist):
            return Response({'detail': 'Referencia desconocida.'}, status=status.HTTP_404_NOT_FOUND)
        except (ValueError, IntegrityError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class PayPhonePlanConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        empresa = active_empresa(request)
        if not empresa or not IsCompanyAdminOrPlatform().has_permission(request, self):
            return Response({'detail': 'No autorizado.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            intento = IntentoPagoPlan.objects.filter(pk=request.data.get('clientTransactionId'), empresa=empresa, proveedor='PAYPHONE').first()
        except (ValueError, ValidationError):
            intento = None
        if not intento:
            return Response({'detail': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            provider_id = int(request.data.get('id'))
            token, _store, timeout, currency = _payphone_settings()
        except (TypeError, ValueError, PayPhoneConfigurationError):
            return Response({'detail': 'Confirmación inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            confirmation = requests.post(settings.PAYPHONE_CONFIRM_URL, json={'id': provider_id, 'clientTxId': str(intento.id)},
                                         headers={'Authorization': f'Bearer {token}'}, timeout=timeout)
            confirmation.raise_for_status()
            data = confirmation.json()
        except (requests.RequestException, ValueError):
            return Response({'detail': 'PayPhone no pudo confirmar el pago.'}, status=status.HTTP_502_BAD_GATEWAY)
        state = str(data.get('status') or data.get('transactionStatus') or data.get('state') or '').upper()
        amount = data.get('amount')
        if state not in ('APPROVED', 'PAID', 'SUCCESS', '3') and data.get('statusCode') != 3:
            return Response({'detail': 'PayPhone no aprobó la transacción.'}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        try:
            amount_matches = int(amount) == _money_to_cents(intento.monto)
        except (TypeError, ValueError):
            amount_matches = False
        provider_client_id = data.get('clientTransactionId') or data.get('clientTxId')
        if not amount_matches or currency != 'USD' or (provider_client_id and str(provider_client_id) != str(intento.id)):
            return Response({'detail': 'El monto confirmado no coincide.'}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        try:
            applied, created = aplicar_webhook_pago_plan({'state': 'PAGADO', 'extras': str(intento.id),
                'amount': str(intento.monto), 'id_transaccion': str(provider_id)}, proveedor='PAYPHONE')
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(applied.id), 'estado': applied.estado, 'aplicado': created})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def catalogo_modulos(request):
    """Devuelve el catálogo completo de módulos disponibles en el sistema."""
    try:
        modulos = list(
            ModuloSistema.objects
            .select_related('seccion')
            .filter(activo=True)
            .order_by('seccion__orden', 'grupo', 'orden', 'label')
        )
    except Exception:
        modulos = []
    if modulos:
        return Response(ModuloSistemaSerializer(modulos, many=True).data)
    return Response([{**m, 'activo': m.get('activo', True), 'external': m.get('external', False)} for m in MODULOS_BASE])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mis_modulos(request):
    """
    Devuelve la lista de módulos a los que el usuario actual tiene acceso,
    basado en el plan de suscripción activo de su empresa.
    - SUPER_ADMIN: acceso a todos los módulos.
    - Empresa sin suscripción activa: lista vacía.
    """
    user = request.user
    if is_platform_user(user, 'modules'):
        return Response({'modulos': _tenant_visible_modules(get_todos_modulos_codigos())})

    empresa = active_empresa(request)
    if not empresa:
        return Response({'modulos': []})

    suscripcion = (
        Suscripcion.objects
        .filter(empresa=empresa, estado__in=['ACTIVA', 'PRUEBA'])
        .select_related('plan')
        .order_by('-fecha_inicio')
        .first()
    )
    if not suscripcion:
        return Response({'modulos': []})

    # Durante el período de prueba el usuario accede a todo
    if suscripcion.estado == 'PRUEBA':
        return Response({'modulos': _tenant_visible_modules(get_todos_modulos_codigos())})

    codigos = _tenant_visible_modules(list(
        ModuloPermiso.objects.filter(plan=suscripcion.plan).values_list('modulo', flat=True)
    ))
    return Response({'modulos': codigos})
