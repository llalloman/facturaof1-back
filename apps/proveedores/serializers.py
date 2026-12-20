from rest_framework import serializers
from decimal import Decimal
from django.db import transaction
from .models import (
    Proveedor, ProveedorProducto, OrdenCompra, DetalleOrdenCompra,
    RecepcionCompra, DetalleRecepcion,
    CuentaPorPagar, PagoProveedor
)
from apps.core.tenant import active_empresa, require_active_empresa
from apps.core.identificacion_ec import cedula_ec_valida, ruc_ec_formato_valido


class ProveedorSerializer(serializers.ModelSerializer):
    """Serializer para Proveedor"""
    
    class Meta:
        model = Proveedor
        fields = [
            'id', 'tipo_identificacion', 'identificacion',
            'razon_social', 'nombre_comercial', 'direccion',
            'telefono', 'celular', 'email', 'contacto_principal',
            'dias_credito', 'limite_credito', 'cuenta_contable',
            'activo', 'notas', 'creado_en', 'actualizado_en'
        ]
        read_only_fields = ['creado_en', 'actualizado_en']

    def validate_identificacion(self, value):
        identificacion = value.strip()
        request = self.context.get('request')
        empresa = active_empresa(request) if request else None

        if not empresa:
            raise serializers.ValidationError(
                'El usuario debe tener una empresa asignada para registrar proveedores.'
            )

        existentes = Proveedor.objects.filter(
            empresa=empresa,
            identificacion=identificacion,
        )
        if self.instance:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError(
                'Ya existe un proveedor con esta identificación.'
            )

        return identificacion

    def validate(self, attrs):
        attrs = super().validate(attrs)
        tipo = attrs.get('tipo_identificacion', getattr(self.instance, 'tipo_identificacion', None))
        identificacion = attrs.get('identificacion', getattr(self.instance, 'identificacion', ''))
        if self.instance and 'identificacion' not in attrs and 'tipo_identificacion' not in attrs:
            return attrs
        if tipo == Proveedor.TipoIdentificacionChoices.CEDULA and not cedula_ec_valida(identificacion):
            raise serializers.ValidationError({'identificacion': 'La cédula no supera la validación del dígito verificador.'})
        if tipo == Proveedor.TipoIdentificacionChoices.RUC and not ruc_ec_formato_valido(identificacion):
            raise serializers.ValidationError({'identificacion': 'Ingresa un RUC ecuatoriano válido.'})
        return attrs
    
    def create(self, validated_data):
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        return super().create(validated_data)


class ProveedorProductoSerializer(serializers.ModelSerializer):
    proveedor_nombre = serializers.CharField(source='proveedor.razon_social', read_only=True)
    producto_nombre = serializers.CharField(source='producto.nombre', read_only=True)
    producto_tipo = serializers.CharField(source='producto.tipo', read_only=True)

    class Meta:
        model = ProveedorProducto
        fields = [
            'id', 'proveedor', 'proveedor_nombre', 'producto', 'producto_nombre',
            'producto_tipo', 'codigo_proveedor', 'costo_referencia',
            'dias_entrega', 'es_preferido', 'activo', 'creado_en', 'actualizado_en',
        ]
        read_only_fields = ['creado_en', 'actualizado_en']

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context['request']
        empresa = require_active_empresa(request)
        proveedor = attrs.get('proveedor') or getattr(self.instance, 'proveedor', None)
        producto = attrs.get('producto') or getattr(self.instance, 'producto', None)
        if proveedor and proveedor.empresa_id != empresa.id:
            raise serializers.ValidationError({'proveedor': 'El proveedor no pertenece a tu empresa.'})
        if producto and producto.empresa_id != empresa.id:
            raise serializers.ValidationError({'producto': 'El producto no pertenece a tu empresa.'})
        return attrs

    def create(self, validated_data):
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        instance = super().create(validated_data)
        self._actualizar_preferido(instance)
        return instance

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        self._actualizar_preferido(instance)
        return instance

    @staticmethod
    def _actualizar_preferido(instance):
        if instance.es_preferido:
            ProveedorProducto.objects.filter(
                empresa=instance.empresa,
                producto=instance.producto,
            ).exclude(pk=instance.pk).update(es_preferido=False)

