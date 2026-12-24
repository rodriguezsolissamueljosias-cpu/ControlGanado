## Iniciar la aplicación en Windows

Abre dos ventanas de PowerShell desde la carpeta del proyecto.

En la primera, inicia el backend:

```powershell
python backend\app.py
```

En la segunda, inicia la interfaz limitada a esta computadora:

```powershell
python -m http.server 8080 --bind 127.0.0.1 --directory frontend
```

Abre http://127.0.0.1:8080 en el navegador.

## Descargar e instalar la aplicación de escritorio

La aplicación de escritorio se abre en una ventana propia y usa la misma app
publicada y la misma base Neon que el teléfono. La primera vez pide la URL HTTPS
de la app y la guarda en `%LOCALAPPDATA%\ControlGanado\config.json`; luego se
conecta automáticamente al abrirla. Requiere internet; no pide iniciar sesión.
Para compilar el instalador en Windows, instala las dependencias de escritorio
y compilación, instala Inno Setup 6 y ejecuta:

```powershell
python -m pip install -e ".[build,desktop]"
python build_desktop.py
```

El instalador `dist\ControlGanado-Instalador.exe` crea accesos directos en el
escritorio y el menú Inicio. Requiere Windows de 64 bits y Microsoft Edge
WebView2 Runtime. La base local anterior se conserva como copia, pero el
instalador nuevo ya no la usa.

## Instalar en un teléfono

La interfaz es una PWA instalable que abre en modo independiente, sin controles
del navegador. En Android, abre la app publicada en Chrome y elige **Instalar
aplicación** o **Añadir a pantalla de inicio**. En iPhone, abre la app en Safari,
pulsa **Compartir** y luego **Añadir a pantalla de inicio**. Después, abre el
icono instalado para conectarse a la API y Neon. En computadora también se
puede instalar desde Microsoft Edge; el instalador `.exe` abre la misma app en
una ventana propia.

La interfaz de solo consulta también se puede instalar desde Chrome en Android
abriendo el dominio del proyecto de consulta. Si Chrome no muestra **Instalar
aplicación**, abre el menú ⋮ y elige **Instalar aplicación** o **Añadir a
pantalla de inicio**.

## Desplegar la aplicación completa en Vercel

Este repositorio incluye un entrypoint Flask (`pyproject.toml`) y prepara los
archivos de `frontend/` en `public/` durante el build. Al importar el repo en
Vercel, selecciona **Flask** y deja el directorio raíz del proyecto en la raíz
del repositorio; no lo cambies a `frontend/`. Vercel usará Python 3.12 y el
build definido en `pyproject.toml`.

La interfaz usa automáticamente el mismo dominio para llamar a la API en
Vercel, y conserva `http://127.0.0.1:5000` para desarrollo local.

Para conectar Neon, agrega como variable privada de Vercel `DATABASE_URL`
(conexión pooled de Neon). No incluyas la cadena de conexión en el código ni en
el frontend. La aplicación crea las tablas si no existen.

Los registros de la base instalada de esta computadora se copiaron a Neon; la
copia local se conserva como respaldo y no se modifica al instalar la versión
conectada. La aplicación no tiene inicio de sesión ni restricciones por IP:
cualquiera con el enlace puede consultar, agregar, modificar y borrar
registros. No guardes datos sensibles.

## Notificaciones push en el teléfono

Las alertas internas se conservan. Con **Notificación push**, Control Ganado
puede mostrar sus alertas reproductivas y de palpación en la barra del teléfono
aunque la aplicación esté cerrada. Se requiere HTTPS, permiso de notificaciones
y que el navegador/sistema permita notificaciones web. En iPhone, agrega la app
a la pantalla de inicio antes de activarlas. Las suscripciones de hasta 10
dispositivos quedan guardadas en la base de datos. El envío Web Push no cobra
por mensaje; Vercel puede aplicar sus límites de uso.

### Preparar las claves VAPID

Instala las dependencias del proyecto:

```powershell
python -m pip install -r requirements.txt
```

