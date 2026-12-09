# Integración con FirmaGob

La app permite revisar un PDF, ubicar su sello visible y firmarlo con FirmaGob.
El flujo atendido usa el certificado del funcionario y su OTP. También existe
un sandbox desatendido independiente para pruebas de integración.

## Estructura

| Archivos                                                                  | Función                                                                        |
|---------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| `views.py`, `forms.py`, `servicios/apis_firmagob.py`                      | Firma atendida con OTP, tanto en certificación como en producción.             |
| `integracion.py`                                                          | Vista base `FirmaDocumentoView` para documentos existentes de otras apps.      |
| `servicios/integracion.py`                                                | Tokens vinculados al documento y coordinación de la firma desde un formulario. |
| `templates/firmas/componentes/formulario.html`                            | Formulario, autorización y visor reutilizables.                                |
| `templates/firmas/documento.html`                                         | Pantalla predeterminada de la vista base reutilizable.                         |
| `views_prueba.py`, `forms_prueba.py`, `servicios/apis_firmagob_prueba.py` | Sandbox público desatendido, sin OTP.                                          |
| `templates/firmas/prueba/otp.html`, `resultado_otp.html`                  | Pantallas del flujo atendido; conservan estos nombres en ambos ambientes.      |
| `templates/firmas/prueba/sandbox.html`, `resultado_sandbox.html`          | Pantallas del sandbox desatendido.                                             |
| `static/firmas/js/prueba.js`, `css/prueba.css`                            | Visor y controles compartidos por ambos flujos.                                |
| `static/firmas/media/sello_firmagob.png`                                  | Sello visible incorporado al PDF durante la firma.                             |
| `../core/static/core/libs/pdfjs-5.4.624/`                                 | PDF.js, worker, fuentes y demás recursos del visor.                            |

El nombre de un archivo no selecciona el ambiente. En el flujo atendido,
el endpoint utilizado se obtiene de `FIRMAGOB_URL`.

## Configuración

Instalar las dependencias del proyecto en su entorno virtual:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Configurar estas variables en el `.env` de la raíz de SAG. Los valores entre
`<...>` son marcadores que deben sustituirse localmente, no credenciales reales:

```dotenv
FIRMAGOB_URL=https://api.firma.cert.digital.gob.cl/firma/v2/files/tickets
FIRMAGOB_ENTITY=<NOMBRE DE LA IDENTIDAD>
FIRMAGOB_TOKEN_KEY=<API_TOKEN_KEY_DE_CERTIFICACION>
FIRMAGOB_SECRET=<SECRET_DE_CERTIFICACION>
FIRMAGOB_TIMEOUT=30
```

El proyecto también necesita su `DJANGO_SECRET_KEY` en `.env`; se utiliza,
entre otras cosas, para proteger los identificadores de las solicitudes.
La configuración se carga desde el `.env` de SAG y puede ser sobreescrita
por variables ya definidas en el proceso del servidor. Reiniciar Django,
IIS o el proceso que lo hospede después de cambiar el ambiente o las credenciales.

`FIRMAGOB_ENTITY` debe coincidir exactamente con la entidad registrada en la RA.
La entidad registrada es **Servicio de Salud Arauco**; **ERP** es el nombre de la
aplicación y **Ministerio de Salud** la agencia. Estos dos últimos datos no
son campos adicionales del JWT de esta integración.

Para el flujo atendido se utiliza el propósito `Propósito General`.
La aplicación y el certificado del funcionario deben estar habilitados para
esa combinación de RUN, entidad y propósito en el ambiente elegido.

Las credenciales de certificación no deben darse por válidas en producción.
El sandbox público utiliza sus propios datos del manual y no depende de las
credenciales institucionales configuradas para el flujo atendido.

## Requisitos del usuario

Actualmente ambas pantallas propias de `firmas` requieren iniciar sesión como **superusuario**.
Una vista de otra app basada en `FirmaDocumentoView` utiliza la política de permisos
definida por esa app y deniega el acceso si no se implementa expresamente.
Para la firma atendida, el usuario debe tener un `Funcionario` vinculado con:

- RUT válido, incluido su dígito verificador.
- Nombres y apellidos, o nombre completo registrado en `nombre`.
- Cargo.
- Establecimiento con nombre, utilizado como institución en el sello.
- Certificado vigente y habilitado en FirmaGob, con su autenticador OTP.

