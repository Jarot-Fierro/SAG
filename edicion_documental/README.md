# Edición documental

Componente compartido para importar `.docx` con Mammoth y editar HTML con TinyMCE.
No tiene modelos, tablas documentales ni rutas públicas propias. Cada app conserva
el contenido, los permisos, las reglas de negocio y el historial de sus documentos.

## Instalación

Instalar las dependencias de `requirements.txt` (Mammoth y nh3 incluidos) y registrar
`edicion_documental.apps.EdicionDocumentalConfig` en `INSTALLED_APPS`.
En despliegues con estáticos recopilados, ejecutar `python manage.py collectstatic`.
TinyMCE utiliza la biblioteca local existente en `core/static/core/libs/tinymce/`.
La configuración existente usa `license_key: 'gpl'`; su distribución debe respetar
la licencia de TinyMCE o configurarse con la licencia comercial que corresponda.

## Flujo

1. La app consumidora autoriza un POST de importación con CSRF y valida
   `ImportarDocumentoForm(request.POST, request.FILES)`.
2. Se lee el Word de forma temporal, se comprueba su estructura ZIP y se convierte
   con Mammoth. No se guarda el archivo en un `FileField` ni en la base de datos.
   Django puede usar temporales de subida y se encarga de cerrarlos al terminar.
3. La vista devuelve `{'html': resultado.html, 'advertencias': resultado.advertencias}`.
4. El importador coloca el HTML en TinyMCE. Importar no guarda el documento.
5. El formulario de la app consumidora valida el HTML y guarda su propio modelo.
6. La app consumidora registra, consulta y restaura sus revisiones.

Junto a «Importar Word» se ofrece «Descargar HTML de conversión». Seleccionar un
DOCX y pulsarlo envía un POST al endpoint de descarga, que reutiliza la conversión y descarga un archivo
`<nombre>_conversion.html` sin cargar el contenido en TinyMCE ni guardar registros.
Incluye exactamente el fragmento HTML de la conversión actual (Mammoth, recuperación
de formato OOXML y saneamiento), con imágenes embebidas, dentro de una envoltura
HTML mínima con UTF-8. No agrega estilos del editor ni pasa por WeasyPrint/PDF.js.
Puede abrirse en un navegador o inspeccionarse como código para distinguir las
pérdidas de conversión de los cambios posteriores del editor o del PDF.
La respuesta se entrega desde Django con `Content-Disposition: attachment`, sin
depender de enlaces `blob:`. El envío utiliza un formulario temporal independiente
con CSRF y el archivo seleccionado; no valida ni envía los demás campos del convenio.

## API reutilizable

