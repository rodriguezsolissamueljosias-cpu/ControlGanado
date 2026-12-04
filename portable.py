import ctypes
import os
import shutil
import sys
from pathlib import Path


def preparar_datos_portatiles():
    directorio_aplicacion = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent
    )
    ruta_datos = directorio_aplicacion / "database"
    base_datos = ruta_datos / "control_ganado.db"
    if not base_datos.exists():
        raiz_paquete = Path(
            getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
        )
        base_datos_inicial = raiz_paquete / "database" / "control_ganado.db"
        if base_datos_inicial.exists():
            ruta_datos.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_datos_inicial, base_datos)

    ruta_datos.mkdir(parents=True, exist_ok=True)
    os.environ["CONTROL_GANADO_DATABASE_PATH"] = str(base_datos)
    os.environ["CONTROL_GANADO_DESKTOP"] = "1"


def main():
    try:
        preparar_datos_portatiles()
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
