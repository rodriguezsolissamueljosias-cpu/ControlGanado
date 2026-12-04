from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build" / "pyinstaller"
FROZEN_DIR = ROOT / "build" / "portable_dist"
APP_DIR = DIST_DIR / "ControlGanado"


def main():
    comando = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--name",
        "ControlGanado",
        "--distpath",
        str(FROZEN_DIR),
        "--workpath",
        str(BUILD_DIR),
        "--specpath",
        str(BUILD_DIR),
        "--collect-all",
        "webview",
        "--add-data",
        f"{ROOT / 'frontend'};frontend",
        "--add-data",
        f"{ROOT / 'database' / 'control_ganado.db'};database",
        str(ROOT / "portable.py"),
    ]
    subprocess.run(comando, cwd=ROOT, check=True)

    shutil.copytree(
        FROZEN_DIR / "ControlGanado",
        APP_DIR,
        dirs_exist_ok=True
    )

    directorio_datos = APP_DIR / "database"
    directorio_datos.mkdir(exist_ok=True)
    base_datos_portatil = directorio_datos / "control_ganado.db"
    base_datos_local = ROOT / "database" / "control_ganado.db"
    if not base_datos_portatil.exists() and base_datos_local.exists():
        shutil.copy2(base_datos_local, base_datos_portatil)

    shutil.copy2(
        ROOT / "INSTRUCCIONES_PORTATIL.txt",
        APP_DIR / "INSTRUCCIONES_PORTATIL.txt"
    )
    shutil.make_archive(
        str(DIST_DIR / "ControlGanado-Portatil"),
        "zip",
        root_dir=DIST_DIR,
        base_dir="ControlGanado"
    )
    print(f"Aplicación portátil preparada en: {APP_DIR}")


if __name__ == "__main__":
    main()
