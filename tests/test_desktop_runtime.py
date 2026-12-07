import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


with patch.dict(sys.modules, {"webview": Mock()}):
    import desktop_runtime


class DesktopRuntimeTests(unittest.TestCase):
    def test_acepta_url_https_y_normaliza_barra_final(self):
        self.assertEqual(
            desktop_runtime._validar_url_aplicacion(
                " https://control.example.com/ "
            ),
            "https://control.example.com",
        )

    def test_rechaza_http_remoto_y_rutas_de_pagina(self):
        for url in (
            "http://control.example.com",
            "https://control.example.com/login",
            "https://control.example.com?next=/",
            None,
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    desktop_runtime._validar_url_aplicacion(url)

    def test_reutiliza_la_url_guardada_al_abrir(self):
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "ControlGanado" / "config.json"
            ruta.parent.mkdir()
            ruta.write_text(
                json.dumps({"app_url": "https://control.example.com"}),
                encoding="utf-8",
            )
            with patch.dict(
                "os.environ",
                {"LOCALAPPDATA": directorio},
                clear=True,
            ):
                self.assertEqual(
                    desktop_runtime.obtener_url_aplicacion(),
                    "https://control.example.com",
                )

    def test_inicia_webview_persistente_para_recordar_la_sesion(self):
        with tempfile.TemporaryDirectory() as directorio:
            with patch.dict(
                "os.environ",
                {
                    "LOCALAPPDATA": directorio,
                    "CONTROL_GANADO_APP_URL": "https://control.example.com",
                },
                clear=True,
            ):
                with patch.object(desktop_runtime.webview, "create_window") as crear:
                    with patch.object(desktop_runtime.webview, "start") as iniciar:
                        desktop_runtime.iniciar_ventana()

            crear.assert_called_once()
            argumentos = iniciar.call_args.kwargs
            self.assertFalse(argumentos["private_mode"])
            self.assertEqual(
                Path(argumentos["storage_path"]),
                Path(directorio) / "ControlGanado" / "webview",
            )


if __name__ == "__main__":
    unittest.main()
