from django.conf import settings
from django.db import models


class Choices(models.Model):
    choice = models.TextField(max_length=5000, verbose_name="Opción")
    is_answer = models.BooleanField(default=False, verbose_name="Es respuesta")

    def __str__(self):
        return self.choice

    class Meta:
        verbose_name = 'Opción'
        verbose_name_plural = 'Opciones'


class Questions(models.Model):
    question = models.TextField(max_length=10000, verbose_name="Pregunta")
    question_type = models.CharField(max_length=20, verbose_name="Tipo de pregunta")
    required = models.BooleanField(default=False, verbose_name="Requerida")
    answer_key = models.TextField(max_length=5000, blank=True, verbose_name="Respuesta correcta")
    score = models.IntegerField(blank=True, default=0, verbose_name="Puntaje")
    feedback = models.TextField(max_length=5000, null=True, verbose_name="Retroalimentación")
    choices = models.ManyToManyField(Choices, related_name="choices", verbose_name="Opciones")

    def __str__(self):
        return self.question

    class Meta:
        verbose_name = 'Pregunta'
        verbose_name_plural = 'Preguntas'


class Answer(models.Model):
    answer = models.TextField(max_length=5000, verbose_name="Respuesta")
    answer_to = models.ForeignKey(Questions, on_delete=models.CASCADE, related_name="answer_to",
                                  verbose_name="Respuesta a")

    def __str__(self):
        return f"{self.answer_to.question} -> {self.answer}"

    class Meta:
        verbose_name = 'Respuesta'
        verbose_name_plural = 'Respuestas'


class Form(models.Model):
    code = models.CharField(max_length=30, verbose_name="Código")
    title = models.CharField(max_length=200, verbose_name="Título")
    description = models.TextField(max_length=10000, blank=True, verbose_name="Descripción")
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="creator", verbose_name="Creador")
    background_color = models.CharField(max_length=20, default="#d9efed", verbose_name="Color de fondo")
    text_color = models.CharField(max_length=20, default="#272124", verbose_name="Color del texto")
    collect_email = models.BooleanField(default=False, verbose_name="Recopilar correo")
    collect_rut = models.BooleanField(default=False, verbose_name="Recopilar RUT")
    authenticated_responder = models.BooleanField(default=False, verbose_name="Requiere autenticación")
    edit_after_submit = models.BooleanField(default=False, verbose_name="Editar después de enviar")
    confirmation_message = models.TextField(max_length=10000, default="Su respuesta ha sido registrada.",
                                            verbose_name="Mensaje de confirmación")
    is_quiz = models.BooleanField(default=False, verbose_name="Es cuestionario")
    allow_view_score = models.BooleanField(default=True, verbose_name="Permitir ver puntaje")
    is_public = models.BooleanField(default=False, verbose_name="Está Publicado?")
    collect_token = models.BooleanField(default=False, verbose_name="Recopilar Token")
    start_date = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de inicio")
    end_date = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de cierre")
    establecimientos = models.ManyToManyField('core.Establecimiento',blank=True,verbose_name='Establecimientos')
    createdAt = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de creación")
    updatedAt = models.DateTimeField(auto_now=True, verbose_name="Fecha de actualización")
    questions = models.ManyToManyField(Questions, related_name="questions", verbose_name="Preguntas")

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = 'Formulario'
        verbose_name_plural = 'Formularios'


class Responses(models.Model):
    response_code = models.CharField(max_length=20, verbose_name="Código de respuesta")
    response_to = models.ForeignKey(Form, on_delete=models.CASCADE, related_name="response_to",
                                    verbose_name="Respuesta al formulario")
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="formularios_responses", verbose_name="Usuario que responde",
    )
    responder_ip = models.CharField(max_length=30, verbose_name="IP del participante")
    responder = models.ForeignKey('formularios.Funcionario', on_delete=models.CASCADE, related_name="responder", blank=True, null=True,
                                  verbose_name="Participante")
    responder_email = models.EmailField(blank=True, verbose_name="Correo del participante")
    responder_rut = models.CharField(max_length=12, blank=True, verbose_name="RUT del participante")
    response = models.ManyToManyField(Answer, related_name="response", verbose_name="Respuestas")
    is_test = models.BooleanField(default=False, verbose_name="Es de prueba")

    def __str__(self):
        return f"Respuesta {self.response_code} - {self.response_to.title}"

    class Meta:
        verbose_name = 'Envío Formulario'
        verbose_name_plural = 'Envío Formularios'