class DetalleOrdenCompraSerializer(serializers.ModelSerializer):
    """Serializer para DetalleOrdenCompra"""
    
    producto_nombre = serializers.CharField(
        source='producto.nombre',
        read_only=True
    )
    producto_codigo = serializers.CharField(
        source='producto.codigo_principal',
        read_only=True
    )
    cantidad_pendiente_recibir = serializers.SerializerMethodField()
    
    class Meta:
        model = DetalleOrdenCompra
        fields = [
            'id', 'producto', 'producto_nombre', 'producto_codigo',
            'cantidad', 'cantidad_recibida', 'cantidad_pendiente_recibir',
            'precio_unitario', 'descuento', 'aplica_iva',
            'porcentaje_iva', 'subtotal', 'iva', 'total', 'notas'
        ]
        read_only_fields = ['cantidad_recibida', 'subtotal', 'iva', 'total']
    
    def get_cantidad_pendiente_recibir(self, obj):
        return obj.cantidad_pendiente()


class OrdenCompraSerializer(serializers.ModelSerializer):
    """Serializer para OrdenCompra"""
    
    detalles = DetalleOrdenCompraSerializer(many=True, required=False)
    proveedor_nombre = serializers.CharField(
        source='proveedor.razon_social',
        read_only=True
    )
    bodega_nombre = serializers.CharField(
        source='bodega_destino.nombre',
        read_only=True
    )
    creado_por_nombre = serializers.CharField(
        source='creado_por.get_full_name',
        read_only=True
    )
    
    class Meta:
        model = OrdenCompra
        fields = [
            'id', 'uuid', 'proveedor', 'proveedor_nombre',
            'bodega_destino', 'bodega_nombre', 'numero_orden',
            'fecha_orden', 'fecha_entrega_esperada', 'estado',
            'subtotal', 'descuento', 'iva', 'total', 'notas',
            'detalles', 'creado_por', 'creado_por_nombre',
            'creado_en', 'actualizado_en'
        ]
        read_only_fields = [
            'uuid', 'subtotal', 'iva', 'total', 'estado',
            'creado_por', 'creado_en', 'actualizado_en'
        ]
    
    @transaction.atomic
    def create(self, validated_data):
        detalles_data = validated_data.pop('detalles', [])
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        validated_data['creado_por'] = self.context['request'].user
        
        # Generar número de orden
        empresa = validated_data['empresa']
        ultimo = OrdenCompra.objects.filter(empresa=empresa).order_by('-id').first()
        siguiente_num = 1 if not ultimo else int(ultimo.numero_orden.split('-')[-1]) + 1
        validated_data['numero_orden'] = f"{empresa.id}-{siguiente_num:06d}"
        
        orden = OrdenCompra.objects.create(**validated_data)
        
        # Crear detalles
        for detalle_data in detalles_data:
            detalle = DetalleOrdenCompra.objects.create(
                orden_compra=orden,
                **detalle_data
            )
            detalle.calcular_totales()
            detalle.save()
        
        # Calcular totales de la orden
        orden.calcular_totales()
        orden.save()
        
        return orden
    
    @transaction.atomic
    def update(self, instance, validated_data):
        detalles_data = validated_data.pop('detalles', None)
        
        # Actualizar orden
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        # Si hay detalles, reemplazarlos
        if detalles_data is not None:
            instance.detalles.all().delete()
            
            for detalle_data in detalles_data:
                detalle = DetalleOrdenCompra.objects.create(
                    orden_compra=instance,
                    **detalle_data
                )
                detalle.calcular_totales()
                detalle.save()
            
            # Recalcular totales
            instance.calcular_totales()
        
        instance.save()
        return instance


class DetalleRecepcionSerializer(serializers.ModelSerializer):
    """Serializer para DetalleRecepcion"""
    
    producto_nombre = serializers.CharField(
        source='detalle_orden.producto.nombre',
        read_only=True
    )
    producto_codigo = serializers.CharField(
        source='detalle_orden.producto.codigo_principal',
        read_only=True
    )
    cantidad_ordenada = serializers.DecimalField(
        source='detalle_orden.cantidad',
        max_digits=12,
        decimal_places=2,
        read_only=True
    )
    
    class Meta:
        model = DetalleRecepcion
        fields = [
            'id', 'detalle_orden', 'producto_nombre', 'producto_codigo',
            'cantidad_ordenada', 'cantidad_recibida', 'costo_unitario',
            'numero_lote', 'fecha_caducidad', 'notas'
        ]