| Componente | Ubicación | Contrato |
|---|---|---|
| `importar_docx(archivo)` | `servicios/importacion.py` | Archivo binario con `name`, `seek` y `read`; devuelve `ResultadoImportacion`. |
| `ResultadoImportacion` | `servicios/importacion.py` | Dataclass con `html: str` y `advertencias: list[str]`. |
| `ErrorImportacion` | `servicios/importacion.py` | Subclase de `ValidationError` para archivos inválidos o conversiones fallidas. |
| `sanear_html(contenido)` | `servicios/html.py` | Devuelve HTML permitido; puede lanzar `ValidationError` por tamaño. Usar también antes de persistir HTML editado. |
| `FormatoDocx` | `servicios/formato_docx.py` | Capa interna de formato OOXML: `preparar()` produce una copia temporal y un mapa para Mammoth; `aplicar(html)` resuelve las anotaciones antes del saneamiento. Normalmente se utiliza a través de `importar_docx`. |
| `imagen_a_uri(datos)` / `leer_imagen_embebida(uri)` | `servicios/imagenes.py` | Valida imágenes raster y convierte/lee PNG y JPEG embebidos; se reutiliza al importar, sanear y generar PDF. |
| `resumir_imagenes(contenido)` | `servicios/imagenes.py` | Oculta cadenas base64 en la vista de código del historial, sin alterar el HTML almacenado o restaurado. |
| `calcular_tabulaciones(...)` | `servicios/tabulaciones.py` | Capa interna: calcula espaciadores según paradas, alineación y métricas de fuente. |
| `ImportarDocumentoForm` | `forms.py` | Campo `archivo`; tras `is_valid()` satisfactorio expone `form.resultado`. No persiste archivos. |
| `PrevisualizarDocumentoForm` | `forms.py` | Valida `contenido` HTML y un `registro_id` opcional. La app consumidora autoriza el registro y genera el PDF sin guardar. |
| `ContenidoHTMLField` | `forms.py` | Campo de formulario que sanea HTML al ejecutar `clean()`. |
| `EditorDocumentalWidget` | `widgets.py` | `Textarea` que incorpora los estáticos mediante `form.media` y activa TinyMCE. Acepta `attrs`. |
| `componentes/importador.html` | `templates/edicion_documental/` | Recibe `importar_url`, `editor_id` y opcionalmente `descargar_html_url`. Requiere el editor dentro de un formulario con CSRF. |
| `componentes/historial.html` | `templates/edicion_documental/` | Recibe `revisiones` y `revision_actual`, sin depender de un modelo concreto. |
| `componentes/preview_pdf.html` | `templates/edicion_documental/` | Recibe `editor_id`, `preview_url` y opcionalmente `object.pk`; usa PDF.js local con páginas y zoom. |

El historial recibe diccionarios con `id`, `fecha`, `usuario`, `motivo`, `html` y
`restaurar_url`. Muestra el HTML escapado, sin ejecutarlo. La restauración envía
un POST con CSRF y el campo `revision` para comprobar concurrencia.

## Integrar otra app

```python
from django import forms
from edicion_documental.forms import ContenidoHTMLField
from edicion_documental.widgets import EditorDocumentalWidget

class MiDocumentoForm(forms.ModelForm):
    contenido = ContenidoHTMLField(required=False, widget=EditorDocumentalWidget())

    class Meta:
        model = MiModelo  # Modelo de la app consumidora
        fields = ['titulo', 'contenido']
```

En la plantilla, dentro del formulario:

```django
{% csrf_token %}
{% include 'edicion_documental/componentes/importador.html' with importar_url=mi_url editor_id=form.contenido.id_for_label %}
{{ form.contenido }}
{{ form.media }}
```

La vista de importación debe comprobar la autorización de esa app, validar
`ImportarDocumentoForm` y devolver el JSON del flujo descrito. El JavaScript envía
el archivo bajo el nombre `archivo`, confirma el reemplazo del contenido existente
y muestra las advertencias como texto. No existe un endpoint que escriba libremente
en cualquier app, modelo o campo.

## Integración con convenios APS

- HTML actual: `CrearConvenioAPS.documento_principal`.
- Historial: heredado de `StandardModelEstablishment` con `django-simple-history`.
  La migración existente `0005` ya incluye el campo HTML histórico.
- Formulario: `FormCrearConvenioAPS`, con el widget compartido y `revision` oculta.
- Guardado: vistas existentes y `convenios_aps/servicios/documentos.py`.
- Importación e historial: `convenios_aps/views/documentos.py`.
- Botón de historial: disponible al editar un convenio guardado.

Rutas (namespace `convenios_aps`):

| Nombre | Método | Función |
|---|---|---|
| `documento_importar` | POST | Convertir Word sin persistirlo. |
| `documento_descargar_html` | POST | Descargar la conversión como HTML adjunto sin persistirla. |
| `documento_previsualizar_pdf` | POST | Generar PDF del contenido del editor sin persistirlo. |
| `convenio_create` | GET/POST | Crear el borrador con los datos obligatorios actuales. |
| `convenio_update` | GET/POST | Reabrir y guardar el borrador. |
| `documento_historial` | GET | Consultar las instantáneas del convenio. |
| `documento_restaurar` | POST | Restaurar solo HTML y crear otra revisión. |