class FormToken(models.Model):
    form = models.ForeignKey(Form, on_delete=models.CASCADE)
    funcionario = models.ForeignKey('formularios.Funcionario', on_delete=models.CASCADE)
    token = models.CharField(max_length=64, unique=True)
    tokencopy = models.CharField(max_length=64, blank=True, null=True, verbose_name="Copia del Token")
    expiration_date = models.DateTimeField()
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self):
        from django.utils import timezone
        return not self.used and self.expiration_date > timezone.now()

    def __str__(self):
        return f"Token para {self.funcionario} - {self.form}"


class Funcionario(models.Model):
    # Opciones para campos con valores fijos
    GENERO_CHOICES = [
        ('M', 'Masculino'),
        ('F', 'Femenino'),
        ('O', 'Otro'),
    ]

    TIPO_TRANSITORIO_CHOICES = [
        ('S', 'Sí'),
        ('N', 'No'),
    ]

    # Campos según la estructura proporcionada
    rut = models.CharField(max_length=12, unique=True, verbose_name='RUT')
    dv = models.CharField(max_length=1, verbose_name='Dígito Verificador')
    nombre_funcionario = models.CharField(max_length=255, verbose_name='Nombre Funcionario')
    correo = models.EmailField(max_length=254, blank=True, null=True, verbose_name='Correo Electrónico')
    descripcion_planta = models.CharField(max_length=100, verbose_name='Descripción Planta')
    descripcion_calidad_juridica = models.CharField(max_length=100, verbose_name='Descripción Calidad Jurídica')
    genero = models.CharField(max_length=1, choices=GENERO_CHOICES, verbose_name='Género')
    descripcion_isapre = models.CharField(max_length=100, blank=True, null=True, verbose_name='Descripción Isapre')
    descripcion = models.CharField(max_length=100, blank=True, null=True, verbose_name='Descripción')
    ley = models.CharField(max_length=50, verbose_name='Ley')
    numero_horas = models.IntegerField(verbose_name='Número horas')
    descripcion_establecimiento = models.CharField(max_length=200, verbose_name='Descripción Establecimiento')
    establecimiento = models.ForeignKey('core.Establecimiento', blank=True, null=True, on_delete=models.CASCADE ,verbose_name='Establecimientos')
    fecha_nacimiento = models.DateField(verbose_name='Fecha Nacimiento',  null=True, blank=True)
    fecha_inicio_contrato = models.DateField(verbose_name='Fecha Inicio Contrato',  null=True, blank=True)
    fecha_termino_contrato = models.DateField(verbose_name='Fecha Término Contrato', null=True, blank=True)
    fecha_alejamiento = models.DateField(verbose_name='Fecha Alejamiento', null=True, blank=True)
    transitorio = models.CharField(max_length=1, choices=TIPO_TRANSITORIO_CHOICES, verbose_name='Transitorio')

    # Metadatos
    fecha_importacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha Importación')
    ultima_actualizacion = models.DateTimeField(auto_now=True, verbose_name='Última Actualización')
    activo = models.BooleanField(default=True, verbose_name='Activo')

    class Meta:
        verbose_name = 'Funcionario'
        verbose_name_plural = 'Funcionarios'
        ordering = ['nombre_funcionario']
        indexes = [
            models.Index(fields=['rut']),
            models.Index(fields=['descripcion_planta']),
            models.Index(fields=['fecha_inicio_contrato']),
        ]

    def __str__(self):
        return f"{self.nombre_funcionario} - {self.rut}"

    def esta_activo(self):
        """Verifica si el contrato está activo basado en las fechas"""
        from datetime import date
        return self.fecha_inicio_contrato <= date.today() <= self.fecha_termino_contrato