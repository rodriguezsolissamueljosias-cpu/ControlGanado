from pathlib import Path
import os
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build" / "desktop"
FROZEN_DIR = BUILD_DIR / "frozen"
APP_DIR = DIST_DIR / "ControlGanadoDesktop"


def encontrar_compilador_inno():
    candidatos = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    if os.environ.get("LOCALAPPDATA"):
        candidatos.insert(
            0,
            Path(os.environ["LOCALAPPDATA"])
            / "Programs"
            / "Inno Setup 6"
            / "ISCC.exe"
        )
    if os.environ.get("INNO_SETUP_COMPILER"):
        candidatos.insert(0, Path(os.environ["INNO_SETUP_COMPILER"]))
    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    raise FileNotFoundError(
        "No se encontró ISCC.exe. Instale Inno Setup 6 o configure "
        "INNO_SETUP_COMPILER con la ruta de ISCC.exe."
    )


def main():
    if not (ROOT / "database" / "control_ganado.db").is_file():
        raise FileNotFoundError("No se encontró la base de datos inicial.")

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
        str(BUILD_DIR / "pyinstaller"),
        "--specpath",
        str(BUILD_DIR / "pyinstaller"),
        "--collect-all",
        "webview",
        "--add-data",
        f"{ROOT / 'frontend'};frontend",
        "--add-data",
        f"{ROOT / 'database' / 'control_ganado.db'};database",
        str(ROOT / "desktop_launcher.py"),
    ]
    subprocess.run(comando, cwd=ROOT, check=True)
    shutil.copytree(
        FROZEN_DIR / "ControlGanado",
        APP_DIR,
        dirs_exist_ok=True
    )
    shutil.copy2(
        ROOT / "INSTRUCCIONES_ESCRITORIO.txt",
        APP_DIR / "INSTRUCCIONES_ESCRITORIO.txt"
    )

    compilador = encontrar_compilador_inno()
    subprocess.run(
        [str(compilador), str(ROOT / "ControlGanado.iss")],
        cwd=ROOT,
        check=True
    )
    print(f"Instalador creado en: {DIST_DIR / 'ControlGanado-Instalador.exe'}")


if __name__ == "__main__":
    main()
