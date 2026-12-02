from django.urls import path
from .views import mantenedores, convenios

app_name = 'convenios_aps'

urlpatterns = [
    path('mantenedores/tipos-convenio/', mantenedores.TipoConvenioAPSListView.as_view(), name='tipo_convenio_list'),
    path('mantenedores/tipos-convenio/crear/', mantenedores.TipoConvenioAPSCreateView.as_view(), name='tipo_convenio_create'),
    path('mantenedores/tipos-convenio/<int:pk>/editar/', mantenedores.TipoConvenioAPSUpdateView.as_view(), name='tipo_convenio_update'),
    path('mantenedores/tipos-convenio/<int:pk>/desactivar/', mantenedores.TipoConvenioAPSDeactivateView.as_view(), name='tipo_convenio_deactivate'),
    path('mantenedores/tipos-establecimiento/', mantenedores.TipoEstablecimientoListView.as_view(), name='tipo_establecimiento_list'),
    path('mantenedores/tipos-establecimiento/crear/', mantenedores.TipoEstablecimientoCreateView.as_view(), name='tipo_establecimiento_create'),
    path('mantenedores/tipos-establecimiento/<int:pk>/editar/', mantenedores.TipoEstablecimientoUpdateView.as_view(), name='tipo_establecimiento_update'),
    path('mantenedores/tipos-establecimiento/<int:pk>/desactivar/', mantenedores.TipoEstablecimientoDeactivateView.as_view(), name='tipo_establecimiento_deactivate'),
    path('mantenedores/unidades-operativas/', mantenedores.UnidadOperativaListView.as_view(), name='unidad_operativa_list'),
    path('mantenedores/unidades-operativas/crear/', mantenedores.UnidadOperativaCreateView.as_view(), name='unidad_operativa_create'),
    path('mantenedores/unidades-operativas/<int:pk>/editar/', mantenedores.UnidadOperativaUpdateView.as_view(), name='unidad_operativa_update'),
    path('mantenedores/unidades-operativas/<int:pk>/desactivar/', mantenedores.UnidadOperativaDeactivateView.as_view(), name='unidad_operativa_deactivate'),
    path('mantenedores/archivos/', mantenedores.ArchivoConvenioAPSListView.as_view(), name='archivo_list'),
    path('mantenedores/archivos/crear/', mantenedores.ArchivoConvenioAPSCreateView.as_view(), name='archivo_create'),
    path('mantenedores/archivos/<int:pk>/editar/', mantenedores.ArchivoConvenioAPSUpdateView.as_view(), name='archivo_update'),
    path('mantenedores/archivos/<int:pk>/desactivar/', mantenedores.ArchivoConvenioAPSDeactivateView.as_view(), name='archivo_deactivate'),
    path('convenios/', convenios.CrearConvenioAPSListView.as_view(), name='convenio_list'),
    path('convenios/crear/', convenios.CrearConvenioAPSCreateView.as_view(), name='convenio_create'),
    path('convenios/<int:pk>/editar/', convenios.CrearConvenioAPSUpdateView.as_view(), name='convenio_update'),
    path('convenios/<int:pk>/desactivar/', convenios.CrearConvenioAPSDeactivateView.as_view(), name='convenio_deactivate'),
    path('archivos/<int:pk>/descargar/', mantenedores.archivo_descargar, name='archivo_download'),
]
