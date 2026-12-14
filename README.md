# SAG — Instalación y puesta en marcha

Aplicación Django con módulos de intranet, soporte, inventario TIC, bodega, formularios, convenios y gestión documental. Esta guía utiliza PowerShell desde la raíz del repositorio.

## 1. Requisitos

- Python compatible con Django 6 y las versiones de `requirements.txt` (Python 3.12 o superior).
- Git y acceso para instalar dependencias con pip.
- Para pruebas: SQLite, incluido en Python.
- Para MySQL: servidor accesible y una base de datos con usuario propio. El controlador `mysqlclient` está incluido en los requisitos.
- Para generar PDF: bibliotecas nativas requeridas por WeasyPrint, especialmente Pango. Instalar el paquete Python puede no ser suficiente; en Windows, las DLL deben estar disponibles para el proceso que ejecuta Django, incluido IIS.

## 2. Entorno virtual y dependencias

Una vez clonado el repositorio, abrir una terminal en su carpeta:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Si PowerShell bloquea la activación, se puede ejecutar directamente `.\.venv\Scripts\python.exe` en lugar de `python` en todos los comandos. En Linux/macOS: `python3 -m venv .venv` y `source .venv/bin/activate`.

Si `mysqlclient` necesita compilarse, instalar las herramientas de compilación y bibliotecas cliente de MySQL/MariaDB correspondientes al sistema operativo, y repetir la instalación. Esto puede ser necesario aunque se vaya a probar con SQLite, porque forma parte de `requirements.txt`.

## 3. Configurar `.env` para pruebas con SQLite

Crear el archivo solamente si todavía no existe, para conservar la configuración local:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env_example .env }
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Copiar la clave generada a `DJANGO_SECRET_KEY`. Editar las siguientes variables en `.env` (conservar las demás del ejemplo):

```dotenv
DJANGO_SECRET_KEY='REEMPLAZAR_POR_LA_CLAVE_GENERADA'
DJANGO_DEBUG=True
DB_TYPE=SQLITE
ALLOWED_HOSTS=localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000
PUBLIC_BASE_URL=http://localhost:8000
PASSWORD_RECOVERY_BASE_URL=http://localhost:8000
FORCE_SCRIPT_NAME=
STATIC_URL=/static/
MEDIA_URL=/media/
SESSION_COOKIE_SECURE=False
CSRF_COOKIE_SECURE=False
USE_X_FORWARDED_HOST=False
LANGUAGE_CODE=es-es
TIME_ZONE=America/Santiago
```

Los booleanos se comparan literalmente con `True`: respetar mayúsculas. `DB_TYPE` también distingue mayúsculas. Las variables ya definidas en el entorno del proceso tienen prioridad sobre `.env`; reiniciar el servidor después de modificarlo. Ejecutar los comandos desde la raíz del proyecto, ya que `config/db.py` también carga variables con `load_dotenv()`.

SQLite utiliza siempre `db.sqlite3` en la raíz; no requiere `DB_NAME`, usuario ni servidor. Si ya existe ese archivo, se utilizarán sus datos: para una prueba desde cero, trabajar en una copia limpia y conservar un respaldo antes de sustituirlo. No compartir `.env` ni credenciales.

## 4. Preparar y ejecutar el sistema

```powershell
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py runserver 127.0.0.1:8000
```

Abrir `http://127.0.0.1:8000/` y acceder al administrador en `http://127.0.0.1:8000/admin/` con el usuario creado. `createsuperuser` solicita los campos del usuario personalizado del proyecto.

`migrate` aplica las migraciones existentes y crea las tablas en la base seleccionada. No es necesario ejecutar `makemigrations` al instalar; ese comando corresponde a cambios de modelos durante el desarrollo. `collectstatic` (singular, sin «s» final) reúne CSS, JavaScript e imágenes en `staticfiles/`. Los archivos subidos por los usuarios se guardan en `media/` y no se recopilan con este comando.

Con `DEBUG=True`, `runserver` sirve los estáticos y las rutas del proyecto permiten servir `media/`. El servidor de desarrollo se utiliza para pruebas locales.

