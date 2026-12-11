from django.urls import path

from . import vistas_word as vistas

app_name = 'word_piloto'
urlpatterns = [
    path('', vistas.lista, name='lista'),
    path('<int:pk>/editar/', vistas.editor, name='editor'),
    path('<int:pk>/descargar/', vistas.descargar, name='descargar'),
    path('<int:pk>/fuente/<uuid:clave>/', vistas.fuente, name='fuente'),
    path('<int:pk>/callback/', vistas.callback, name='callback'),
]
