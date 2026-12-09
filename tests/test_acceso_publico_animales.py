import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import app as app_module
from backend import database


HEADERS_IP_PERMITIDA = {"X-Forwarded-For": "190.211.126.24"}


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
        }, headers=HEADERS_IP_PERMITIDA)

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.get_json()["ok"])

        animales = self.cliente.get(
            "/animales",
            headers=HEADERS_IP_PERMITIDA,
        )
        self.assertEqual(animales.status_code, 200)
        self.assertEqual(animales.get_json()[0]["arete"], "A-1")

    def test_rechaza_arete_vacio_y_json_invalido(self):
        sin_arete = self.cliente.post(
            "/animales",
            json={"arete": "  "},
            headers=HEADERS_IP_PERMITIDA,
        )
        json_invalido = self.cliente.post(
            "/animales",
            data="no es json",
            content_type="application/json",
            headers=HEADERS_IP_PERMITIDA,
        )

        self.assertEqual(sin_arete.status_code, 400)
        self.assertEqual(json_invalido.status_code, 400)

    def test_permite_las_direcciones_ipv6_configuradas(self):
        for ip in (
            "fe80::7c1b:caff:fe8e:203d",
            "2803:5840:81c0:7400:7c1b:caff:fe8e:203d",
            "2803:5840:81c0:7400:99ea:34f5:12be:cd0c",
            "fe80::14aa:40ff:fefc:274d",
            "2803:5840:81c0:7400:14aa:40ff:fefc:274d",
            "2803:5840:81c0:7400:55d0:618a:735d:ad05",
        ):
            with self.subTest(ip=ip):
                respuesta = self.cliente.get(
                    "/gestaciones",
                    headers={"X-Forwarded-For": ip},
                )
                self.assertEqual(respuesta.status_code, 200)

    def test_bloquea_solicitudes_sin_ip_autorizada(self):
        for headers in (
            {},
            {"X-Forwarded-For": "203.0.113.8"},
            {"X-Forwarded-For": "no-es-una-ip"},
        ):
            with self.subTest(headers=headers):
                respuesta = self.cliente.post(
                    "/animales",
                    json={"arete": "NO-AUTORIZADO"},
                    headers=headers,
                )
                self.assertEqual(respuesta.status_code, 403)

        portada_bloqueada = self.cliente.get("/")
        self.assertEqual(portada_bloqueada.status_code, 403)

        portada_permitida = self.cliente.get(
            "/",
            headers=HEADERS_IP_PERMITIDA,
        )
        self.assertEqual(portada_permitida.status_code, 200)
        portada_permitida.close()

        respuesta = self.cliente.get(
            "/animales",
            headers=HEADERS_IP_PERMITIDA,
        )
        self.assertEqual(respuesta.get_json(), [])

    def test_no_restringe_la_aplicacion_fuera_de_vercel(self):
        with patch.dict(os.environ, {"VERCEL": ""}):
            respuesta = self.cliente.get("/")

        self.assertEqual(respuesta.status_code, 200)


if __name__ == "__main__":
    unittest.main()
