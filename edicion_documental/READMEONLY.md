# ONLYOFFICE Docs en SAG

SAG autentica al usuario, autoriza la edición y almacena los archivos Word. ONLYOFFICE Docs abre el documento dentro de
la página y devuelve el archivo actualizado a Django. Los usuarios emplean su cuenta de SAG y ven el documento que la
app les autorizó a abrir.

La integración tiene dos puntos de entrada. **Gestión documental** es el piloto independiente en `/gestion-documental/`.
**Convenios APS** permite asociar un Word al convenio desde su propio formulario. Ambos comparten el modelo y las rutas
de comunicación con el servidor de documentos.

## Configuración

1. Instala las dependencias de [requirements.txt](../requirements.txt), incluida PyJWT. SAG ya registra
   `edicion_documental` en `INSTALLED_APPS` y monta [urls_word.py](urls_word.py) en `/gestion-documental/`.
2. Ejecuta `python manage.py migrate` en la base de datos que utilizará SAG. Las migraciones de `edicion_documental`
   crean el modelo, el grupo **Editores documentales** y el indicador de uso en Convenios APS. La migración
   `convenios_aps.0006` agrega la relación al convenio y a su modelo histórico.
3. Configura las variables en el `.env` de SAG. Reinicia Django después de cambiarlas. Mantén los secretos fuera del
   repositorio.
4. Agrega las cuentas autorizadas al grupo **Editores documentales** desde la administración de SAG. El permiso de
   edición comprueba la pertenencia explícita al grupo, incluso para superusuarios.

| Variable                    | Uso                                                                                                                                                                                                                                                             |
|-----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `ONLYOFFICE_URL`            | Base desde la que el navegador carga el editor y Django recupera la copia editada. En la instalación local de Windows es `http://localhost`.                                                                                                                    |
| `ONLYOFFICE_SAG_URL`        | Dirección base de SAG accesible desde ONLYOFFICE para obtener el Word y avisar del guardado. Si PyCharm ejecuta SAG en el puerto 8010 de la misma máquina, usa `http://127.0.0.1:8010`. Si está en otro equipo, usa un nombre o IP alcanzable desde ONLYOFFICE. |
| `ONLYOFFICE_BROWSER_SECRET` | Clave de ONLYOFFICE para firmar la configuración del editor que se entrega al navegador.                                                                                                                                                                        |
| `ONLYOFFICE_OUTBOX_SECRET`  | Clave que utiliza ONLYOFFICE para firmar las peticiones que envía a Django.                                                                                                                                                                                     |
| `ONLYOFFICE_OUTBOX_HEADER`  | Cabecera de autenticación saliente de ONLYOFFICE. El valor predeterminado es `Authorization`.                                                                                                                                                                   |