Todos los convenios editables se tratan como borradores en este alcance; no se
agregaron estados de aprobación o publicación. Se conservan las validaciones
obligatorias de contacto y clasificación. Importar no exige completar esos datos,
pero guardar sí. Los anexos siguen siendo archivos permanentes independientes.

### Vista previa antes de guardar

El botón «Vista previa PDF» está disponible en creación y edición. Envía únicamente
el HTML actual de TinyMCE (`contenido`) y, al editar, `registro_id`, con CSRF. No
exige completar los campos obligatorios del convenio ni crea documentos, revisiones
o archivos. El endpoint verifica sesión, establecimiento y acceso al registro cuando
se proporciona un ID. La respuesta PDF lleva `no-store`.

Se utiliza `generar_pdf_contenido()` y la misma plantilla que «Descargar PDF» para
que el diseño coincida con el que tendrá ese contenido una vez guardado. PDF.js
solo muestra los bytes generados por WeasyPrint; no convierte el HTML. Se reutilizan
los recursos locales existentes en `core/static/core/libs/pdfjs-5.4.624/`.

El visor se abre en un popup modal que ocupa toda la ventana del navegador. Muestra
todas las páginas en una columna continua para recorrerlas con scroll, ajustar al
ancho y usar zoom. No requiere avanzar página por página. Reserva el espacio de todo
el documento y renderiza las páginas próximas a la zona visible, liberando los
canvases lejanos para limitar el consumo de memoria. El zoom conserva la posición
relativa de lectura. Se puede cerrar con el botón o Escape, y devuelve el foco al
botón de apertura. Incluye «Actualizar vista previa» dentro del popup.
Al editar el contenido,
avisa que la vista quedó desactualizada: «Actualizar vista previa» vuelve a generarla.
No se genera un PDF con cada pulsación. Cerrar el visor cancela solicitudes y libera
el documento y el canvas. La descarga normal sigue usando la versión guardada.

En otras apps, incluir el componente con su endpoint autorizado, cargar `form.media`
y devolver `application/pdf` para un POST válido o JSON `{'error': '...'}` para un error.

La autorización conserva la política actual de convenios: sesión autenticada,
registro activo y establecimiento del usuario (o superusuario). La importación
también exige establecimiento al usuario no superusuario. Si se agregan roles de
aprobación o permisos más específicos, deben aplicarse en las vistas de esa app.

Al actualizar/restaurar se bloquea el registro dentro de una transacción y se
compara la revisión recibida con la última disponible. Un conflicto conserva el
contenido enviado en el formulario de edición y requiere copiarlo y recargar.
No se fusionan ediciones simultáneas. SQLite no proporciona el mismo bloqueo de
filas que los motores de producción; no usarlo como garantía de escritura concurrente.

El historial guarda instantáneas completas del convenio, incluso cuando solo
cambian sus metadatos. Cada guardado válido puede generar una revisión. Restaurar
solo recupera HTML, mantiene los datos actuales del convenio y registra el motivo.
La pantalla del historial pagina las revisiones en grupos de diez.
Evitar `QuerySet.update()` en los guardados documentales porque omite el historial
habitual de `simple_history`.

## Límites

- Word de hasta 10 MB, hasta 2000 entradas ZIP y 40 MB descomprimidos.
- HTML de hasta 8 MB; etiquetas, atributos, estilos y protocolos permitidos se
  definen en `servicios/html.py`. El saneamiento se aplica al importar y al guardar.
