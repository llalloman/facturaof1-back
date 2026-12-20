from rest_framework import serializers
from .models import Cliente
from apps.core.tenant import active_empresa
from apps.core.identificacion_ec import cedula_ec_valida, ruc_ec_formato_valido


class ClienteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cliente
        fields = '__all__'
        read_only_fields = ['empresa', 'fecha_creacion', 'fecha_modificacion']
    
    def validate_identificacion(self, value):
        """Validar que la identificación sea única para la empresa"""
        request = self.context.get('request')
        empresa = active_empresa(request)
        instance = self.instance

        if instance:
            if Cliente.objects.filter(
                empresa=empresa, identificacion=value
            ).exclude(id=instance.id).exists():
                raise serializers.ValidationError('Ya existe un cliente con esta identificación')
        else:
            if Cliente.objects.filter(empresa=empresa, identificacion=value).exists():
                raise serializers.ValidationError('Ya existe un cliente con esta identificación')

        return value
    
    def validate(self, data):
        """Validar según tipo de identificación"""
        tipo_identificacion = data.get('tipo_identificacion', getattr(self.instance, 'tipo_identificacion', None))
        identificacion = data.get('identificacion', getattr(self.instance, 'identificacion', ''))

        if self.instance and 'identificacion' not in data and 'tipo_identificacion' not in data:
            return data

        if tipo_identificacion == '04' and not ruc_ec_formato_valido(identificacion):
            raise serializers.ValidationError({
                'identificacion': 'Ingresa un RUC ecuatoriano válido.'
            })
        elif tipo_identificacion == '05' and not cedula_ec_valida(identificacion):
            raise serializers.ValidationError({
                'identificacion': 'La cédula no supera la validación del dígito verificador.'
            })
        elif tipo_identificacion == '06' and len(identificacion) < 5:
            raise serializers.ValidationError({
                'identificacion': 'El pasaporte debe tener al menos 5 caracteres'
            })

        return data