La integración está configurada para ONLYOFFICE Docs 10 y verifica el campo `operation` de sus JWT salientes. En
producción usa direcciones HTTPS alcanzables desde cada componente. La ruta `/example/` de ONLYOFFICE se usa para
pruebas independientes del
editor. [Firmas de peticiones de ONLYOFFICE](https://api.onlyoffice.com/docs/docs-api/additional-api/signature/request/token-in-header)

## Cómo se guarda

1. La vista de subida valida el `.docx` y crea un `WordPiloto` con los bytes en `original`.
2. La app comprueba el grupo y el acceso al registro. Después usa `configurar_editor(usuario, word)` para generar la
   configuración firmada en español con el identificador y nombre de la cuenta de SAG.
3. La página carga `/web-apps/apps/api/documents/api.js` desde ONLYOFFICE y ejecuta
   `new DocsAPI.DocEditor(idDelContenedor, config)`. ONLYOFFICE obtiene el archivo de la vista `fuente` con un JWT
   saliente de tipo `download`.
4. Al pulsar **Guardar**, la configuración `forcesave` permite enviar una copia mientras el editor sigue abierto.
   ONLYOFFICE llama a `callback` con un JWT de tipo `callback`. Django recupera y valida el `.docx` actualizado, escribe
   sus bytes en `editado` y registra la fecha en `guardado`.
5. El estado `6` guarda la copia durante la edición. El estado `2` guarda al cerrar la sesión con cambios y renueva
   `clave_editor` para que la próxima apertura use la versión nueva. Los callbacks dirigidos a una clave anterior se
   descartan. La descarga entrega `editado` si existe y usa `original` antes del primer guardado.

SAG conserva el original y la última copia editada en su base de datos. El modelo actual no ofrece un historial de cada
versión del Word. ONLYOFFICE puede mantener archivos de trabajo en su
servidor. [Estados del callback de ONLYOFFICE](https://api.onlyoffice.com/docs/docs-api/usage-api/callback-handler)

## Archivos, clases y funciones

| Archivo                                                     | Clases, funciones y responsabilidad                                                                                                                                                                                                                                                                                                                                |
|-------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [models.py](models.py)                                      | `WordPiloto` almacena nombre, autor, fecha de creación, original, última copia editada, fecha de guardado y clave de sesión. `es_convenio_aps` separa los documentos de APS del piloto.                                                                                                                                                                            |
| [formulario_word.py](formulario_word.py)                    | `SubirWordForm.clean_archivo()` exige la extensión `.docx` y deja el archivo listo para leer. `validar_word(datos)` valida la estructura ZIP de Word, el límite de 10 MB por archivo, el máximo de 40 MB descomprimidos y 2.000 entradas, y rechaza entradas cifradas. También se aplica a las copias devueltas por ONLYOFFICE.                                    |
| [vistas_word.py](vistas_word.py)                            | `puede_editar(usuario)` verifica usuario autenticado, activo y miembro del grupo. `requiere_editor(vista)` aplica esa política a una vista. `configurar_editor(usuario, word)` crea la configuración firmada y devuelve `None` cuando falta una de las claves. La vista que lo llama debe autorizar previamente el acceso al documento.                            |
| [vistas_word.py](vistas_word.py)                            | `url_sag()` construye las URLs de intercambio. `datos_firmados()` valida el JWT saliente y su operación. `fuente()` comprueba la URL firmada y la clave vigente. `callback()` aplica la copia editada. `recuperar_word()` descarga únicamente desde el origen configurado y la ruta de caché de ONLYOFFICE, sin seguir redirecciones gracias a `SinRedirecciones`. |
| [vistas_word.py](vistas_word.py)                            | `lista()`, `editor()` y `descargar()` son las vistas del piloto. El listado está compartido entre sus editores y excluye los Word de APS. `entregar_word(word)` genera la respuesta de descarga y puede reutilizarse después de autorizar el acceso.                                                                                                               |
| [urls_word.py](urls_word.py)                                | Declara el espacio de nombres `word_piloto`, las rutas de usuario y las rutas servidor a servidor `fuente` (GET) y `callback` (POST). El callback está exento de CSRF porque se valida mediante JWT.                                                                                                                                                               |
| [Plantillas del piloto](templates/edicion_documental/word/) | `lista.html` muestra subida, listado y descargas. `editor.html` monta el editor y presenta avisos de conexión.                                                                                                                                                                                                                                                     |
| [test_word_piloto.py](tests/test_word_piloto.py)            | Prueba permisos, subida, configuración en español, fuente firmada, callback y descarga de la copia.                                                                                                                                                                                                                                                                |

## Cómo se integra en Convenios APS

1. En **Crear convenio APS**, un usuario del grupo selecciona un Word y pulsa **Abrir Word**. El
   script [convenio_word.js](../convenios_aps/static/convenios_aps/js/convenio_word.js) lo envía por POST con CSRF a
   `word.subir()`. Recibe el ID del borrador, la configuración y la URL para consultar el guardado.
2. El editor se monta dentro de [convenio_form.html](../convenios_aps/templates/convenios_aps/convenio_form.html). El
   campo oculto `word` lleva el ID del borrador. Al detectar cambios, el script consulta `word.estado()` y muestra
   **Word guardado en SAG** cuando cambia la fecha de guardado registrada por Django.
3. **Guardar convenio** envía los datos del formulario y el ID del Word. `AnexosConvenioMixin.form_valid()` comprueba el
   permiso, bloquea y valida el borrador del usuario y lo vincula mediante `CrearConvenioAPS.word`. Si el formulario
   tiene errores, la vista vuelve a abrir el borrador disponible. Los anexos se guardan por el flujo habitual del
   convenio.
4. Al editar un convenio vinculado, la vista prepara una configuración para su Word actual.
   `words_del_convenio(usuario)` permite consultar borradores propios o documentos vinculados a convenios activos dentro
   del ámbito del usuario. `word.descargar()` usa ese mismo filtro y exige el grupo de edición.

El guardado del editor actualiza el Word. El guardado del formulario crea o actualiza el convenio. El formulario nuevo y
los convenios vinculados a un Word utilizan ONLYOFFICE. Los convenios existentes sin Word vinculado conservan el flujo
HTML con TinyMCE, Mammoth, PDF.js e
historial. [Vistas del formulario](../convenios_aps/views/convenios.py) · [Vistas Word de APS](../convenios_aps/views/word.py)

## Reutilización en otra app de SAG

1. **Define la relación y el ámbito.** Añade una relación desde tu registro al Word, como el `OneToOneField` de APS si
   cada registro tiene un documento principal. Define cómo distinguir los documentos de tu app de los de APS y del
   listado compartido del piloto. Con el modelo actual, un `WordPiloto` creado con los valores predeterminados entra al
   listado del piloto. Para documentos privados de otra app, adapta primero el modelo y los filtros del piloto con un
   ámbito explícito para esa app.
2. **Crea la vista de subida.** Aplica `@requiere_editor` y las reglas de negocio de tu app. Valida el archivo con
   `SubirWordForm`, guarda un borrador con su propietario y ámbito, y devuelve su ID y el resultado de
   `configurar_editor()`. Como referencia, consulta `subir()` en APS.
3. **Monta el editor.** Carga el script de ONLYOFFICE en tu plantilla, asigna un contenedor con altura y usa la
   configuración generada en el servidor. Para configuración incluida al renderizar una plantilla Django, serialízala
   con `json_script`. Si llega por AJAX, protege la subida con CSRF.
4. **Reutiliza los endpoints compartidos.** `configurar_editor()` ya genera las URLs de fuente y callback. Tu app puede
   exponer una vista propia de estado que consulte `guardado`, y otra de descarga que use `entregar_word()`. Aplica el
   permiso de grupo y las reglas de acceso al registro en ambas, además de la vista que emite el JWT del editor.
5. **Vincula el borrador al guardar el formulario.** Valida en Django que el ID pertenece al usuario y al ámbito
   previsto, y que aún puede asociarse al registro. Efectúa el vínculo dentro de una transacción. Prueba la reapertura
   del Word y el acceso denegado desde otra cuenta o establecimiento.

## Verificación y diagnóstico

Ejecuta `python manage.py test edicion_documental convenios_aps`. Para una prueba con ONLYOFFICE, sube un Word de
prueba, cambia una frase, pulsa **Guardar**, espera la confirmación en SAG y reabre el convenio para revisar el cambio.

| Síntoma                                          | Qué revisar                                                                                                                                                                           |
|--------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| El editor carga, pero falla al abrir o guardar   | Verifica en los registros de ONLYOFFICE que el puerto de `ONLYOFFICE_SAG_URL` coincide con el de Django. Un `ECONNREFUSED` indica que el servicio no pudo conectar con esa dirección. |
| La fuente o el callback devuelve 403             | Revisa la clave saliente, la cabecera configurada y la coincidencia de la URL firmada que recibe Django.                                                                              |
| No aparece **Abrir Word**                        | Comprueba que la cuenta pertenece a **Editores documentales** y que estás creando un convenio. Los convenios HTML existentes muestran su flujo original.                              |
| El archivo abre pero SAG no confirma el guardado | Comprueba que llega el callback y que la URL de la copia usa el origen de `ONLYOFFICE_URL` y su ruta `/cache/files/`.                                                                 |

## Ocultar la bienvenida y deshabilitar los ejemplos

`/welcome/` es una página estática de bienvenida; `/example/` corresponde a la
aplicación de demostración. Detener el servicio de ejemplos no oculta la bienvenida.
Los siguientes pasos bloquean ambas y la raíz `/` con HTTP 404, conservando las rutas
del editor integrado en SAG. No sustituyen la autenticación JWT.

### Windows: instalación nativa

Ejecutar PowerShell **como administrador**. Estas rutas corresponden a la instalación
local en `C:\Program Files\ONLYOFFICE\DocumentServer`.

1. Detener los ejemplos y deshabilitar su inicio:

```powershell
Stop-Service -Name DsExampleSvc
Set-Service -Name DsExampleSvc -StartupType Disabled
Get-Service -Name DsExampleSvc | Select-Object Name, Status, StartType
```

El resultado esperado es `Stopped` y `Disabled`. Mantener en ejecuci?n
`DsDocServiceSvc`, `DsConverterSvc` y `DsProxySvc`.

2. Respaldar los archivos que se modificarán:

```powershell
$confOnly = 'C:\Program Files\ONLYOFFICE\DocumentServer\nginx\conf'
$respaldoOnly = Join-Path $confOnly ('respaldo-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $respaldoOnly
Copy-Item -LiteralPath "$confOnly\includes\ds-example.conf" -Destination $respaldoOnly
Copy-Item -LiteralPath "$confOnly\includes\ds-docservice.conf" -Destination $respaldoOnly
```

3. Abrir `notepad "$confOnly\includes\ds-example.conf"` y reemplazar todo su
contenido por el bloque Nginx compartido que aparece más abajo.
4. Abrir `notepad "$confOnly\includes\ds-docservice.conf"` y reemplazar
**solo** el bloque existente `location = / { ... }` por:

```nginx
location = / {
    return 404;
}
```

Conservar el resto del archivo: contiene rutas necesarias para SAG.

5. Validar la configuración antes de aplicarla:

```powershell
Push-Location 'C:\Program Files\ONLYOFFICE\DocumentServer\nginx'
.\nginx.exe -t
Pop-Location
```

Solo si aparecen `syntax is ok` y `test is successful`, reiniciar el proxy:

```powershell
Restart-Service -Name DsProxySvc
```

Si la validación falla, corregir el error antes de reiniciar. Para revertir, copiar
los dos archivos del respaldo a `includes`, volver a validar y reiniciar el proxy.

### Linux: instalación nativa con systemd y Nginx

No corresponde a Docker. Los nombres y rutas pueden variar por versión o distribución;
verificarlos antes de editar. Ejecutar desde una consola con acceso a `sudo`.

1. Identificar el servicio de ejemplos y los archivos activos:

```bash
systemctl list-unit-files 'ds-*'
sudo nginx -T 2>&1 | less
```

Buscar en la salida de Nginx los archivos `ds-example.conf` y `ds-docservice.conf`,
además del bloque `location = /`. Habitualmente se encuentran en
`/etc/onlyoffice/documentserver/nginx/includes/`. Usar las rutas efectivamente
incluidas por Nginx; no editar plantillas `.m4` ni crear bloques duplicados.

2. Si existe la unidad `ds-example.service`, detenerla y deshabilitar su inicio:

```bash
sudo systemctl disable --now ds-example.service
systemctl is-active ds-example.service
systemctl is-enabled ds-example.service
```

Se espera `inactive` y `disabled` (estos comandos pueden devolver un código distinto
de cero para esos estados). Si la unidad no existe, omitir este paso. Mantener
funcionando `ds-docservice`, `ds-converter` y Nginx.

3. Respaldar los archivos. Ajustar `conf_only` si la inspección mostr? otra ruta:

```bash
conf_only=/etc/onlyoffice/documentserver/nginx/includes
backup_only="/var/backups/onlyoffice-nginx-$(date +%Y%m%d-%H%M%S)"
sudo mkdir -p "$backup_only"
sudo cp -a "$conf_only/ds-example.conf" "$backup_only/"
sudo cp -a "$conf_only/ds-docservice.conf" "$backup_only/"
printf 'Respaldo: %s\n' "$backup_only"
```

4. Editar los archivos:

```bash
sudo nano "$conf_only/ds-example.conf"
```

Reemplazar su contenido por el bloque Nginx compartido de abajo. Despu?s:

```bash
sudo nano "$conf_only/ds-docservice.conf"
```

Reemplazar **solo** el bloque existente `location = / { ... }` por:

```nginx
location = / {
    return 404;
}
```

Conservar todas las demás rutas del editor. Si la distribución organiza estos bloques
en otros archivos, aplicar las mismas modificaciones en sus archivos activos.

5. Validar y recargar únicamente si la validación pasa:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Para revertir, usando la misma consola y las variables del respaldo:

```bash
sudo cp -a "$backup_only/ds-example.conf" "$conf_only/"
sudo cp -a "$backup_only/ds-docservice.conf" "$conf_only/"
sudo nginx -t && sudo systemctl reload nginx
```

### Bloque Nginx compartido: contenido de ds-example.conf

Aplicar tanto en Windows como en Linux, siguiendo los pasos anteriores:

```nginx
location = /welcome {
    return 404;
}

location ^~ /welcome/ {
    return 404;
}

location = /example {
    return 404;
}

location ^~ /example/ {
    return 404;
}

# Direcciones antiguas de bienvenida con versión.
location ~ ^/[\d]+\.[\d]+\.[\d]+[.|-][\w]+/welcome(?:/.*)?$ {
    return 404;
}
```

### Verificación en ambas plataformas

Usar `curl.exe` en Windows y `curl` en Linux. Ajustar el puerto si no es 80:

```bash
curl -I http://localhost/
curl -I http://localhost/welcome
curl -I http://localhost/welcome/
curl -I http://localhost/welcome/index.html
curl -I http://localhost/example
curl -I http://localhost/example/
curl -I http://localhost/example/prueba
curl -I http://localhost/web-apps/apps/api/documents/api.js
```

Las primeras siete peticiones deben responder **404**; `api.js` debe responder **200**.
Despu?s abrir un Word desde SAG, modificarlo, guardar y volver a abrirlo para comprobar
la integración completa. No bloquear `/web-apps/`, `/sdkjs/`, `/cache/` ni las rutas de
intercambio usadas por el editor.

Estas modificaciones no requieren cambiar el `.env` de SAG porque no cambian el
puerto ni la dirección del servidor. Una actualización o reconfiguración de ONLYOFFICE
puede regenerar los archivos: conservar el respaldo y repetir la verificaci?n después
de actualizar. Los pasos de Linux est?n documentados como gu?a y no fueron ejecutados
en este equipo Windows.
