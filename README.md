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

## Desplegar la aplicación completa en Vercel

Este repositorio incluye un entrypoint Flask (`pyproject.toml`). El frontend se
sirve a través de Flask para que la restricción de IP también se aplique a la
interfaz y no haya archivos estáticos públicos que la evadan. Al importar el
repo en Vercel, selecciona **Flask** y deja el directorio raíz del proyecto en
la raíz del repositorio; no lo cambies a `frontend/`. Vercel usará Python 3.12
y el build definido en `pyproject.toml`.

La interfaz usa automáticamente el mismo dominio para llamar a la API en
Vercel, y conserva `http://127.0.0.1:5000` para desarrollo local.

Para conectar Neon, agrega como variable privada de Vercel `DATABASE_URL`
(conexión pooled de Neon). No incluyas la cadena de conexión en el código ni en
el frontend. La aplicación crea las tablas si no existen.

En Vercel, la aplicación solo acepta solicitudes desde las direcciones
configuradas en `CONTROL_GANADO_ALLOWED_IPS`, separadas por comas. Si no se
define esa variable, usa `190.211.126.24` y las IPv6 compartidas para ambos
dispositivos: `fe80::7c1b:caff:fe8e:203d`,
`2803:5840:81c0:7400:7c1b:caff:fe8e:203d`,
`2803:5840:81c0:7400:99ea:34f5:12be:cd0c`,
`fe80::14aa:40ff:fefc:274d`,
`2803:5840:81c0:7400:14aa:40ff:fefc:274d` y
`2803:5840:81c0:7400:55d0:618a:735d:ad05`. Las direcciones `fe80::` son
locales al enlace y Vercel no las puede recibir como IP pública; están incluidas
como pediste, pero no conceden acceso desde Internet. Al definir la variable,
incluye en ella todas las direcciones que quieras permitir; reemplaza la lista
predeterminada. Vercel proporciona la IP pública del visitante mediante
`X-Forwarded-For`; las solicitudes sin una IP válida y permitida se rechazan.
La restricción se aplica únicamente en Vercel, no al desarrollo local ni a la
aplicación de escritorio.

Los registros de la base instalada de esta computadora se copiaron a Neon; la
copia local se conserva como respaldo y no se modifica al instalar la versión
conectada. La app no tiene inicio de sesión; la lista de IP es la única
restricción de acceso. Si cambia la IP pública del teléfono o de la red, agrega
la nueva dirección a `CONTROL_GANADO_ALLOWED_IPS` en Vercel y vuelve a
desplegar. No guardes datos sensibles.

## Seguimiento de gestaciones

**Próximos Partos** muestra las gestaciones que no se han finalizado, incluso
si la fecha probable ya pasó; esas filas se marcan como atrasadas. El contador
de 30 días solo incluye partos entre hoy y los próximos 30 días, usando la
fecha local de la computadora. Una gestación deja de estar pendiente al
registrar su parto.

Las alertas de inicio indican cuándo una vaca llega a los siete meses de
gestación para iniciar el secado, calculado como dos meses antes de la fecha
probable de parto. El aviso permanece pendiente hasta la fecha estimada del
parto o hasta que se registre como finalizada.

Al registrar una palpación como **Preñada**, indica los meses estimados que
informó quien realizó el examen. La aplicación guarda la palpación y crea o
actualiza la gestación con una fecha de monta aproximada y la fecha probable
de parto. El tiempo de gestación se calcula a partir de esa fecha estimada.
Las alertas de seguimiento de palpación aparecen al cumplir tres meses desde
la palpación anterior.

## Manejo de crías

Las crías nuevas aparecen en **Terneros y crías**. Desde la ficha se pueden
incorporar a **Mis Animales**, registrar como vendidas o eliminar si fallecen.
Al eliminar una cría se conservan los registros históricos del parto y de
vacunas. Solo los animales incorporados al ganado aparecen en celos,
gestaciones y partos; las vacunas están disponibles para todos los animales
no vendidos. La base de datos
clasifica como crías los animales existentes con arete de madre o padre al
ejecutar la migración inicial; los que ya tengan gestaciones o partos
registrados permanecen como ganado.