- Se importan texto, títulos, listas y tablas. Se recuperan fuentes, tamaños,
  negritas, cursivas, subrayados, colores, alineación, sangrías, interlineado,
  espaciado y fondos/bordes/ancho proporcional de celdas, combinando estilos
  heredados con formato directo del DOCX. La capa de formato no depende de nombres
  o contenido de un documento particular. Se conservan espacios consecutivos,
  tabulaciones y puntos de relleno usando espaciadores calculados a partir de las
  posiciones Word y métricas de fuentes instaladas. Las líneas con una única
  tabulación derecha (como el índice) se distribuyen en etiqueta, relleno flexible
  y número alineado a la derecha. Los otros espaciadores usan anchos aproximados:
  al cambiar el texto previo puede ser necesario ajustarlos. No equivale a una
  regla de tabulación interactiva de Word.
- Las imágenes raster se guardan como URI `data:image/png` o `data:image/jpeg`
  dentro del HTML de la app consumidora. PNG/JPEG conservan sus bytes originales;
  otros formatos que Pillow reconoce se convierten a PNG (primer fotograma).
  Se recuperan dimensiones de los dibujos y texto alternativo. Límites por imagen:
  6 MB y 20 millones de píxeles. Formatos no compatibles o dañados rechazan la
  importación con un error, en lugar de omitirlos silenciosamente.
  No se crean archivos públicos, registros de imágenes ni recursos temporales que
  puedan caducar. Cada revisión incluye las imágenes: aumenta el tamaño del historial.
  No se permiten imágenes remotas, SVG, archivos locales ni URI data en enlaces.
  Django admite 10 MB de datos del formulario para el HTML y sus metadatos;
  el servidor web/proxy debe admitir también esas solicitudes.
- Encabezados y pies con contenido se incorporan al inicio/final de cada sección,
  con advertencia. Son contenido editable, no encabezados/pies repetidos por página.
  Los números de página originales son valores guardados; no se recalculan.
  Tamaños y márgenes de las secciones viajan en atributos `data-word-*`; el PDF los
  interpreta mediante números acotados para conservar páginas verticales y horizontales.
  Los saltos explícitos de página también se conservan.
- No se garantiza el diseño exacto de Word, la misma paginación, fuentes no instaladas
  ni formatos complejos (por ejemplo, estilos condicionales de tabla u objetos
  flotantes). Los cambios se aplican al volver a importar el Word;
  no se puede recuperar del HTML antiguo el formato que ya se había descartado.
- Convenios APS permite descargar el contenido actual guardado mediante el botón
  «Descargar PDF» al editar un convenio existente (`convenios_aps:documento_pdf`).
  Usa WeasyPrint y la plantilla `convenios_aps/pdf_documento.html`, con página A4
  por defecto y los tamaños/márgenes originales cuando existen secciones importadas.
  Conserva las imágenes embebidas y añade numeración. No incluye cambios sin guardar,
  anexos ni revisiones antiguas y no
  crea entradas de historial. La exportación conserva el control por establecimiento,
  sanea el HTML y bloquea la carga de recursos externos.
- Sin autoguardado, exportación DOCX, comparación visual, edición colaborativa ni
  restauración de archivos adjuntos. El historial muestra el HTML de cada revisión.
- No guardar HTML desde rutas alternativas sin aplicar `sanear_html` antes de
  mostrarlo como HTML. El administrador estándar puede editar el campo como texto;
  la edición normal siempre vuelve a sanearlo.

## Pruebas

```text
python manage.py test edicion_documental convenios_aps --noinput
python manage.py check
```


## Hojas en el editor

`paginacion.js` calcula separaciones visuales al importar y editar, usando las
dimensiones y los m?rgenes de cada secci?n DOCX (A4 y 72 pt por defecto).
Los saltos expl?citos `break-before:page` se mantienen. Los separadores autom?ticos
son nodos temporales de TinyMCE y no se guardan ni se env?an al PDF.
La distribuci?n depende de las fuentes del navegador; no garantiza las mismas
p?ginas que Word. Las tablas y objetos indivisibles grandes pueden desbordar la
hoja; la vista previa PDF sigue siendo la referencia para imprimir.
