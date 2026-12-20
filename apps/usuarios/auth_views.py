from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.response import Response
from rest_framework.exceptions import AuthenticationFailed
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import transaction, IntegrityError
from django.utils import timezone
from datetime import timedelta, timezone as dt_timezone
import logging
import secrets
import string
import requests as http_requests
from apps.core.identificacion_ec import cedula_ec_valida, ruc_ec_formato_valido

logger = logging.getLogger(__name__)

User = get_user_model()
FIRMADOR_TERMS_VERSION = 'terminos-2026-12-20b'
FIRMADOR_PRIVACY_VERSION = 'privacidad-2026-08-24'


def _generate_code():
    return ''.join(secrets.choice(string.digits) for _ in range(6))


def _generate_provisional_ruc() -> str:
    """
    Genera un RUC provisional de 13 dígitos para empresas en onboarding.
    Prefijo 9 para distinguirlo de RUC reales y minimizar colisiones.
    """
    return f"9{secrets.randbelow(10**12):012d}"


def _get_client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def _truthy(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('true', '1', 'yes', 'y', 'on', 'si', 'sí')


def _send_verification_email(email: str, code: str, nombre: str = ''):
    """Envía el código de verificación usando el backend SMTP configurado en Django."""
    from django.core.mail import send_mail
    from django.conf import settings

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'info@of1solutions.com')
    saludo = f'Hola {nombre},' if nombre else 'Hola,'

    asunto = 'Código de verificación - OF1 Solutions'
    mensaje = (
        f'{saludo}\n\n'
        f'Tu código de verificación es:\n\n'
        f'    {code}\n\n'
        f'Este código es válido por 30 minutos.\n\n'
        f'Si no solicitaste este código, ignora este mensaje.\n\n'
        f'— OF1 Solutions S.A.S.'
    )

    send_mail(
        subject=asunto,
        message=mensaje,
        from_email=from_email,
        recipient_list=[email],
        fail_silently=False,
    )


def _user_dict(user, empresa=None):
    emp = empresa or user.empresa
    from apps.usuarios.models import AccesoPlataforma, EmpresaMembresia

    # ── Módulos activos según plan de suscripción ──────────────────────────────
    from apps.suscripciones.models import Suscripcion, ModuloPermiso, get_todos_modulos_codigos
    if getattr(user, 'rol', None) == 'SUPER_ADMIN' or user.is_superuser:
        modulos_activos = get_todos_modulos_codigos()
    elif getattr(user, 'rol', None) == 'FIRMADOR':
        modulos_activos = ['firmador_pdf']
    elif emp:
        try:
            suscripcion_activa = (
                Suscripcion.objects
                .filter(empresa=emp, estado__in=['ACTIVA', 'PRUEBA'])
                .select_related('plan')
                .order_by('-fecha_inicio')
                .first()
            )
            if suscripcion_activa:
                if suscripcion_activa.estado == 'PRUEBA':
                    # Durante el período de prueba el usuario accede a todo
                    modulos_activos = get_todos_modulos_codigos()
                else:
                    modulos_activos = list(
                        ModuloPermiso.objects.filter(plan=suscripcion_activa.plan)
                        .values_list('modulo', flat=True)
                    )
            else:
                modulos_activos = []
        except Exception:
            modulos_activos = []
    else:
        modulos_activos = []

    accesos_plataforma = list(
        AccesoPlataforma.objects.filter(usuario=user, activa=True).values('rol', 'alcances')
    )
    from apps.usuarios.serializers import EmpresaMembresiaSerializer
    membresias = EmpresaMembresiaSerializer(
        EmpresaMembresia.objects.filter(
            usuario=user, activa=True, empresa__activa=True,
        ).select_related('empresa'),
        many=True,
    ).data
    return {
        'id': user.id,
        'username': user.login_username or user.email,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'rol': user.rol,
        'empresa_id': emp.id if emp else None,
        'email_verificado': user.email_verificado,
        'onboarding_completado': emp.onboarding_completado if emp else False,
        'debe_cambiar_password': user.debe_cambiar_password,
        'modulos_activos': modulos_activos,
        'es_plataforma': bool(user.is_superuser or getattr(user, 'rol', None) == 'SUPER_ADMIN' or accesos_plataforma),
        'accesos_plataforma': accesos_plataforma,
        'membresias': membresias,
    }


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        emp = self.user.empresa if hasattr(self.user, 'empresa') else None
        data['user'] = _user_dict(self.user, emp)
        return data

