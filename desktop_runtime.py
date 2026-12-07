import json
import os
from pathlib import Path
from urllib.parse import urlparse

import webview


def _ruta_configuracion():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("No se encontró la carpeta de datos de Windows.")
    return Path(local_app_data) / "ControlGanado" / "config.json"


def _validar_url_aplicacion(url):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Escribe la dirección HTTPS de la aplicación.")
    url = url.strip()
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        and not (
            parsed.scheme == "http"
            and parsed.hostname in ("localhost", "127.0.0.1")
        )
    ):
        raise ValueError("La dirección debe usar HTTPS.")
    if (
        not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Escribe solo la dirección principal de la aplicación.")
    return url.rstrip("/")


def _guardar_url_aplicacion(url):
    ruta = _ruta_configuracion()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(
        json.dumps({"app_url": url}),
        encoding="utf-8"
    )
    temporal.replace(ruta)


def _solicitar_url_aplicacion():
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        while True:
            url = simpledialog.askstring(
                "Conectar Control Ganado",
                "Pega la dirección HTTPS publicada de Control Ganado:",
                parent=root,
            )
            if url is None:
                raise RuntimeError(
                    "Se necesita la dirección publicada para conectar "
                    "Control Ganado."
                )
            try:
                url = _validar_url_aplicacion(url)
            except ValueError as error:
                messagebox.showerror(
                    "Dirección no válida",
                    str(error),
                    parent=root,
                )
                continue
            _guardar_url_aplicacion(url)
            return url
    finally:
        root.destroy()


def obtener_url_aplicacion():
    url_entorno = os.environ.get("CONTROL_GANADO_APP_URL")
    if url_entorno:
        return _validar_url_aplicacion(url_entorno)

    ruta = _ruta_configuracion()
    if ruta.exists():
        try:
            configuracion = json.loads(ruta.read_text(encoding="utf-8"))
            url = configuracion["app_url"]
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise RuntimeError(
                f"No se pudo leer la configuración {ruta}. "
                "Corrige o elimina ese archivo para configurarla de nuevo."
            ) from error
        return _validar_url_aplicacion(url)

    return _solicitar_url_aplicacion()


def iniciar_ventana():
    ruta_datos = _ruta_configuracion().parent / "webview"
    ruta_datos.mkdir(parents=True, exist_ok=True)
    webview.create_window(
        "Control Ganado",
        obtener_url_aplicacion(),
        width=1280,
        height=820,
        min_size=(960, 640)
    )
    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=str(ruta_datos),
    )