class RecepcionCompraSerializer(serializers.ModelSerializer):
    """Serializer para RecepcionCompra"""
    
    detalles = DetalleRecepcionSerializer(many=True, required=False)
    orden_numero = serializers.CharField(
        source='orden_compra.numero_orden',
        read_only=True
    )
    proveedor_nombre = serializers.CharField(
        source='orden_compra.proveedor.razon_social',
        read_only=True
    )
    bodega_nombre = serializers.CharField(
        source='bodega.nombre',
        read_only=True
    )
    recibido_por_nombre = serializers.CharField(
        source='recibido_por.get_full_name',
        read_only=True
    )
    
    class Meta:
        model = RecepcionCompra
        fields = [
            'id', 'uuid', 'orden_compra', 'orden_numero',
            'proveedor_nombre', 'bodega', 'bodega_nombre',
            'numero_recepcion', 'fecha_recepcion', 'estado',
            'numero_factura_proveedor', 'fecha_factura_proveedor',
            'notas', 'detalles', 'recibido_por', 'recibido_por_nombre',
            'creado_en', 'actualizado_en'
        ]
        read_only_fields = [
            'uuid', 'estado', 'recibido_por',
            'creado_en', 'actualizado_en'
        ]
    
    def validate(self, data):
        """Validar que no se reciba más de lo ordenado"""
        if self.instance is None:  # Solo en creación
            detalles = data.get('detalles', [])
            for detalle_data in detalles:
                detalle_orden = detalle_data['detalle_orden']
                cantidad_recibida = detalle_data['cantidad_recibida']
                
                # Sumar cantidades ya recibidas
                ya_recibido = sum(
                    d.cantidad_recibida 
                    for d in detalle_orden.recepciones.all()
                )
                
                pendiente = detalle_orden.cantidad - ya_recibido
                
                if cantidad_recibida > pendiente:
                    raise serializers.ValidationError({
                        'detalles': f'No se puede recibir más de lo ordenado. '
                                   f'Pendiente: {pendiente}, '
                                   f'Intentando recibir: {cantidad_recibida}'
                    })
        
        return data
    
    @transaction.atomic
    def create(self, validated_data):
        detalles_data = validated_data.pop('detalles', [])
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        validated_data['recibido_por'] = self.context['request'].user
        
        # Generar número de recepción
        empresa = validated_data['empresa']
        # Serializar el contador por empresa para que dos creaciones
        # concurrentes no calculen el mismo numero_recepcion.
        from apps.empresas.models import Empresa
        empresa = Empresa.objects.select_for_update().get(pk=empresa.pk)
        validated_data['empresa'] = empresa
        ultimo = RecepcionCompra.objects.filter(empresa=empresa).order_by('-id').first()
        siguiente_num = 1 if not ultimo else int(ultimo.numero_recepcion.split('-')[-1]) + 1
        validated_data['numero_recepcion'] = f"{empresa.id}-RC-{siguiente_num:06d}"
        
        recepcion = RecepcionCompra.objects.create(**validated_data)
        
        # Crear detalles
        for detalle_data in detalles_data:
            DetalleRecepcion.objects.create(
                recepcion=recepcion,
                **detalle_data
            )
        
        return recepcion


class CuentaPorPagarSerializer(serializers.ModelSerializer):
    """Serializer para CuentaPorPagar"""
    
    proveedor_nombre = serializers.CharField(
        source='proveedor.razon_social',
        read_only=True
    )
    recepcion_numero = serializers.CharField(
        source='recepcion.numero_recepcion',
        read_only=True,
        allow_null=True
    )
    dias_vencidos = serializers.SerializerMethodField()
    
    class Meta:
        model = CuentaPorPagar
        fields = [
            'id', 'uuid', 'proveedor', 'proveedor_nombre',
            'recepcion', 'recepcion_numero', 'numero_cuenta',
            'fecha_emision', 'fecha_vencimiento', 'dias_vencidos',
            'monto_total', 'monto_pagado', 'saldo', 'estado',
            'notas', 'creado_en', 'actualizado_en'
        ]
        read_only_fields = [
            'uuid', 'monto_pagado', 'saldo', 'estado',
            'creado_en', 'actualizado_en'
        ]
    
    def get_dias_vencidos(self, obj):
        from django.utils import timezone
        if obj.estado == CuentaPorPagar.EstadoChoices.PAGADA:
            return 0
        
        hoy = timezone.now().date()
        if hoy > obj.fecha_vencimiento:
            return (hoy - obj.fecha_vencimiento).days
        return 0
    
    def create(self, validated_data):
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        validated_data['saldo'] = validated_data['monto_total']
        return super().create(validated_data)