class LoginRateThrottle(AnonRateThrottle):
    """Throttle estricto para el endpoint de login: 5 intentos/minuto por IP."""
    scope = 'login'


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [LoginRateThrottle]


class AdminLoginSerializer(serializers.Serializer):
    """Autenticación por alias reservada a usuarios con acceso de plataforma."""
    username = serializers.CharField(max_length=50, trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        from apps.core.permissions import is_platform_user
        username = attrs['username'].strip().lower()
        user = User.objects.filter(login_username__iexact=username, is_active=True).first()
        if not user or not user.check_password(attrs['password']) or not is_platform_user(user):
            raise AuthenticationFailed('Usuario o contraseña incorrectos.')
        refresh = RefreshToken.for_user(user)
        empresa = user.empresa if hasattr(user, 'empresa') else None
        return {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            'user': _user_dict(user, empresa),
        }


class AdminLoginView(TokenObtainPairView):
    """Login del panel OF1 separado del acceso por correo de las aplicaciones."""
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = AdminLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def current_user(request):
    """Obtener información del usuario actual"""
    user = request.user
    return Response(_user_dict(user))

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout(request):
    """Logout (invalida el token en el cliente)"""
    return Response({'detail': 'Logout exitoso'}, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([AllowAny])
def registro_empresa(request):
    """
    Registro público de nueva empresa.
    Crea Empresa + Usuario ADMIN_EMPRESA + Suscripcion PRUEBA en una sola transacción.
    Envía email de verificación y retorna JWT (email_verificado=False hasta confirmar).
    """
    from apps.empresas.models import Empresa
    from apps.suscripciones.models import PlanSuscripcion, Suscripcion

    data = request.data

    required = ['email', 'password', 'nombre', 'apellido']
    missing = [f for f in required if not data.get(f)]
    if missing:
        return Response(
            {'error': f"Campos requeridos: {', '.join(missing)}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    email_admin = data['email'].strip().lower()
    if User.objects.filter(email=email_admin).exists():
        return Response({'error': 'Ya existe un usuario con ese email.'}, status=status.HTTP_400_BAD_REQUEST)

    password = data['password']
    cedula_admin = data.get('cedula', '').strip()
    if cedula_admin and not cedula_ec_valida(cedula_admin):
        return Response({'error': 'La cédula no supera la validación del dígito verificador.'}, status=status.HTTP_400_BAD_REQUEST)
    if len(password) < 8:
        return Response({'error': 'La contraseña debe tener al menos 8 caracteres.'}, status=status.HTTP_400_BAD_REQUEST)

    plan = PlanSuscripcion.objects.filter(activo=True).order_by('precio').first()
    plan_id = data.get('plan_id')
    if plan_id:
        try:
            plan = PlanSuscripcion.objects.get(id=plan_id, activo=True)
        except PlanSuscripcion.DoesNotExist:
            return Response({'error': 'El plan seleccionado no existe.'}, status=status.HTTP_400_BAD_REQUEST)
    if not plan:
        return Response({'error': 'No hay planes disponibles en este momento.'}, status=status.HTTP_400_BAD_REQUEST)

    # Generar código de verificación
    codigo = _generate_code()
    ahora = timezone.now()

    usuario = None
    last_integrity_error = None
    try:
        for _ in range(3):
            try:
                with transaction.atomic():
                    # 1. Crear empresa provisional (sin RUC/certificado — se completa en onboarding)
                    empresa = Empresa.objects.create(
                        ruc=_generate_provisional_ruc(),
                        razon_social='Por configurar',
                        email=email_admin,
                        telefono=data.get('telefono', '').strip(),
                        direccion_matriz='Sin dirección',
                        ciudad=data.get('ciudad', '').strip(),
                        activa=True,
                        ambiente='1',
                        onboarding_completado=False,
                    )

                    # 2. Crear usuario ADMIN_EMPRESA
                    usuario = User.objects.create_user(
                        email=email_admin,
                        password=password,
                        first_name=data['nombre'].strip(),
                        last_name=data['apellido'].strip(),
                        cedula=cedula_admin or None,
                        telefono=data.get('telefono', '').strip(),
                        rol='ADMIN_EMPRESA',
                        empresa=empresa,
                        email_verificado=False,
                        codigo_verificacion=codigo,
                        codigo_verificacion_expira=ahora + timedelta(minutes=30),
                        intentos_reenvio=0,
                    )

                    # 3. Crear suscripción PRUEBA (30 días)
                    Suscripcion.objects.create(
                        empresa=empresa,
                        plan=plan,
                        estado='PRUEBA',
                        fecha_inicio=ahora,
                        fecha_fin=ahora + timedelta(days=30),
                        auto_renovar=False,
                    )
                break
            except IntegrityError as exc:
                last_integrity_error = exc
                usuario = None

        if usuario is None and last_integrity_error is not None:
            return Response(
                {'error': 'No se pudo completar el registro. Intenta nuevamente.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
    except Exception as exc:
        return Response({'error': str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # 4. Enviar email de verificación
    try:
        _send_verification_email(email_admin, codigo, nombre=data.get('nombre', '').strip())
    except Exception:
        pass  # No bloquear el registro si el email falla — el usuario puede reenviar

    # 5. Generar tokens JWT (auto-login, pero email_verificado=False)
    refresh = RefreshToken.for_user(usuario)
    return Response({
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': _user_dict(usuario, empresa),
    }, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
def registro_firmador(request):
    """
    Registro público para usuarios que solo usarán firmador.of1solutions.com.
    Crea Usuario FIRMADOR + workspace de firmador sin empresa ERP.
    """
    from apps.firmador.models import FirmadorConsentimientoLegal
    from apps.firmador.views import get_or_create_workspace

    data = request.data
    required = ['email', 'password', 'nombre', 'apellido']
    missing = [field for field in required if not data.get(field)]
    if missing:
        return Response({'error': f"Campos requeridos: {', '.join(missing)}"}, status=status.HTTP_400_BAD_REQUEST)
    if not _truthy(data.get('accepted_terms')) or not _truthy(data.get('accepted_privacy')):
        return Response(
            {'error': 'Debes aceptar los terminos y la politica de privacidad para crear la cuenta de firmador.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    email = data['email'].strip().lower()
    if User.objects.filter(email=email).exists():
        return Response({'error': 'Ya existe un usuario con ese email.'}, status=status.HTTP_400_BAD_REQUEST)

    identificacion = data.get('identificacion', '').strip()
    if identificacion.isdigit() and len(identificacion) == 10 and not cedula_ec_valida(identificacion):
        return Response({'error': 'La cédula no supera la validación del dígito verificador.'}, status=status.HTTP_400_BAD_REQUEST)
    if identificacion.isdigit() and len(identificacion) == 13 and not ruc_ec_formato_valido(identificacion):
        return Response({'error': 'RUC ecuatoriano inválido.'}, status=status.HTTP_400_BAD_REQUEST)
    if identificacion and User.objects.filter(cedula=identificacion).exists():
        return Response({'error': 'Ya existe un usuario con esa identificacion.'}, status=status.HTTP_400_BAD_REQUEST)

    password = data['password']
    if len(password) < 8:
        return Response({'error': 'La contraseña debe tener al menos 8 caracteres.'}, status=status.HTTP_400_BAD_REQUEST)

    codigo = _generate_code()
    ahora = timezone.now()
    try:
        with transaction.atomic():
            usuario = User.objects.create_user(
                email=email,
                password=password,
                first_name=data['nombre'].strip(),
                last_name=data['apellido'].strip(),
                cedula=identificacion or None,
                telefono=data.get('telefono', '').strip(),
                rol='FIRMADOR',
                empresa=None,
                email_verificado=False,
                codigo_verificacion=codigo,
                codigo_verificacion_expira=ahora + timedelta(minutes=30),
                intentos_reenvio=0,
            )
            workspace = get_or_create_workspace(usuario)
            workspace.nombre = data.get('workspace_nombre', '').strip() or usuario.get_full_name() or email
            workspace.identificacion = identificacion
            workspace.email = email
            workspace.save(update_fields=['nombre', 'identificacion', 'email', 'updated_at'])
            FirmadorConsentimientoLegal.objects.create(
                user=usuario,
                workspace=workspace,
                accepted_terms=True,
                accepted_privacy=True,
                ip_address=_get_client_ip(request),
                user_agent=(request.META.get('HTTP_USER_AGENT') or '')[:1000],
                terms_version=data.get('terms_version') or FIRMADOR_TERMS_VERSION,
                privacy_version=data.get('privacy_version') or FIRMADOR_PRIVACY_VERSION,
                source=FirmadorConsentimientoLegal.Origen.REGISTRO,
            )
    except IntegrityError:
        return Response({'error': 'Ya existe un usuario con ese email o identificacion.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        _send_verification_email(email, codigo, nombre=data.get('nombre', '').strip())
    except Exception:
        pass

    refresh = RefreshToken.for_user(usuario)
    return Response({
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': _user_dict(usuario),
    }, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def verificar_email(request):
    """
    Verifica el código de 6 dígitos enviado al email del usuario.
    POST /api/auth/verificar-email/  { "codigo": "123456" }
    """
    user = request.user
    codigo = (request.data.get('codigo') or '').strip()

    if user.email_verificado:
        return Response({'detail': 'El email ya está verificado.'})

    if not codigo:
        return Response({'error': 'Código requerido.'}, status=status.HTTP_400_BAD_REQUEST)

    ahora = timezone.now()

    if not user.codigo_verificacion or user.codigo_verificacion_expira is None:
        return Response({'error': 'No hay un código activo. Solicita uno nuevo.'}, status=status.HTTP_400_BAD_REQUEST)

    if ahora > user.codigo_verificacion_expira:
        return Response({'error': 'El código ha expirado. Solicita uno nuevo.'}, status=status.HTTP_400_BAD_REQUEST)

    if user.codigo_verificacion != codigo:
        return Response({'error': 'Código incorrecto.'}, status=status.HTTP_400_BAD_REQUEST)

    user.email_verificado = True
    user.codigo_verificacion = ''
    user.codigo_verificacion_expira = None
    user.save(update_fields=['email_verificado', 'codigo_verificacion', 'codigo_verificacion_expira'])

    return Response({'detail': 'Email verificado correctamente.', 'user': _user_dict(user)})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reenviar_codigo(request):
    """
    Reenvía el código de verificación.
    Único control: cooldown de 2 minutos entre reenvíos.
    POST /api/auth/reenviar-codigo/
    """
    user = request.user

    if user.email_verificado:
        return Response({'detail': 'El email ya está verificado.'})

    COOLDOWN_SEGUNDOS = 120

    ahora = timezone.now()
    if user.ultimo_reenvio and (ahora - user.ultimo_reenvio).total_seconds() < COOLDOWN_SEGUNDOS:
        segundos_restantes = int(COOLDOWN_SEGUNDOS - (ahora - user.ultimo_reenvio).total_seconds())
        return Response(
            {'error': f'Espera {segundos_restantes} segundos antes de solicitar otro código.', 'segundos_restantes': segundos_restantes},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    codigo = _generate_code()
    user.codigo_verificacion = codigo
    user.codigo_verificacion_expira = ahora + timedelta(minutes=30)
    user.ultimo_reenvio = ahora
    user.intentos_reenvio = user.intentos_reenvio + 1
    user.save(update_fields=['codigo_verificacion', 'codigo_verificacion_expira', 'ultimo_reenvio', 'intentos_reenvio'])

    try:
        _send_verification_email(user.email, codigo, nombre=user.first_name or '')
    except Exception as exc:
        return Response({'error': f'No se pudo enviar el email: {exc}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    return Response({'detail': 'Código reenviado correctamente.'})


@api_view(['GET'])
@permission_classes([AllowAny])
def consultar_ruc(request, ruc):
    """
    Consulta información de un contribuyente en el SRI por su RUC.
    GET /api/auth/consultar-ruc/<ruc>/
    """
    ruc = ruc.strip()
    if not (cedula_ec_valida(ruc) if len(ruc) == 10 else ruc_ec_formato_valido(ruc)):
        return Response({'error': 'RUC/cédula inválido o con dígito verificador incorrecto.'}, status=status.HTTP_400_BAD_REQUEST)

    SRI_BASE = 'https://srienlinea.sri.gob.ec/sri-catastro-sujeto-servicio-internet/rest/ConsolidadoContribuyente'
    SRI_EXISTE  = f'{SRI_BASE}/existePorNumeroRuc?numeroRuc={ruc}'
    SRI_DETALLE = f'{SRI_BASE}/obtenerPorNumerosRuc?&ruc={ruc}'

    try:
        existe_resp = http_requests.get(SRI_EXISTE, timeout=10)
    except http_requests.Timeout:
        return Response(
            {'found': False, 'error': 'El servicio del SRI no respondió a tiempo. Ingresa los datos manualmente.'},
            status=status.HTTP_200_OK,
        )
    except Exception as exc:
        return Response(
            {'found': False, 'error': f'No se pudo conectar al SRI: {exc}. Ingresa los datos manualmente.'},
            status=status.HTTP_200_OK,
        )

    # existePorNumeroRuc devuelve true/false como texto o booleano JSON
    if existe_resp.status_code != 200:
        return Response(
            {'found': False, 'error': 'El SRI no devolvió información para ese RUC. Puedes ingresar los datos manualmente.'},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    try:
        existe = existe_resp.json()
    except Exception:
        existe = existe_resp.text.strip().lower() == 'true'

    if not existe:
        return Response(
            {'found': False, 'error': 'El RUC no existe o no está registrado en el SRI.'},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    # Obtener datos del contribuyente
    try:
        detalle_resp = http_requests.get(SRI_DETALLE, timeout=10)
        detalle_resp.raise_for_status()
        sri_data = detalle_resp.json()
    except Exception:
        # Si falla el detalle pero el RUC existe, devolver found=True sin datos
        return Response({'found': True, 'ruc': ruc, 'razon_social': '', 'nombre_comercial': '',
                         'estado': '', 'tipo': '', 'direccion': ''})

    # obtenerPorNumerosRuc puede devolver un dict o una lista con un solo elemento
    if isinstance(sri_data, list):
        contribuyente = sri_data[0] if sri_data else {}
    else:
        contribuyente = sri_data if isinstance(sri_data, dict) else {}

    razon_social = (
        contribuyente.get('razonSocial') or
        contribuyente.get('nombreComercial') or
        ''
    )

    return Response({
        'found': True,
        'ruc': ruc,
        'razon_social': razon_social,
        'nombre_comercial': contribuyente.get('nombreComercial', '') or razon_social,
        'estado': contribuyente.get('estadoContribuyenteRuc', '') or contribuyente.get('estadoContribuyente', ''),
        'tipo': contribuyente.get('tipoContribuyente', ''),
        'actividad': contribuyente.get('actividadEconomicaPrincipal', ''),
        'direccion': contribuyente.get('direccionCompleta', ''),
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def validar_certificado(request):
    """
    Valida que un archivo .p12/.pfx:
    - Sea un certificado PKCS#12 válido con la contraseña proporcionada.
    - El RUC del sujeto del certificado coincida con el RUC indicado.
    POST /api/auth/validar-certificado/
    multipart: archivo=<file>, password=<str>, ruc=<str>
    """
    archivo = request.FILES.get('archivo')
    password = (request.data.get('password') or '').encode('utf-8')
    ruc = (request.data.get('ruc') or '').strip()

    if not archivo:
        return Response({'error': 'Archivo de certificado requerido.'}, status=status.HTTP_400_BAD_REQUEST)
    if not ruc:
        return Response({'error': 'RUC requerido para validar el certificado.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        from cryptography.hazmat.primitives.serialization import pkcs12
        cert_data = archivo.read()
        private_key, certificate, _ = pkcs12.load_key_and_certificates(cert_data, password)
    except Exception:
        return Response({'error': 'Contraseña incorrecta o archivo de certificado inválido.'}, status=status.HTTP_400_BAD_REQUEST)

    # Verificar que el RUC esté en el subject del certificado
    try:
        subject = certificate.subject
        subject_str = subject.rfc4514_string()
    except Exception:
        subject_str = ''

    if ruc not in subject_str:
        # Intentar también en el serial number o SAN
        try:
            from cryptography import x509
            san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            san_str = str(san.value)
        except Exception:
            san_str = ''

        if ruc not in san_str:
            return Response(
                {'error': f'El certificado no corresponde al RUC {ruc}. Verifica que subiste el certificado correcto.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    # Obtener fecha de vencimiento
    not_after = certificate.not_valid_after_utc if hasattr(certificate, 'not_valid_after_utc') else certificate.not_valid_after
    if not_after.tzinfo is None:
        not_after = not_after.replace(tzinfo=dt_timezone.utc)  # not_valid_after is always UTC
    if timezone.now() > not_after:
        return Response({'error': 'El certificado está vencido.'}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        'valido': True,
        'fecha_vencimiento': not_after.strftime('%Y-%m-%d'),
        'subject': subject_str,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def completar_onboarding(request):
    """
    Guarda la configuración de la empresa y marca onboarding_completado=True.
    POST /api/auth/completar-onboarding/
    multipart/form-data (puede incluir certificado digital como archivo)
    """
    from apps.empresas.models import Empresa

    user = request.user
    if not user.empresa:
        return Response({'error': 'Sin empresa asociada.'}, status=status.HTTP_400_BAD_REQUEST)

    empresa = user.empresa
    data = request.data

    ruc = (data.get('ruc') or '').strip()
    if not ruc_ec_formato_valido(ruc):
        return Response({'error': 'RUC ecuatoriano de 13 dígitos válido requerido.'}, status=status.HTTP_400_BAD_REQUEST)

    # Verificar que el RUC no esté en uso por OTRA empresa
    if Empresa.objects.filter(ruc=ruc).exclude(id=empresa.id).exists():
        return Response({'error': 'Ya existe otra empresa registrada con ese RUC.'}, status=status.HTTP_400_BAD_REQUEST)

    # Actualizar campos de empresa
    empresa.ruc = ruc
    empresa.razon_social = (data.get('razon_social') or '').strip() or empresa.razon_social
    empresa.nombre_comercial = (data.get('nombre_comercial') or '').strip()
    empresa.email = (data.get('email') or empresa.email).strip().lower()
    empresa.telefono = (data.get('telefono') or empresa.telefono or '').strip()
    empresa.ciudad = (data.get('ciudad') or '').strip()
    empresa.direccion_matriz = (data.get('direccion_matriz') or 'Sin dirección').strip()
    empresa.ambiente = data.get('ambiente', '1')
    empresa.establecimiento_codigo = (data.get('establecimiento_codigo') or '001').strip()
    empresa.punto_emision_codigo = (data.get('punto_emision_codigo') or '001').strip()

    # Tipo de contribuyente
    tipo_contrib = data.get('tipo_contribuyente', 'NATURAL')
    if tipo_contrib in ('NATURAL', 'SOCIEDAD', 'PUBLICA'):
        empresa.tipo_contribuyente = tipo_contrib

    # Certificado digital (opcional — puede subirse después)
    certificado = request.FILES.get('certificado_digital')
    if certificado:
        empresa.certificado_digital = certificado
        empresa.set_password_certificado((data.get('password_certificado') or '').strip())
        fecha_venc = data.get('fecha_vencimiento_certificado')
        if fecha_venc:
            empresa.fecha_vencimiento_certificado = fecha_venc

    empresa.onboarding_completado = True
    empresa.save()

    return Response({'detail': 'Onboarding completado.', 'user': _user_dict(user, empresa)})


# ─────────────────────────────────────────────────────────────────────────────
# Recuperación de contraseña
# ─────────────────────────────────────────────────────────────────────────────

def _generate_temp_password(length=10):
    """Genera una contraseña temporal criptográficamente segura (sin caracteres ambiguos)."""
    chars = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(chars) for _ in range(length))


@api_view(['POST'])
@permission_classes([AllowAny])
def recuperar_password(request):
    """
    Genera una contraseña temporal y la envía al correo del usuario.
    POST /api/auth/recuperar-password/
    Body: { "email": "..." }
    """
    email = (request.data.get('email') or '').strip().lower()
    if not email:
        return Response({'error': 'El email es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

    # Siempre responder OK aunque el email no exista (evitar enumeración de usuarios)
    try:
        user = User.objects.get(email=email, is_active=True)
    except User.DoesNotExist:
        return Response({'detail': 'Si existe una cuenta con ese correo, recibirás las instrucciones en breve.'})

    temp_pass = _generate_temp_password()

    # Intentar enviar el correo ANTES de persistir el cambio de contraseña.
    # Si RESEND_API_KEY no está configurado o falla, usamos el backend SMTP de Django.
    email_enviado = False
    resend_key = (getattr(settings, 'RESEND_API_KEY', '') or '').strip()
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'info@of1solutions.com')
    nombre_usuario = user.first_name or user.email
    subject = "Contraseña temporal - OF1 Solutions"
    message = (
        f"Hola {nombre_usuario},\n\n"
        f"Recibimos una solicitud para restablecer tu contraseña.\n\n"
        f"Tu contraseña temporal es:\n\n"
        f"    {temp_pass}\n\n"
        f"Esta contraseña es válida por 2 horas. Al iniciar sesión te pediremos que la cambies.\n\n"
        f"Si no solicitaste este cambio, ignora este mensaje y tu cuenta seguirá segura.\n\n"
        f"— OF1 Solutions S.A.S."
    )

    try:
        if resend_key:
            payload = {
                "from": f"OF1 Solutions <{from_email}>",
                "to": [email],
                "subject": subject,
                "text": message,
            }
            resp = http_requests.post(
                'https://api.resend.com/emails',
                json=payload,
                headers={
                    'Authorization': f'Bearer {resend_key}',
                    'Content-Type': 'application/json',
                },
                timeout=15,
            )
            if resp.status_code in (200, 201):
                email_enviado = True
            else:
                logger.error('recuperar_password Resend API error for %s: %s %s', email, resp.status_code, resp.text)
    except Exception as exc:
        logger.error('recuperar_password Resend API failed for %s: %s', email, exc)

    if not email_enviado:
        try:
            from django.core.mail import send_mail

            send_mail(
                subject=subject,
                message=message,
                from_email=from_email,
                recipient_list=[email],
                fail_silently=False,
            )
            email_enviado = True
        except Exception as exc:
            logger.error('recuperar_password SMTP failed for %s: %s', email, exc)

    if not email_enviado:
        # SEGURIDAD: NO logueamos la contraseña temporal en texto plano.
        # Solo registramos que el envío falló para que soporte investigue.
        logger.warning(
            'TEMP_PASSWORD_FALLBACK | email=%s | email_send_failed | valid_until=%s',
            email,
            (timezone.now() + timedelta(hours=2)).isoformat(),
        )

    # Guardamos usando hash — NUNCA texto plano en password_temporal
    if not email_enviado:
        return Response(
            {'error': 'No se pudo enviar el correo automáticamente. Contacta a soporte para recuperar el acceso.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    user.set_password(temp_pass)
    user.password_temporal = ''  # No almacenar en texto plano
    user.password_temporal_expira = timezone.now() + timedelta(hours=2)
    user.debe_cambiar_password = True
    user.save(update_fields=['password', 'password_temporal', 'password_temporal_expira', 'debe_cambiar_password'])

    return Response({'detail': 'Si existe una cuenta con ese correo, recibirás las instrucciones en breve.'})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cambiar_password(request):
    """
    Cambia la contraseña del usuario autenticado.
    Requerido cuando debe_cambiar_password=True (login con temporal).
    POST /api/auth/cambiar-password/
    Body: { "password_actual": "...", "password_nuevo": "..." }
    """
    password_actual = request.data.get('password_actual', '')
    password_nuevo = request.data.get('password_nuevo', '')

    if not password_actual or not password_nuevo:
        return Response({'error': 'Ambas contraseñas son requeridas.'}, status=status.HTTP_400_BAD_REQUEST)

    if len(password_nuevo) < 8:
        return Response({'error': 'La nueva contraseña debe tener al menos 8 caracteres.'}, status=status.HTTP_400_BAD_REQUEST)

    user = request.user
    if not user.check_password(password_actual):
        return Response({'error': 'La contraseña actual es incorrecta.'}, status=status.HTTP_400_BAD_REQUEST)

    user.set_password(password_nuevo)
    user.debe_cambiar_password = False
    user.password_temporal = ''
    user.password_temporal_expira = None
    user.save(update_fields=['password', 'debe_cambiar_password', 'password_temporal', 'password_temporal_expira'])

    return Response({'detail': 'Contraseña actualizada correctamente.', 'user': _user_dict(user)})
