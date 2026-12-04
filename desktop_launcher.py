import ctypes
import os
import shutil
import sys
from pathlib import Path


def preparar_datos_usuario():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("No se encontró la carpeta de datos de Windows.")

    ruta_datos = Path(local_app_data) / "ControlGanado" / "database"
    base_datos_usuario = ruta_datos / "control_ganado.db"
    if not base_datos_usuario.exists():
        raiz_paquete = Path(
            getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
        )
        base_datos_inicial = raiz_paquete / "database" / "control_ganado.db"
        if base_datos_inicial.exists():
            ruta_datos.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_datos_inicial, base_datos_usuario)

    ruta_datos.mkdir(parents=True, exist_ok=True)
    os.environ["CONTROL_GANADO_DATABASE_PATH"] = str(base_datos_usuario)
    os.environ["CONTROL_GANADO_DESKTOP"] = "1"


def main():
    try:
        preparar_datos_usuario()
        from desktop_runtime import iniciar_ventana

        iniciar_ventana()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(
            0,
            f"No se pudo iniciar Control Ganado.\n\n{error}",
            "Control Ganado",
            0x10
        )
        raise


if __name__ == "__main__":
    main()