Luego ejecuta este comando en PowerShell para crear un par de claves. Guarda
el resultado en un lugar privado; **VAPID_PRIVATE_KEY es secreto** y no debe
enviarse por chat ni guardarse en el repositorio:

```powershell
@'
import base64
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid

vapid = Vapid()
vapid.generate_keys()
clave_publica = base64.urlsafe_b64encode(
    vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
).decode().rstrip("=")
clave_privada = base64.b64encode(
    vapid.private_key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
).decode()
print(f"VAPID_PUBLIC_KEY={clave_publica}")
print(f"VAPID_PRIVATE_KEY={clave_privada}")
'@ | python -
```

En **Vercel > Project > Settings > Environment Variables**, agrega en Production
las claves `VAPID_PUBLIC_KEY` y `VAPID_PRIVATE_KEY` que produjo el comando, y
`VAPID_SUBJECT` con un contacto, por ejemplo `mailto:tu-correo@example.com`.
Configura también `NOTIFICATIONS_ADMIN_TOKEN` (clave aleatoria privada ASCII
de 32 caracteres o más) y `CRON_SECRET` (secreto aleatorio ASCII de 16
caracteres o más). Nunca guardes estas claves en el código. Vuelve a desplegar
después de configurarlas.
Conserva las claves VAPID; si las cambias, los dispositivos deberán volver a
activar la suscripción push.

### Activar y probar desde el teléfono

1. Abre Control Ganado publicado por HTTPS y entra a **Configuración de
   notificaciones** con `NOTIFICATIONS_ADMIN_TOKEN`.
2. Selecciona **Notificación push (gratis)** y pulsa **Activar notificaciones
   en este teléfono**. Acepta el permiso que muestra el navegador.
3. Activa **Enviar alertas automáticamente**, guarda la configuración y pulsa
   **Enviar mensaje de prueba**. Debe aparecer un aviso titulado
   **Control Ganado** en el teléfono.
4. Para quitar este teléfono, pulsa **Desactivar en este teléfono**.

El botón de prueba usa el servicio Web Push real una vez configuradas las claves.
Un aviso aceptado por el servicio puede tardar en aparecer según la conexión y
el sistema operativo. Si el usuario bloquea los avisos o elimina la app, el
dispositivo se puede desactivar automáticamente al reportar una suscripción
expirada.

`vercel.json` revisa alertas una vez al día a las 14:00 UTC; el teléfono y la
computadora no necesitan estar encendidos. La frecuencia y el inicio exacto
dependen del plan de Vercel. Las alertas guardadas dentro de la aplicación
siguen disponibles incluso si falla el envío push.

## Manejo de fincas y ganado suelto

El inicio muestra los totales y alertas combinados de **Finca 1**, **Finca 2**
y **Ganado suelto**. Al elegir una ubicación, los animales y sus registros
reproductivos y sanitarios se muestran por separado. Desde la ficha de cada
animal se puede trasladar a cualquiera de las otras dos ubicaciones; sus
registros existentes se mantienen asociados. Las crías registradas desde un
parto heredan la ubicación de su madre. Los animales guardados antes de la
actualización de fincas permanecen en Finca 1.

Al crear una hembra, **Partos anteriores** es opcional y permite ingresar los
partos ocurridos antes de usar la aplicación. La ficha de **Mis Animales**
muestra ese total sumado a cada parto que se registre después.
Desde la ficha de un animal se puede editar su raza, sexo, fechas, filiación,
estado, observaciones y partos anteriores; el arete se conserva como
identificador y no se modifica. Todos los aretes se muestran de color amarillo.

## Interfaz de consulta en un proyecto Vercel separado

Para publicar la interfaz sin formularios de edición, importa este mismo
repositorio en un proyecto Vercel nuevo, con el directorio raíz del repositorio.
Configura las mismas variables privadas que el proyecto principal, en especial
`DATABASE_URL` apuntando a la misma base Neon, y agrega
`CONTROL_GANADO_SOLO_CONSULTA=1`. La página inicial de ese proyecto mostrará
la interfaz de consulta de alertas, fincas y ganado suelto.