El nombre, cargo, institución y RUN se obtienen del funcionario del usuario
conectado. No se puede elegir otro titular ni reemplazar esos datos desde el
formulario. La institución visible proviene de su establecimiento; la entidad
enviada en el JWT proviene de `FIRMAGOB_ENTITY`.

## Firmar desde la pantalla

1. Abrir **`/firmas/`**, o entrar mediante «Firmar documento» en la intranet.
2. Comprobar el aviso de ambiente y los datos del funcionario.
3. Seleccionar un PDF de hasta **3.700.000 bytes**. La solicitud completa,
   incluyendo Base64 y sello, no puede superar **5.000.000 bytes**.
4. Revisar la vista previa. Puede arrastrar la firma, usar las flechas del
   teclado o editar página, posición, ancho y alto. Con Mayús y las flechas
   se desplaza en pasos de 10 puntos.
5. Ingresar el OTP vigente de seis dígitos, confirmar que revisó el PDF y
   pulsar **«Firmar y guardar»**.
6. Descargar el original o el firmado desde la pantalla de resultado.

Los valores iniciales son **200 × 90 pt**, página **`LAST`**, a **45 pt** de la
izquierda y **45 pt** desde abajo. Las coordenadas se interpretan sobre la
página orientada; también se consideran los recortes y las rotaciones.
El recuadro debe quedar dentro de la página. Se admiten dimensiones positivas
menores, aunque conviene comprobar que el texto continúe siendo legible.

La vista previa utiliza PDF.js. Para comprobar los límites de las páginas,
SAG recibe y analiza el PDF sin conservarlo en el repositorio de documentos.
La imagen del sello se genera con los mismos datos usados para firmar.
La fecha visible se actualiza al realizar la solicitud definitiva.
Las vistas previas no llaman a la operación de firma de FirmaGob ni necesitan OTP.

Los PDF cifrados, con unidades de página especiales o con un origen de página
no estándar deben exportarse a un PDF estándar antes de usar este flujo.

## Sandbox público

Abrir **`/firmas/prueba/`**, o el enlace «Sandbox» de la intranet.
Este flujo siempre llama a certificación con las credenciales públicas del
manual, RUN `22222222` y propósito `Desatendido`, sin cabecera OTP.

La etiqueta puede mostrar los datos del funcionario vinculado para comprobar
su apariencia, pero **el certificado que firma es el del sandbox**, no el de
esa persona. Las firmas de este flujo no tienen validez productiva.

## Reutilizar la integración en otra app

La integración no contiene dependencias de `convenios_aps` ni se conecta
automáticamente a sus documentos. Cada app conserva el control sobre sus
permisos, sus estados y la relación entre el documento y el resultado firmado.

### Qué reutilizar

| Elemento                                                  | Importación / ubicación                                    | Uso                                                                                                                     |
|-----------------------------------------------------------|------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| `FirmaDocumentoView`                                      | `from firmas.integracion import FirmaDocumentoView`        | Flujo completo para un PDF ya existente: pantalla, vista previa, OTP y firma. Es la opción recomendada para otras apps. |
| `FirmaDocumentoForm`                                      | `from firmas.forms import FirmaDocumentoForm`              | Valida apariencia, OTP y consentimiento sobre bytes suministrados por el servidor, sin campo de subida.                 |
| `FirmaForm`                                               | `from firmas.forms import FirmaForm`                       | Variante que permite al usuario subir un PDF, usada en `/firmas/`.                                                      |
| `AparienciaFirmaForm`                                     | `from firmas.forms import AparienciaFirmaForm`             | Solo los campos del sello; no solicita OTP ni consentimiento.                                                           |
| `DocumentoParaFirmar`                                     | `from firmas.servicios import DocumentoParaFirmar`         | Bytes del PDF, referencia estable del recurso y nombre visible.                                                         |
| `crear_operacion_documento`                               | `from firmas.servicios import crear_operacion_documento`   | Crea una autorización de formulario vinculada al usuario, a la referencia y al SHA-256 del PDF.                         |
| `validar_operacion_documento`                             | `from firmas.servicios import validar_operacion_documento` | Valida el token y devuelve el UUID de operación; caduca a los 30 minutos.                                               |
| `firmar_documento_formulario`                             | `from firmas.servicios import firmar_documento_formulario` | Valida formulario y token, obtiene al titular actual, firma y guarda los archivos. Devuelve `FirmaGuardada`.            |
| `FirmaGuardada`                                           | `from firmas.servicios import FirmaGuardada`               | Resultado con `operacion`, `referencia`, `carpeta`, `original` y `firmado`. Las tres últimas son rutas `Path`.          |
| `titular_usuario`                                         | `from firmas.servicios import titular_usuario`             | Obtiene nombre, cargo, institución, RUN y entidad del usuario vinculado.                                                |
| `AparienciaFirma`                                         | `from firmas.servicios import AparienciaFirma`             | Configura título, detalle, página y dimensiones del sello.                                                              |
| `firmar_pdf`                                              | `from firmas.servicios import firmar_pdf`                  | Firma y devuelve los bytes, sin archivarlos; el llamador debe conservarlos y controlar reenvíos.                        |
| `firmar_y_guardar`                                        | `from firmas.servicios import firmar_y_guardar`            | Servicio de bajo nivel para firmar y guardar; devuelve la carpeta privada.                                              |
| `imagen_firma`, `geometria_pdf`, `validar_pdf_apariencia` | `from firmas.servicios import ...`                         | Generación del sello y validación de la vista previa. No firman ni solicitan OTP.                                       |

