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

## Publicar la interfaz

Vercel puede publicar la interfaz estática, pero el backend Flask y la base de
datos también deben estar alojados en servicios accesibles por internet. Para
que todos los dispositivos compartan los mismos datos, usa una base de datos
persistente; el archivo SQLite local no es adecuado como almacenamiento de una
función serverless.

Antes de publicar, cambia `CONTROL_GANADO_API_URL` en `frontend\config.js` por
la URL HTTPS pública del backend. En el servicio del backend configura
`CONTROL_GANADO_ALLOWED_ORIGINS` con el origen exacto de Vercel, por ejemplo
`https://mi-aplicacion.vercel.app`. Separa con comas los orígenes permitidos.
Para un servicio Flask tradicional, configura `CONTROL_GANADO_BIND_HOST=0.0.0.0`;
el proveedor puede requerir que el puerto se lea de la variable `PORT`.

El backend mantiene desactivado el modo de depuración y limita las solicitudes
del navegador a los orígenes configurados. No uses `*` como origen permitido.

## Desplegar la aplicación completa en Vercel

Este repositorio incluye un entrypoint Flask (`pyproject.toml`) y prepara los
archivos de `frontend/` en `public/` durante el build. Al importar el repo en
Vercel, selecciona **Flask** y deja el directorio raíz del proyecto en la raíz
del repositorio; no lo cambies a `frontend/`. Vercel usará Python 3.12 y el
build definido en `pyproject.toml`.

La interfaz usa automáticamente el mismo dominio para llamar a la API en
Vercel, y conserva `http://127.0.0.1:5000` para desarrollo local.

**Importante:** en Vercel la app usa `/tmp/control_ganado.db` por defecto. Ese
almacenamiento es temporal y no se comparte de forma durable entre funciones;
esta configuración sirve para validar el despliegue, pero no para conservar
datos de producción. Para usarla con ganado real, hay que conectar una base de
datos persistente antes de cargar información. La base SQLite local no se
publica.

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