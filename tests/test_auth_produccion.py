import os
import unittest
from unittest.mock import patch

from backend import app as app_module


class AutenticacionProduccionTests(unittest.TestCase):
    def setUp(self):
        self.cliente = app_module.app.test_client()
        self.entorno = patch.dict(os.environ, {
            "VERCEL": "1",
            "NEON_AUTH_BASE_URL": "https://auth.example.test/neondb/auth",
            "NEON_AUTH_JWKS_URL": (
                "https://auth.example.test/neondb/auth/.well-known/jwks.json"
            ),
            "CONTROL_GANADO_ALLOWED_EMAIL": "dueño@example.test",
        })
        self.entorno.start()

    def tearDown(self):
        self.entorno.stop()

    def test_api_rechaza_solicitudes_sin_token(self):
        respuesta = self.cliente.get("/api/session")

        self.assertEqual(respuesta.status_code, 401)
        self.assertFalse(respuesta.get_json()["ok"])

    def test_api_no_falla_abierta_si_falta_correo_autorizado(self):
        with patch.dict(os.environ, {"CONTROL_GANADO_ALLOWED_EMAIL": ""}):
            with patch.object(
                app_module,
                "_verificar_token_neon",
                return_value="configuracion_incompleta",
            ):
                respuesta = self.cliente.get(
                    "/api/session",
                    headers={"Authorization": "Bearer token"},
                )

        self.assertEqual(respuesta.status_code, 503)

    def test_api_rechaza_cuentas_que_no_estan_autorizadas(self):
        with patch.object(
            app_module,
            "_verificar_token_neon",
            return_value="correo_no_autorizado",
        ):
            respuesta = self.cliente.get(
                "/api/session",
                headers={"Authorization": "Bearer token"},
            )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(
            respuesta.get_json()["codigo"],
            "correo_no_autorizado",
        )

    def test_api_acepta_sesion_valida_del_correo_autorizado(self):
        with patch.object(
            app_module,
            "_verificar_token_neon",
            return_value="dueño@example.test",
        ):
            respuesta = self.cliente.get(
                "/api/session",
                headers={"Authorization": "Bearer token"},
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