### Opción recomendada: vista base para un documento existente

La app debe implementar tres puntos:

1. `test_func()`: permisos sobre el documento y su estado. Por defecto devuelve
   `False`, incluso para un superusuario; no hay permisos implícitos.
2. `obtener_documento()`: cargar desde almacenamiento del servidor el PDF actual
   y devolver `DocumentoParaFirmar`. No aceptar una ruta ni otro PDF desde el POST.
3. `firma_realizada(resultado)`: asociar la operación a su registro y decidir
   la respuesta. Si no se sobrescribe, se descarga el PDF firmado; los archivos
   permanecen guardados en el repositorio privado de `firmas`.

Ejemplo orientativo para una app llamada `mi_app`. Los nombres de modelo,
campos, estados y permisos deben adaptarse al módulo real; este ejemplo no
añade esos campos ni modifica otra app:

```python
# mi_app/views.py
from django.shortcuts import get_object_or_404, redirect
from django.utils.functional import cached_property

from firmas.integracion import FirmaDocumentoView
from firmas.servicios import DocumentoParaFirmar
from .models import Documento


class FirmarDocumentoView(FirmaDocumentoView):
    titulo_pagina = 'Firmar documento principal'

    @cached_property
    def registro(self):
        return get_object_or_404(Documento, pk=self.kwargs['pk'])

    def test_func(self):
        return (
                self.request.user.has_perm('mi_app.firmar_documento')
                and self.registro.creado_por_id == self.request.user.pk
                and self.registro.estado == 'aprobado'
        )

    def obtener_documento(self):
        with self.registro.pdf.open('rb') as archivo:
            contenido = archivo.read()
        return DocumentoParaFirmar(
            contenido=contenido,
            referencia=f'mi_app:documento:{self.registro.pk}',
            nombre=f'documento-{self.registro.pk}.pdf',
        )

    def firma_realizada(self, resultado):
        # Campos ilustrativos: la app define cómo registrar y consultar la firma.
        self.registro.firma_operacion = resultado.operacion
        self.registro.firmado_por = self.request.user
        self.registro.save(update_fields=['firma_operacion', 'firmado_por'])
        return redirect('mi_app:detalle', pk=self.registro.pk)
```

```python
# mi_app/urls.py
from django.urls import path
from .views import FirmarDocumentoView

urlpatterns = [
    path('documentos/<int:pk>/firmar/', FirmarDocumentoView.as_view(), name='firmar_documento'),
]
```

La misma URL resuelve las operaciones del visor, con idénticos permisos:

| Solicitud                | Acción                                                                                     |
|--------------------------|--------------------------------------------------------------------------------------------|
| `GET` sin `accion`       | Pantalla y token de autorización.                                                          |
| `GET ?accion=pdf`        | Entrega privada del PDF existente para dibujarlo en el visor.                              |
| `POST ?accion=geometria` | Calcula la geometría del PDF actual del servidor. Ignora archivos enviados por el cliente. |
| `POST ?accion=etiqueta`  | Genera la imagen del sello con el funcionario conectado, sin OTP.                          |
| `POST` sin `accion`      | Valida OTP, consentimiento y token; firma el documento actual y llama a `firma_realizada`. |

