from pathlib import Path


ROOT = Path(__file__).resolve().parent
if not (ROOT / "frontend" / "index.html").is_file():
    raise FileNotFoundError("No se encontró frontend/index.html")
