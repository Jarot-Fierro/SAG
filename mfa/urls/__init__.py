from django.urls import path

from mfa.views.verificacion import verificar_otp

app_name = 'mfa'

urlpatterns = [
    path('verificar/', verificar_otp, name='verificar'),
]