No se deben utilizar directamente los endpoints de vista previa de `/firmas/`
para saltarse los permisos de la app: esas vistas propias requieren superusuario.
La vista base permite definir una política distinta y la comprueba también
al obtener el PDF y en cada petición de vista previa.
Las rutas de documento deben identificar el recurso mediante parámetros de
la URL, como `pk`; la vista base no conserva filtros de la cadena de consulta
para determinar qué documento se firma.

La referencia debe ser estable y distinguir recursos de distintas apps.
El token no contiene el PDF ni el OTP. Si el documento cambia entre la revisión
y la firma, o si se usa el token con otro usuario o referencia, se rechaza la
operación antes de llamar a FirmaGob. Un token no sustituye los permisos.

Si el documento puede cambiar mientras FirmaGob responde, la app también debe
comprobar la versión al asociar el resultado y conservar la relación con el
original efectivamente firmado. No sobrescribir una versión nueva con una firma
de la anterior. La llamada remota se realiza antes del hook de asociación;
si falla el guardado de la relación en la otra app, recuperar los archivos y
el UUID ya guardados en `firmas` en lugar de solicitar otra firma a ciegas.

### Usar solo el formulario y el coordinador

Para una vista personalizada que ya compruebe permisos y cargue el PDF:

```python
from firmas.forms import FirmaDocumentoForm
from firmas.servicios import (
    DocumentoParaFirmar, crear_operacion_documento,
    firmar_documento_formulario, titular_usuario,
)

# Obtener bytes y referencia actuales desde el servidor en GET y POST.
documento = DocumentoParaFirmar(pdf, referencia='mi_app:documento:123', nombre='acta.pdf')
titular = titular_usuario(request.user)

if request.method == 'POST':
    form = FirmaDocumentoForm(
        request.POST, pdf=documento.contenido, funcionario=titular.datos,
    )
    if form.is_valid():
        resultado = firmar_documento_formulario(form, request.user, documento)
        # Asociar resultado.operacion al registro y responder desde la app.
        # resultado.original y resultado.firmado son rutas privadas.
else:
    form = FirmaDocumentoForm(
        pdf=documento.contenido, funcionario=titular.datos,
        initial={'operacion': crear_operacion_documento(request.user, documento)},
    )
```

Capturar `ErrorFirma`, `OperacionRepetida` y `ErrorGuardadoFirma` según el flujo
de recuperación descrito más abajo. No reenviar el OTP a tareas de fondo ni
guardarlo en sesión, modelos o registros. El formulario no vuelve a mostrar
el valor ingresado al renderizar un error.

### Reutilizar las plantillas y el visor

`FirmaDocumentoView` utiliza `firmas/documento.html`. Se puede cambiar
`template_name` por una plantilla propia para conservar el menú de la app.
Dentro de ella, incluir:

```django
{% load static %}
{# En el bloque styles de la plantilla base: #}
<link rel="stylesheet" href="{% static 'firmas/css/prueba.css' %}">

{# En el bloque content: #}
{% include 'firmas/componentes/formulario.html' %}

{# En el bloque scripts: #}
<script type="module" src="{% static 'firmas/js/prueba.js' %}"></script>
```

El contexto suministrado por la vista base incluye `form`, `funcionario_firma`,
`certificacion`, `documento_nombre`, `documento_url`, `etiqueta_url`,
`geometria_url`, `form_action` y `nuevo_documento_url`. Se puede configurar
`volver_url` con una URL obtenida en el servidor. No tomarla directamente del
POST o de un parámetro de redirección sin validar.

El componente permite un formulario por página, sin prefijo de campos, y se
encarga de mostrar el PDF existente sin solicitar su subida. Si se usa fuera
de la vista base, la app debe suministrar esos contextos y endpoints, mantener
la protección CSRF y configurar los permisos de cada petición.

### Servicio de bajo nivel

Ejemplo para una vista que ya haya comprobado sus permisos y obtenido el
consentimiento del usuario. `pdf` representa los bytes del documento y `otp`
el código ingresado en la solicitud actual:

