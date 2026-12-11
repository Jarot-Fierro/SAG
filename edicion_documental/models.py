from uuid import uuid4

from django.conf import settings
from django.db import models


class WordPiloto(models.Model):
    nombre = models.CharField(max_length=255)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)
    original = models.BinaryField()
    editado = models.BinaryField(null=True)
    guardado = models.DateTimeField(null=True)
    clave_editor = models.UUIDField(default=uuid4, editable=False)
    es_convenio_aps = models.BooleanField(default=False)