Esta interfaz no muestra controles para agregar, editar o borrar. Con
`CONTROL_GANADO_SOLO_CONSULTA=1`, el backend también rechaza solicitudes que
modifiquen datos. La consulta de información sigue siendo pública y no requiere
autenticación; no compartas datos sensibles.

## Seguimiento de gestaciones

**Próximos Partos** muestra las gestaciones que no se han finalizado, incluso
si la fecha probable ya pasó; esas filas se marcan como atrasadas. El contador
de 30 días solo incluye partos entre hoy y los próximos 30 días, usando la
fecha local de Centroamérica. Una gestación deja de estar pendiente al
registrar su parto.

Las alertas de inicio indican cuándo una vaca llega a los siete meses de
gestación para iniciar el secado, calculado como dos meses antes de la fecha
probable de parto. El aviso permanece pendiente hasta la fecha estimada del
parto o hasta que se registre como finalizada. Si la vaca está en **Ganado
suelto**, la aplicación avisa 15 días antes de la fecha probable de parto que
se debe regresar a la lechería para el ordeño. Este aviso permanece activo
hasta que se traslade a otra ubicación o se finalice la gestación.

El aviso de celo postparto toma como fecha base **Última fecha de parto**. El
aviso comienza 22 días después y permanece activo, mostrando el total de días
transcurridos desde el parto (por ejemplo, 52 días al cumplirse 22 días más un
mes de 30 días). Se pausa si hay una gestación activa o un nacimiento pendiente
de confirmar. Registrar una fecha probable en **Próximos Partos** no cambia la
fecha del último parto real; esta se actualiza al confirmar el resultado del
nacimiento.
Las hembras registradas como crías generan un aviso al cumplir 18 meses desde
su fecha de nacimiento para revisar el inicio del celo.

Al registrar una palpación como **Preñada**, indica los meses estimados que
informó quien realizó el examen. La aplicación guarda la palpación y crea o
actualiza la gestación con una fecha de monta aproximada y la fecha probable
de parto. El tiempo de gestación se calcula a partir de esa fecha estimada.
La tabla muestra los meses completos y los días adicionales (por ejemplo,
“5 meses y 1 día”). En gestaciones finalizadas se detiene el cálculo en la fecha
del parto asociado; si no hay parto registrado, se usa la fecha probable.
Las alertas de seguimiento de palpación aparecen al cumplir tres meses desde
la palpación anterior. La tabla distingue **Fecha base (referencia)**, desde
donde inicia el cálculo, y **Fecha del aviso**, día calculado para actuar. El
estado muestra si el aviso es para hoy, cuándo está programado o cuántos días
lleva pendiente. Para secado, la fecha base es el parto probable y el aviso se
calcula dos meses antes.

En **Inicio** se pueden limpiar las notificaciones visibles sin borrar los
animales ni sus registros. Una alerta activa limpiada vuelve a aparecer después
de 15 días si todavía no se ha atendido; volver a limpiarla inicia otro periodo
de 15 días.

## Manejo de crías

El parto se registra en **Próximos Partos**. Después, en **Registro de
Nacimientos**, se elige ese parto y se confirma el sexo y la fecha real de
nacimiento. El sexo se registra únicamente al registrar el nacimiento y se
puede corregir antes de guardar el resultado. Si la
cría nació viva, se ingresa su arete y se crea automáticamente en
**Mis Animales > Terneros y crías**, con la información de sus padres y la raza
heredada de la madre cuando está registrada. Si no sobrevivió, se puede guardar
ese resultado sin crear un animal; el parto queda cerrado y conserva el
historial. Desde la ficha de una cría viva se puede incorporar a **Mis
Animales**, registrar como vendido o eliminar si fallece. Al eliminarla se
conservan los registros históricos del parto y de vacunas.
Solo los animales incorporados al ganado aparecen en gestaciones y partos; las
vacunas están disponibles para todos los animales no vendidos. La base de datos
clasifica como crías los animales existentes con arete de madre o padre al
ejecutar la migración inicial; los que ya tengan gestaciones o partos
registrados permanecen como ganado.