import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import app as app_module
from backend import database


class AccesoPublicoAnimalesTests(unittest.TestCase):
    def setUp(self):
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.ruta_db = str(Path(self.directorio_temporal.name) / "pruebas.db")
        self.parche_db = patch.object(database, "DB_PATH", self.ruta_db)
        self.parche_app = patch.object(app_module, "DB_PATH", self.ruta_db)
        self.parche_db.start()
        self.parche_app.start()
        database.crear_base_datos()
        self.entorno = patch.dict(os.environ, {"VERCEL": "1"})
        self.entorno.start()
        self.cliente = app_module.app.test_client()

    def tearDown(self):
        self.entorno.stop()
        self.parche_app.stop()
        self.parche_db.stop()
        self.directorio_temporal.cleanup()

    def test_crea_y_lista_animal_sin_sesion_en_produccion(self):
        respuesta = self.cliente.post("/animales", json={
            "arete": "A-1",
            "raza": "Criolla",
            "sexo": "Hembra",
            "fecha_nacimiento": "2024-01-15",
            "observaciones": "",
            "estado": "Activo",
            "color": "verde",
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.get_json()["ok"])

        animales = self.cliente.get("/animales")
        self.assertEqual(animales.status_code, 200)
        self.assertEqual(animales.get_json()[0]["arete"], "A-1")

    def test_rechaza_arete_vacio_y_json_invalido(self):
        sin_arete = self.cliente.post("/animales", json={"arete": "  "})
        json_invalido = self.cliente.post(
            "/animales",
            data="no es json",
            content_type="application/json",
        )

        self.assertEqual(sin_arete.status_code, 400)
        self.assertEqual(json_invalido.status_code, 400)

    def test_permite_acceso_sin_lista_de_ips(self):
        portada = self.cliente.get("/")
        animales = self.cliente.get(
            "/animales",
            headers={"X-Forwarded-For": "203.0.113.8"},
        )

        self.assertEqual(portada.status_code, 200)
        self.assertEqual(animales.status_code, 200)
        portada.close()

    def test_no_restringe_la_aplicacion_fuera_de_vercel(self):
        with patch.dict(os.environ, {"VERCEL": ""}):
            respuesta = self.cliente.get("/")

        self.assertEqual(respuesta.status_code, 200)
        respuesta.close()


if __name__ == "__main__":
    unittest.main()
