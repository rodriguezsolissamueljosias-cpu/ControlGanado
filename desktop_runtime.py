import threading

import webview
from werkzeug.serving import make_server

from backend.app import app


def iniciar_ventana():
    servidor = make_server("127.0.0.1", 0, app, threaded=True)
    hilo_servidor = threading.Thread(
        target=servidor.serve_forever,
        daemon=True
    )
    hilo_servidor.start()

    webview.create_window(
        "Control Ganado",
        f"http://127.0.0.1:{servidor.server_port}",
        width=1280,
        height=820,
        min_size=(960, 640)
    )
    try:
        webview.start(gui="edgechromium")
    finally:
        servidor.shutdown()
        servidor.server_close()
