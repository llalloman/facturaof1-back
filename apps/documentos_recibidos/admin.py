from django.contrib import admin

from .models import BuzonFiscal


@admin.register(BuzonFiscal)
class BuzonFiscalAdmin(admin.ModelAdmin):
    list_display = ('direccion', 'empresa', 'proveedor', 'activo', 'fecha_creacion')
    list_filter = ('activo', 'proveedor')
    search_fields = ('direccion', 'empresa__ruc', 'empresa__razon_social')
