from django.urls import path

from . import views_otp, views_prueba

app_name = 'firmas'
urlpatterns = [
    path('', views_otp.firmar, name='firmar'),
    path('etiqueta/', views_otp.vista_etiqueta, name='etiqueta'),
    path('geometria/', views_otp.vista_geometria, name='geometria'),
    path('documentos/<uuid:operacion>/', views_otp.resultado, name='documento'),
    path('documentos/<uuid:operacion>/<str:tipo>/', views_otp.descargar, name='descargar_documento'),
    path('prueba/', views_prueba.prueba, name='prueba'),
    path('prueba/etiqueta/', views_prueba.vista_etiqueta, name='vista_etiqueta'),
    path('prueba/geometria/', views_prueba.vista_geometria, name='vista_geometria'),
    path('prueba/<uuid:operacion>/', views_prueba.resultado, name='resultado'),
    path('prueba/<uuid:operacion>/<str:tipo>/', views_prueba.descargar, name='descargar'),
]