Para probar desde otro equipo de la red, agregar la IP o dominio del servidor a `ALLOWED_HOSTS`, su origen con esquema y puerto a `CSRF_TRUSTED_ORIGINS`, actualizar ambas URL públicas y ejecutar `python manage.py runserver 0.0.0.0:8000`. Habilitar el puerto en el firewall según la red de pruebas. Navegar usando la IP real del servidor.

## 5. Conexión opcional a MySQL

Crear la base y el usuario con una cuenta administradora de MySQL. Ejemplo para una instancia local (sustituir la contraseña antes de ejecutar):

```sql
CREATE DATABASE sag CHARACTER SET utf8mb4;
CREATE USER 'sag_app'@'localhost' IDENTIFIED BY 'REEMPLAZAR_POR_PASSWORD_SEGURA';
GRANT ALL PRIVILEGES ON sag.* TO 'sag_app'@'localhost';
```

Si Django se conecta desde otro servidor, ajustar el host permitido del usuario MySQL a ese equipo. El usuario necesita permisos para aplicar migraciones sobre esta base.

Modificar `.env`:

```dotenv
DB_TYPE=MYSQL
DB_NAME=sag
DB_USER=sag_app
DB_PASSWORD='REEMPLAZAR_POR_PASSWORD_SEGURA'
DB_HOST=127.0.0.1
DB_PORT=3306
```

Indicar siempre el puerto real: `config/db.py` usa **3307** si `DB_PORT` no existe, mientras que una variable vacía del archivo de ejemplo no activa ese valor predeterminado. No dejar los parámetros MySQL vacíos.

Con el servidor detenido, ejecutar:

```powershell
python manage.py check --database default
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py runserver 127.0.0.1:8000
```

Cambiar `DB_TYPE` no transfiere los datos de SQLite a MySQL. Estos pasos preparan una base nueva; cualquier traslado de información requiere exportación/importación planificada y respaldo previo. Para volver a SQLite, establecer `DB_TYPE=SQLITE` y reiniciar el proceso.

## 6. Configuración funcional e integraciones

Después de migrar, configurar en el administrador los establecimientos, unidades, funcionarios, usuarios y permisos que requiera cada módulo. Las migraciones no sustituyen la carga de los datos propios de la institución.

| Función | Configuración |
| --- | --- |
| Recuperación de contraseña | Configurar SMTP activo por establecimiento mediante `ConfiguracionCorreo`, asociar los usuarios a sus datos institucionales y definir `PASSWORD_RECOVERY_BASE_URL` con la URL accesible. Ver [documentación de recuperación](docs/recuperacion_password.md). |
| Enlaces públicos | `PUBLIC_BASE_URL` debe contener el esquema, dominio y, si corresponde, puerto o prefijo público. |
| ONLYOFFICE | Requiere Document Server separado. Definir `ONLYOFFICE_URL`, `ONLYOFFICE_SAG_URL`, `ONLYOFFICE_BROWSER_SECRET`, `ONLYOFFICE_OUTBOX_SECRET` y `ONLYOFFICE_OUTBOX_HEADER`. La URL de SAG debe ser accesible desde Document Server y la del editor desde el navegador. Ajustar el puerto del ejemplo, que utiliza 8001, si SAG escucha en 8000. |
| FirmaGob | Definir `FIRMAGOB_URL`, `FIRMAGOB_ENTITY`, `FIRMAGOB_TOKEN_KEY`, `FIRMAGOB_SECRET` y `FIRMAGOB_TIMEOUT` con los valores del ambiente autorizado. Los campos vacíos del ejemplo sobrescriben los valores predeterminados del código. |

ONLYOFFICE y FirmaGob requieren sus servicios y credenciales para utilizar esas funciones; no son necesarios para levantar la aplicación básica. Conservar la clave secreta entre reinicios y respaldos: también interviene en el cifrado de credenciales SMTP.

## 7. Despliegue en servidor