```python
from uuid import uuid4

from firmas.servicios.apis_firmagob import (
    AparienciaFirma,
    firmar_y_guardar,
    titular_usuario,
)

titular = titular_usuario(request.user)
apariencia = AparienciaFirma(funcionario=titular.datos)

# Generar la operación una sola vez; reutilizarla permite detectar reenvíos.
operacion = uuid4()
carpeta = firmar_y_guardar(
    pdf,
    request.user.pk,
    operacion,
    titular,
    otp,
    apariencia=apariencia,
)
# carpeta / 'original.pdf' y carpeta / 'firmado.pdf'
```

El servicio no sustituye los controles de acceso de la vista. En un flujo web,
el identificador de operación debe estar protegido y vinculado al usuario,
como se hace en `views.py`; no se debe generar uno nuevo automáticamente
por cada reintento de la misma petición.

## Guardado, errores y recuperación

El almacenamiento predeterminado es privado y está fuera de `MEDIA_ROOT`:

```text
var/firmas/atendida/<usuario_id>/<operacion>/
    original.pdf
    solicitud.json
    firmado.pdf
```

`solicitud.json` contiene los datos del titular, entidad, fecha y hash del
original, y la referencia de la otra app si se utiliza el coordinador.
No incluye OTP, JWT ni credenciales. El sandbox guarda sus documentos
en `var/firmas/<usuario_id>/<operacion>/`.
Estos directorios deben tener permisos de escritura para el proceso Django.
Las descargas comprueban autenticación, permisos y propietario de la operación.

FirmaGob no conserva los documentos: SAG debe respaldar su repositorio.
Si se elimina `var/firmas/`, se pierden los PDF y sus registros, y los enlaces
anteriores dejan de funcionar.

- `ErrorFirma`: configuración, validación, error remoto o respuesta incoherente.
  Revisar el mensaje mostrado antes de iniciar otra solicitud.
- `OperacionRepetida`: el identificador de operación ya fue utilizado.
  No se vuelve a llamar a FirmaGob.
- `ErrorGuardadoFirma`: FirmaGob devolvió el firmado, pero falló su guardado.
  La vista entrega el archivo como `firmado-recuperar-<operacion>.pdf`;
  descargarlo y conservarlo, porque no pudo archivarse normalmente en SAG.

No hay reintentos automáticos. Un timeout no permite asegurar si se completó
la firma remota. Un rechazo de OTP tampoco debe resolverse repitiendo el mismo
código; el proveedor puede bloquear intentos erróneos repetidos. Para iniciar
otra solicitud explícita desde la pantalla, usar «Nuevo documento».

## Pasar a producción

El flujo atendido utiliza el mismo código en ambos ambientes. Cuando la
aplicación y los certificados estén habilitados en producción:

1. Cambiar `FIRMAGOB_URL` a
   `https://api.firma.digital.gob.cl/firma/v2/files/tickets`.
2. Configurar `FIRMAGOB_TOKEN_KEY` y `FIRMAGOB_SECRET` de producción, y confirmar
   la entidad exacta en `FIRMAGOB_ENTITY`.
3. Reiniciar el servidor y comprobar que la pantalla identifique producción.
4. Realizar una firma controlada con el titular autorizado y su OTP.

No hace falta duplicar módulos ni cambiar imports. El sandbox permanece
separado y siempre usa certificación. Mantener las credenciales de producción
fuera del equipo de desarrollo si allí solo se harán pruebas.

## Seguridad y comprobaciones

No versionar `.env`, certificados privados, OTP, documentos ni auditorías.
La app no guarda el OTP y lo envía a FirmaGob únicamente en la cabecera `OTP`
de la petición HTTPS de firma. La contraseña del PDF no se solicita ni se guarda.
El sello PNG y las librerías del visor son recursos públicos versionables.

Ejecutar desde la raíz de SAG:

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py test firmas --noinput
```

Las pruebas automatizadas simulan las respuestas de FirmaGob; no prueban una
firma productiva ni requieren ingresar un OTP real. Al desplegar los recursos
estáticos, incluir también PDF.js completo, su worker, fuentes, CMaps y WASM,
y el sello. En IIS, comprobar el servicio de archivos `.mjs` y `.wasm`.
