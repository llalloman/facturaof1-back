"""
Declaraciones SRI — Form 104 (IVA), Form 103 (Retenciones) y ATS.

Endpoints de solo lectura computan datos en tiempo real.
Endpoints de gestión permiten crear/guardar/marcar como presentada una declaración.
"""
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status

from apps.core.permissions import IsAuthenticated, IsTenantUser, user_has_module_access
from apps.core.tenant import active_empresa

from .models import DeclaracionMensual
from .serializers import DeclaracionMensualSerializer, MarcarPresentadaSerializer
from .services import calcular_form104, calcular_form103, calcular_calendario, calcular_fecha_limite


def _get_params(request):
    """Extrae y valida anio/mes de los query params."""
    try:
        anio = int(request.query_params.get('anio', 0))
        mes  = int(request.query_params.get('mes', 0))
    except (TypeError, ValueError):
        return None, None, Response(
            {'error': 'Los parámetros anio y mes deben ser enteros'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not (1 <= mes <= 12) or anio < 2000:
        return None, None, Response(
            {'error': 'Parámetros anio/mes inválidos'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return anio, mes, None


def _get_empresa(request):
    """Obtiene únicamente la empresa activa validada por el middleware."""
    return active_empresa(request)


def _check_module_access(request):
    if user_has_module_access(request.user, 'declaraciones', active_empresa(request)):
        return None
    return Response({'detail': 'Este módulo no está incluido en tu plan actual.'}, status=status.HTTP_403_FORBIDDEN)


# ── Form 104 — IVA (lectura en tiempo real) ──────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def form104(request):
    """
    Resumen de IVA para el formulario 104 del período solicitado.
    GET /api/declaraciones/form104/?anio=2025&mes=3
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    anio, mes, err = _get_params(request)
    if err:
        return err

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    try:
        datos = calcular_form104(empresa, anio, mes)
    except Exception as e:
        logging.getLogger(__name__).exception('Error en calcular_form104')
        return Response(
            {'error': f'{type(e).__name__}: {e}'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    MESES = DeclaracionMensual.MESES
    datos['periodo']['mes_nombre'] = MESES[mes]
    datos['empresa'] = {'ruc': empresa.ruc, 'razon_social': empresa.razon_social}

    return Response(datos)


# ── Form 103 — Retenciones en la Fuente IR (lectura) ─────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def form103(request):
    """
    Detalle de retenciones en la fuente para el formulario 103.
    GET /api/declaraciones/form103/?anio=2025&mes=3
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    anio, mes, err = _get_params(request)
    if err:
        return err

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    datos = calcular_form103(empresa, anio, mes)

    MESES = DeclaracionMensual.MESES
    datos['periodo']['mes_nombre'] = MESES[mes]
    datos['empresa'] = {'ruc': empresa.ruc, 'razon_social': empresa.razon_social}

    return Response(datos)


# ── Calendario de obligaciones ────────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def calendario(request):
    """
    Calendario de obligaciones tributarias del año.
    GET /api/declaraciones/calendario/?anio=2025
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    try:
        anio = int(request.query_params.get('anio', timezone.localdate().year))
    except (TypeError, ValueError):
        return Response({'error': 'Parámetro anio inválido'}, status=status.HTTP_400_BAD_REQUEST)

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    obligaciones = calcular_calendario(empresa, anio)
    return Response({
        'anio': anio,
        'empresa': {'ruc': empresa.ruc, 'razon_social': empresa.razon_social},
        'obligaciones': obligaciones,
    })


# ── Próximas obligaciones (widget para dashboard) ────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def proximas_obligaciones(request):
    """
    Obligaciones verificadas para el widget del dashboard.
    GET /api/declaraciones/proximas/
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    # No existe todavía un perfil de obligaciones verificado por empresa. El
    # calendario mensual es solo una proyección y no debe generar alertas reales.
    return Response({'proximas': [], 'requiere_configuracion': True})


# ── CRUD de Declaraciones persistentes ────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def listar_declaraciones(request):
    """
    Lista declaraciones de la empresa. Filtros opcionales: ?anio=2025&tipo=104
    GET /api/declaraciones/
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    qs = DeclaracionMensual.objects.filter(empresa=empresa)

    anio = request.query_params.get('anio')
    if anio:
        qs = qs.filter(anio=int(anio))

    tipo = request.query_params.get('tipo')
    if tipo:
        qs = qs.filter(tipo_formulario=tipo)

    serializer = DeclaracionMensualSerializer(qs, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantUser])
def calcular_y_guardar(request):
    """
    Calcula los datos del período y los guarda como DeclaracionMensual.
    POST /api/declaraciones/calcular/  { "tipo": "104", "anio": 2025, "mes": 3 }
    Si ya existe, recalcula los datos actualizados.
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    tipo = request.data.get('tipo', '104')
    try:
        anio = int(request.data.get('anio', 0))
        mes = int(request.data.get('mes', 0))
    except (TypeError, ValueError):
        return Response({'error': 'anio y mes requeridos'}, status=status.HTTP_400_BAD_REQUEST)

    if not (1 <= mes <= 12) or anio < 2000:
        return Response({'error': 'Parámetros anio/mes inválidos'}, status=status.HTTP_400_BAD_REQUEST)

    if tipo not in ('104', '103'):
        return Response({'error': 'tipo debe ser 104 o 103'}, status=status.HTTP_400_BAD_REQUEST)

    # Calcular datos
    if tipo == '104':
        datos = calcular_form104(empresa, anio, mes)
        liq = datos.get('liquidacion', {})
        defaults = {
            'datos_json': datos,
            'estado': DeclaracionMensual.Estado.CALCULADA,
            'total_ventas': Decimal(liq.get('total_ventas_neto', '0')),
            'total_compras': Decimal(datos.get('compras', {}).get('total', '0')),
            'iva_ventas': Decimal(liq.get('iva_ventas_neto', '0')),
            'iva_compras': Decimal(datos.get('compras', {}).get('iva', '0')),
            'impuesto_a_pagar': Decimal(liq.get('iva_a_pagar', '0')),
            'credito_tributario': Decimal(liq.get('credito_tributario_favor', '0')),
            'fecha_limite': calcular_fecha_limite(empresa.ruc, anio, mes),
        }
    else:
        datos = calcular_form103(empresa, anio, mes)
        totales = datos.get('totales', {})
        defaults = {
            'datos_json': datos,
            'estado': DeclaracionMensual.Estado.CALCULADA,
            'total_retenido': Decimal(totales.get('total_retenido_renta', '0'))
                            + Decimal(totales.get('total_retenido_iva', '0')),
            'fecha_limite': calcular_fecha_limite(empresa.ruc, anio, mes),
        }

    with transaction.atomic():
        decl, created = DeclaracionMensual.objects.select_for_update().get_or_create(
            empresa=empresa,
            tipo_formulario=tipo,
            anio=anio,
            mes=mes,
            defaults=defaults,
        )
        if not created:
            if decl.estado == DeclaracionMensual.Estado.PRESENTADA:
                return Response(
                    {'error': 'Una declaración marcada como presentada no se puede recalcular.'},
                    status=status.HTTP_409_CONFLICT,
                )
            for field, value in defaults.items():
                setattr(decl, field, value)
            decl.save(update_fields=[*defaults, 'updated_at'])

    serializer = DeclaracionMensualSerializer(decl)
    http_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return Response(serializer.data, status=http_status)


@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def detalle_declaracion(request, pk):
    """
    Detalle de una declaración guardada.
    GET /api/declaraciones/<id>/
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    try:
        decl = DeclaracionMensual.objects.get(pk=pk, empresa=empresa)
    except DeclaracionMensual.DoesNotExist:
        return Response({'error': 'Declaración no encontrada'}, status=status.HTTP_404_NOT_FOUND)

    serializer = DeclaracionMensualSerializer(decl)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantUser])
def marcar_presentada(request, pk):
    """
    Marca una declaración como presentada al SRI.
    POST /api/declaraciones/<id>/presentar/
    { "numero_formulario_sri": "12345678", "notas": "Presentado vía web SRI" }
    """
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    empresa = _get_empresa(request)
    if not empresa:
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    try:
        decl = DeclaracionMensual.objects.get(pk=pk, empresa=empresa)
    except DeclaracionMensual.DoesNotExist:
        return Response({'error': 'Declaración no encontrada'}, status=status.HTTP_404_NOT_FOUND)

    if decl.estado == 'PRESENTADA':
        return Response({'mensaje': 'La declaración ya fue marcada como presentada.'})

    ser = MarcarPresentadaSerializer(data=request.data)
    ser.is_valid(raise_exception=True)

    decl.estado = DeclaracionMensual.Estado.PRESENTADA
    decl.fecha_presentacion = timezone.now()
    decl.numero_formulario_sri = ser.validated_data.get('numero_formulario_sri', '')
    if ser.validated_data.get('notas'):
        decl.notas = ser.validated_data['notas']
    decl.save()

    return Response(DeclaracionMensualSerializer(decl).data)


# ── ATS — Anexo Transaccional Simplificado ────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantUser])
def ats(request):
    blocked = _check_module_access(request)
    if blocked:
        return blocked

    _, _, err = _get_params(request)
    if err:
        return err

    if not _get_empresa(request):
        return Response({'error': 'Sin empresa asociada'}, status=status.HTTP_403_FORBIDDEN)

    return Response(
        {
            'error': 'La generación ATS está temporalmente deshabilitada.',
            'detail': (
                'El archivo anterior no cumplía la ficha técnica ni el esquema ATS del SRI. '
                'Use el programa oficial del SRI mientras se implementa y valida el formato vigente.'
            ),
        },
        status=status.HTTP_422_UNPROCESSABLE_ENTITY,
    )