Existe un [manual de implementación en IIS](docs/Manual_Implementacion_SAG_IIS.md). Contrastar sus ejemplos con `requirements.txt`, `config/settings.py` y `config/db.py`, que contienen la configuración vigente del repositorio.

Para un despliegue persistente:

1. Instalar las dependencias y configurar `.env` en el servidor.
2. Definir `DJANGO_DEBUG=False`, `ALLOWED_HOSTS` con los dominios reales y `CSRF_TRUSTED_ORIGINS` con los orígenes HTTPS completos. Ajustar `PUBLIC_BASE_URL` y `PASSWORD_RECOVERY_BASE_URL`.
3. Bajo HTTPS, establecer `SESSION_COOKIE_SECURE=True` y `CSRF_COOKIE_SECURE=True`.
4. Ejecutar `migrate`, `collectstatic --noinput` y `check --deploy`; revisar los avisos antes de publicar.
5. Configurar un servidor WSGI/ASGI para `config.wsgi:application` o `config.asgi:application` y su inicio automático. Los requisitos no incluyen un servidor de despliegue: instalar y configurar el elegido según el entorno.
6. Configurar IIS o el servidor web para servir `/static/` desde `staticfiles/`. Con `DEBUG=False`, configurar también el acceso a archivos de `media/`, respetando los permisos y la privacidad de los documentos. Django no los sirve mediante las rutas de desarrollo en ese modo.
7. Dar a la identidad del servicio permisos de lectura del proyecto y escritura en `media/`, las carpetas operativas que utilice y, si se usa SQLite, en el archivo y su directorio. Restringir el acceso a `.env` y a los respaldos.

**Proxy HTTPS:** actualmente `SECURE_PROXY_SSL_HEADER` está fijado en `('HTTP_X_FORWARDED_PROTO', 'http')` dentro de `config/settings.py`. Antes de terminar HTTPS en un proxy, revisar esa configuración para que Django reconozca correctamente las peticiones seguras; no se cambia desde `.env`. El proxy debe controlar esa cabecera. Activar `USE_X_FORWARDED_HOST` solo si corresponde a la configuración del proxy.

Si se publica bajo un prefijo, por ejemplo `/sag`, coordinar `FORCE_SCRIPT_NAME=/sag`, `STATIC_URL=/sag/static/`, `MEDIA_URL=/sag/media/`, las URL públicas y las rutas de cookies con el servidor web. Si hay varias instalaciones en el mismo dominio, asignar nombres de cookies distintos.

## 8. Actualizaciones y diagnóstico

Antes de actualizar, respaldar la base de datos, `media/` y la configuración de forma segura. Para SQLite, realizar una copia consistente con la aplicación detenida; para MySQL, utilizar las herramientas de respaldo de la instancia.

Después de incorporar una nueva versión y con el entorno virtual activo:

```powershell
python -m pip install -r requirements.txt
python manage.py migrate --plan
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check
```

Reiniciar el servicio y comprobar acceso, inicio de sesión, estáticos y funciones utilizadas. No eliminar migraciones para solucionar diferencias entre ambientes.

| Problema | Revisar |
| --- | --- |
| Falta `SECRET_KEY` | Completar `DJANGO_SECRET_KEY` en `.env` y reiniciar. |
| `DisallowedHost` | Agregar el host real a `ALLOWED_HOSTS`, sin esquema ni puerto. |
| Error CSRF | Comprobar origen con esquema y puerto, cookies seguras y configuración del proxy. |
| `no such table` / tabla inexistente | Confirmar `DB_TYPE` y ejecutar `migrate` sobre la base correcta. |
| MySQL rechaza o no conecta | Verificar servicio, puerto, firewall, contraseña y host autorizado del usuario. |
| CSS o JavaScript no cargan | Ejecutar `collectstatic` y revisar el mapeo de `STATIC_URL` a `staticfiles/`. |
| Archivos subidos no cargan | Revisar `MEDIA_URL`, permisos y el servicio de archivos del servidor web. |
| Error al importar WeasyPrint o generar PDF | Revisar bibliotecas nativas, DLL y fuentes disponibles para la identidad del servicio. |
