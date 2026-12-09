from django.urls import path

from . import views, views_prueba

app_name = 'firmas'
urlpatterns = [
    path('', views.firmar, name='firmar'),
    path('etiqueta/', views.vista_etiqueta, name='etiqueta'),
    path('geometria/', views.vista_geometria, name='geometria'),
    path('documentos/<uuid:operacion>/', views.resultado, name='documento'),
    path('documentos/<uuid:operacion>/<str:tipo>/', views.descargar, name='descargar_documento'),
    path('prueba/', views_prueba.prueba, name='prueba'),
    path('prueba/etiqueta/', views_prueba.vista_etiqueta, name='vista_etiqueta'),
    path('prueba/geometria/', views_prueba.vista_geometria, name='vista_geometria'),
    path('prueba/<uuid:operacion>/', views_prueba.resultado, name='resultado'),
    path('prueba/<uuid:operacion>/<str:tipo>/', views_prueba.descargar, name='descargar'),
]
