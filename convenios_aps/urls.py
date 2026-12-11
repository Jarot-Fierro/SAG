from django.urls import path
from .views import mantenedores, convenios
from .views import documentos, word

app_name = 'convenios_aps'

urlpatterns = [
    path('documentos/word/subir/', word.subir, name='word_subir'),
    path('documentos/word/<int:pk>/estado/', word.estado, name='word_estado'),
    path('documentos/word/<int:pk>/descargar/', word.descargar, name='word_descargar'),
    path('documentos/descargar-html/', documentos.importar_documento, {'descargar_html': True}, name='documento_descargar_html'),
    path('documentos/previsualizar-pdf/', documentos.previsualizar_pdf, name='documento_previsualizar_pdf'),
    path('convenios/<int:pk>/documento/pdf/', documentos.descargar_pdf, name='documento_pdf'),
    path('documentos/importar/', documentos.importar_documento, name='documento_importar'),
    path('convenios/<int:pk>/documento/historial/', documentos.historial_documento, name='documento_historial'),
    path('convenios/<int:pk>/documento/restaurar/<int:revision>/', documentos.restaurar_revision, name='documento_restaurar'),
    path('mantenedores/tipos-convenio/', mantenedores.TipoConvenioAPSListView.as_view(), name='tipo_convenio_list'),
    path('mantenedores/tipos-convenio/crear/', mantenedores.TipoConvenioAPSCreateView.as_view(), name='tipo_convenio_create'),
    path('mantenedores/tipos-convenio/<int:pk>/editar/', mantenedores.TipoConvenioAPSUpdateView.as_view(), name='tipo_convenio_update'),
    path('mantenedores/tipos-convenio/<int:pk>/desactivar/', mantenedores.TipoConvenioAPSDeactivateView.as_view(), name='tipo_convenio_deactivate'),
    path('mantenedores/tipos-establecimiento/', mantenedores.TipoEstablecimientoListView.as_view(), name='tipo_establecimiento_list'),
    path('mantenedores/tipos-establecimiento/crear/', mantenedores.TipoEstablecimientoCreateView.as_view(), name='tipo_establecimiento_create'),
    path('mantenedores/tipos-establecimiento/<int:pk>/editar/', mantenedores.TipoEstablecimientoUpdateView.as_view(), name='tipo_establecimiento_update'),
    path('mantenedores/tipos-establecimiento/<int:pk>/desactivar/', mantenedores.TipoEstablecimientoDeactivateView.as_view(), name='tipo_establecimiento_deactivate'),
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