class PagoProveedorSerializer(serializers.ModelSerializer):
    """Serializer para PagoProveedor"""
    
    proveedor_nombre = serializers.CharField(
        source='proveedor.razon_social',
        read_only=True
    )
    cuenta_numero = serializers.CharField(
        source='cuenta_por_pagar.numero_cuenta',
        read_only=True
    )
    registrado_por_nombre = serializers.CharField(
        source='registrado_por.get_full_name',
        read_only=True
    )
    
    class Meta:
        model = PagoProveedor
        fields = [
            'id', 'uuid', 'proveedor', 'proveedor_nombre',
            'cuenta_por_pagar', 'cuenta_numero', 'numero_pago',
            'fecha_pago', 'forma_pago', 'monto', 'numero_documento',
            'banco', 'cuenta_bancaria', 'movimiento_bancario',
            'notas', 'registrado_por', 'registrado_por_nombre',
            'creado_en', 'actualizado_en'
        ]
        read_only_fields = [
            'uuid', 'registrado_por', 'movimiento_bancario',
            'creado_en', 'actualizado_en'
        ]
    
    def validate(self, data):
        """Validar que el monto no exceda el saldo"""
        cuenta = data.get('cuenta_por_pagar')
        monto = data.get('monto')
        cuenta_bancaria = data.get('cuenta_bancaria')
        forma_pago = data.get('forma_pago')
        
        if cuenta and monto:
            if monto > cuenta.saldo:
                raise serializers.ValidationError({
                    'monto': f'El monto ({monto}) excede el saldo de la cuenta ({cuenta.saldo})'
                })
        if cuenta_bancaria:
            empresa = active_empresa(self.context['request'])
            if cuenta_bancaria.empresa_id != getattr(empresa, 'id', None):
                raise serializers.ValidationError({'cuenta_bancaria': 'La cuenta bancaria no pertenece a tu empresa.'})
            if not cuenta_bancaria.activa:
                raise serializers.ValidationError({'cuenta_bancaria': 'La cuenta bancaria seleccionada está inactiva.'})
        if forma_pago != 'NOTA_CREDITO' and not cuenta_bancaria:
            raise serializers.ValidationError({'cuenta_bancaria': 'Selecciona la cuenta origen del pago.'})
        
        return data
    
    @transaction.atomic
    def create(self, validated_data):
        request = self.context['request']
        validated_data['empresa'] = require_active_empresa(request)
        validated_data['registrado_por'] = self.context['request'].user
        
        # Generar número de pago
        empresa = validated_data['empresa']
        ultimo = PagoProveedor.objects.filter(empresa=empresa).order_by('-id').first()
        siguiente_num = 1 if not ultimo else int(ultimo.numero_pago.split('-')[-1]) + 1
        validated_data['numero_pago'] = f"{empresa.id}-PP-{siguiente_num:06d}"
        
        pago = PagoProveedor.objects.create(**validated_data)

        from apps.proveedores.finance import registrar_movimiento_bancario_pago_proveedor
        movimiento = registrar_movimiento_bancario_pago_proveedor(pago)

        pago.cuenta_por_pagar.refresh_from_db()
        from apps.core.audit import audit_event
        audit_event(
            empresa=pago.empresa,
            usuario=self.context['request'].user,
            accion='REGISTRAR_PAGO_PROVEEDOR',
            modulo='proveedores',
            referencia=pago.numero_pago,
            datos={
                'pago_id': pago.id,
                'proveedor_id': pago.proveedor_id,
                'cuenta_por_pagar_id': pago.cuenta_por_pagar_id,
                'monto': str(pago.monto),
                'forma_pago': pago.forma_pago,
                'cuenta_bancaria_id': pago.cuenta_bancaria_id,
                'movimiento_bancario_id': movimiento.id if movimiento else None,
                'saldo_actual': str(pago.cuenta_por_pagar.saldo),
            },
        )
        
        return pago
