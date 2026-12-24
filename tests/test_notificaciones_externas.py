import json
import sqlite3
import tempfile
import unittest
import urllib.parse
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend import app as app_module
from backend import database


class NotificacionesExternasTests(unittest.TestCase):
    def setUp(self):
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.ruta_db = str(Path(self.directorio_temporal.name) / "pruebas.db")
        self.parche_db = patch.object(database, "DB_PATH", self.ruta_db)
        self.parche_app = patch.object(app_module, "DB_PATH", self.ruta_db)
        self.parche_entorno = patch.dict(
            app_module.os.environ,
            {
                "NOTIFICATIONS_ADMIN_TOKEN": "A" * 32,
                "CRON_SECRET": "B" * 32,
            },
        )
        self.parche_db.start()
        self.parche_app.start()
        self.parche_entorno.start()
        database.crear_base_datos()
        self.cliente = app_module.app.test_client()
        self.headers_admin = {
            "Authorization": f"Bearer {'A' * 32}"
        }

    def tearDown(self):
        self.parche_entorno.stop()
        self.parche_app.stop()
        self.parche_db.stop()
        self.directorio_temporal.cleanup()

    def guardar_configuracion(
        self,
        canal="sms",
        habilitadas=False,
        numeros_telefono=None,
    ):
        if numeros_telefono is None:
            numeros_telefono = ["+50680000001"]
        return self.cliente.put(
            "/notificaciones/configuracion",
            headers=self.headers_admin,
            json={
                "numeros_telefono": numeros_telefono,
                "canal": canal,
                "habilitadas": habilitadas,
            },
        )

    def suscripcion_push(self, identificador="telefono"):
        return {
            "endpoint": (
                "https://fcm.googleapis.com/fcm/send/"
                f"{identificador}"
            ),
            "keys": {
                "p256dh": "A" * 87,
                "auth": "B" * 22,
            },
        }

    def guardar_suscripcion_push(self, suscripcion=None, clave=True):
        if suscripcion is None:
            suscripcion = self.suscripcion_push()
        headers = self.headers_admin if clave else {}
        return self.cliente.post(
            "/notificaciones/push/suscripcion",
            headers=headers,
            json={"suscripcion": suscripcion},
        )

    def test_configuracion_requiere_clave_y_persiste_numero_y_canal(self):
        sin_clave = self.cliente.get("/notificaciones/configuracion")
        self.assertEqual(sin_clave.status_code, 401)

        guardada = self.guardar_configuracion(
            canal="ambos",
            habilitadas=True,
            numeros_telefono=["+50680000001", "+50680000002"],
        )
        self.assertEqual(guardada.status_code, 200)

        respuesta = self.cliente.get(
            "/notificaciones/configuracion",
            headers=self.headers_admin,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.get_json(),
            {
                "numeros_telefono": [
                    "+50680000001",
                    "+50680000002",
                ],
                "suscripciones_push": 0,
                "push_configurado": False,
                "canal": "ambos",
                "habilitadas": True,
            },
        )

    def test_migracion_crea_tabla_push_sin_perder_configuracion_twilio(self):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute("DROP TABLE configuracion_notificaciones")
            conexion.execute("""
                CREATE TABLE configuracion_notificaciones (
                    id INTEGER PRIMARY KEY,
                    numero_telefono TEXT NOT NULL,
                    canal TEXT NOT NULL,
                    habilitadas INTEGER NOT NULL,
                    fecha_actualizada TEXT NOT NULL
                )
            """)
            conexion.execute("""
                INSERT INTO configuracion_notificaciones (
                    id,
                    numero_telefono,
                    canal,
                    habilitadas,
                    fecha_actualizada
                )
                VALUES (1, '+50680000001', 'sms', 1, '2026-01-01')
            """)
            conexion.commit()
        finally:
            conexion.close()

        database._crear_base_sqlite()

        configuracion = app_module._configuracion_notificaciones()
        self.assertEqual(configuracion["numeros_telefono"], ["+50680000001"])
        self.assertEqual(configuracion["suscripciones_push"], 0)
        self.assertEqual(configuracion["canal"], "sms")
        self.assertTrue(configuracion["habilitadas"])

    def test_migracion_desactiva_configuracion_telegram_legacy(self):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute("""
                INSERT INTO configuracion_notificaciones (
                    id,
                    numero_telefono,
                    telegram_chat_ids,
                    canal,
                    habilitadas,
                    fecha_actualizada
                )
                VALUES (1, '', '12345', 'telegram', 1, '2026-01-01')
            """)
            conexion.commit()
        finally:
            conexion.close()

        database._crear_base_sqlite()

        configuracion = app_module._configuracion_notificaciones()
        self.assertEqual(configuracion["canal"], "push")
        self.assertFalse(configuracion["habilitadas"])
        self.assertEqual(configuracion["suscripciones_push"], 0)

    def test_configuracion_rechaza_numero_y_canal_invalidos(self):
        numero_invalido = self.guardar_configuracion(
            numeros_telefono=["88887777"]
        )
        canal_invalido = self.guardar_configuracion(canal="signal")
        duplicados = self.guardar_configuracion(
            numeros_telefono=["+50680000001", "+50680000001"]
        )
        demasiados = self.guardar_configuracion(
            numeros_telefono=[
                f"+506800000{i:02d}" for i in range(1, 12)
            ]
        )

        self.assertEqual(numero_invalido.status_code, 400)
        self.assertEqual(canal_invalido.status_code, 400)
        self.assertEqual(duplicados.status_code, 400)
        self.assertEqual(demasiados.status_code, 400)

    def test_clave_publica_push_is_available_without_admin_token(self):
        clave = "A" * 87
        with patch.dict(app_module.os.environ, {"VAPID_PUBLIC_KEY": clave}):
            respuesta = self.cliente.get(
                "/notificaciones/push/clave-publica"
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json(), {"clave_publica": clave})
        self.assertEqual(respuesta.headers["Cache-Control"], "no-store")

    def test_clave_publica_push_reports_missing_vapid_configuration(self):
        with patch.dict(app_module.os.environ, {"VAPID_PUBLIC_KEY": ""}):
            respuesta = self.cliente.get(
                "/notificaciones/push/clave-publica"
            )

        self.assertEqual(respuesta.status_code, 503)
        self.assertIn("VAPID_PUBLIC_KEY", respuesta.get_json()["mensaje"])

    def test_push_subscription_requires_admin_and_valid_https_endpoint(self):
        sin_clave = self.guardar_suscripcion_push(clave=False)

        self.assertEqual(sin_clave.status_code, 401)

    def test_push_subscription_rejects_bad_endpoint(self):
        suscripcion = self.suscripcion_push()
        suscripcion["endpoint"] = "http://localhost/private"
        with patch.dict(
            app_module.os.environ,
            {"VAPID_PUBLIC_KEY": "A" * 87},
        ):
            respuesta = self.guardar_suscripcion_push(suscripcion)

        self.assertEqual(respuesta.status_code, 400)

    def test_push_subscription_is_saved_and_removed_for_device(self):
        suscripcion = self.suscripcion_push()
        with patch.dict(
            app_module.os.environ,
            {"VAPID_PUBLIC_KEY": "A" * 87},
        ):
            guardada = self.guardar_suscripcion_push(suscripcion)
            self.guardar_configuracion(
                canal="push",
                habilitadas=True,
                numeros_telefono=[],
            )
            configuracion = self.cliente.get(
                "/notificaciones/configuracion",
                headers=self.headers_admin,
            )
            eliminada = self.cliente.delete(
                "/notificaciones/push/suscripcion",
                headers=self.headers_admin,
                json={"endpoint": suscripcion["endpoint"]},
            )
            vacia = self.cliente.get(
                "/notificaciones/configuracion",
                headers=self.headers_admin,
            )

        self.assertEqual(guardada.status_code, 200)
        self.assertEqual(
            configuracion.get_json()["suscripciones_push"],
            1,
        )
        self.assertEqual(eliminada.status_code, 200)
        self.assertEqual(vacia.get_json()["suscripciones_push"], 0)
        self.assertFalse(vacia.get_json()["habilitadas"])

    def test_push_subscription_limit_is_ten_devices(self):
        with patch.dict(
            app_module.os.environ,
            {"VAPID_PUBLIC_KEY": "A" * 87},
        ):
            for indice in range(10):
                respuesta = self.guardar_suscripcion_push(
                    self.suscripcion_push(f"telefono-{indice}")
                )
                self.assertEqual(respuesta.status_code, 200)
            respuesta_limite = self.guardar_suscripcion_push(
                self.suscripcion_push("telefono-extra")
            )

        self.assertEqual(respuesta_limite.status_code, 409)

    def test_configuracion_no_activa_push_sin_suscripcion(self):
        respuesta = self.guardar_configuracion(
            canal="push",
            habilitadas=True,
            numeros_telefono=[],
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_push_test_message_sends_to_each_subscribed_device(self):
        with patch.dict(
            app_module.os.environ,
            {"VAPID_PUBLIC_KEY": "A" * 87},
        ):
            for identificador in ("telefono-1", "telefono-2"):
                guardada = self.guardar_suscripcion_push(
                    self.suscripcion_push(identificador)
                )
                self.assertEqual(guardada.status_code, 200)
            self.guardar_configuracion(
                canal="push",
                numeros_telefono=[],
            )
            with patch.object(
                app_module,
                "_enviar_mensaje_push",
                side_effect=[
                    {"sid": "push-1", "estado": "201"},
                    {"sid": "push-2", "estado": "201"},
                ],
            ) as enviar:
                respuesta = self.cliente.post(
                    "/notificaciones/prueba",
                    headers=self.headers_admin,
                )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.get_json()["canales_enviados"],
            ["push"],
        )
        self.assertEqual(respuesta.get_json()["mensajes_enviados"], 2)
        self.assertEqual(respuesta.get_json()["destinatarios_enviados"], 2)
        self.assertIn("servicio push aceptó", respuesta.get_json()["mensaje"])
        self.assertEqual(
            {
                llamada.args[0]["endpoint"]
                for llamada in enviar.call_args_list
            },
            {
                "https://fcm.googleapis.com/fcm/send/telefono-1",
                "https://fcm.googleapis.com/fcm/send/telefono-2",
            },
        )

    def test_push_sender_formats_notification_payload_and_uses_vapid(self):
        suscripcion = self.suscripcion_push()
        respuesta_push = MagicMock(status_code=201)
        with patch.dict(
            app_module.os.environ,
            {
                "VAPID_PRIVATE_KEY": "private-key-test",
                "VAPID_SUBJECT": "mailto:admin@example.com",
            },
        ):
            with patch.object(
                app_module,
                "webpush",
                return_value=respuesta_push,
            ) as enviar:
                resultado = app_module._enviar_mensaje_push(
                    suscripcion,
                    "Celo V-123: revisar hoy. Fecha: 2026-12-23.",
                    "alerta-prueba",
                )

        parametros = enviar.call_args.kwargs
        self.assertEqual(
            parametros["subscription_info"],
            suscripcion,
        )
        self.assertEqual(
            json.loads(parametros["data"]),
            {
                "title": "Control Ganado",
                "body": "🐄 Celo V-123: revisar hoy. Fecha: 2026-12-23.",
                "url": "/",
                "tag": "control-ganado-alerta-prueba",
            },
        )
        self.assertEqual(
            parametros["vapid_claims"],
            {"sub": "mailto:admin@example.com"},
        )
        self.assertEqual(resultado["estado"], "201")

    def test_expired_push_subscription_is_removed(self):
        suscripcion = self.suscripcion_push()
        self.guardar_suscripcion_push(suscripcion)
        error = app_module.WebPushException(
            "Gone",
            response=MagicMock(status_code=410),
        )
        with patch.dict(
            app_module.os.environ,
            {
                "VAPID_PRIVATE_KEY": "private-key-test",
                "VAPID_SUBJECT": "mailto:admin@example.com",
            },
        ):
            with patch.object(
                app_module,
                "webpush",
                side_effect=error,
            ):
                with self.assertRaises(
                    app_module.ErrorNotificacionExterna
                ):
                    app_module._enviar_mensaje_push(
                        suscripcion,
                        "Prueba",
                        "alerta-prueba",
                    )

        self.assertEqual(app_module._suscripciones_push(), [])

    def test_configuracion_sin_clave_en_servidor_no_se_abre(self):
        with patch.dict(app_module.os.environ, {"NOTIFICATIONS_ADMIN_TOKEN": ""}):
            respuesta = self.cliente.get(
                "/notificaciones/configuracion",
                headers=self.headers_admin,
            )
        self.assertEqual(respuesta.status_code, 503)

    def test_inicio_publicado_incluye_acceso_a_configuracion(self):
        with patch.dict(app_module.os.environ, {"VERCEL": "1"}):
            respuesta = self.cliente.get("/")

        self.assertEqual(respuesta.status_code, 200)
        contenido = respuesta.get_data(as_text=True)
        respuesta.close()
        self.assertIn(
            "Configuración de notificaciones",
            contenido,
        )

    def test_prueba_envia_mensaje_al_numero_guardado(self):
        self.guardar_configuracion(
            numeros_telefono=["+50680000001", "+50680000002"]
        )
        with patch.object(
            app_module,
            "_enviar_mensaje_twilio",
            side_effect=[
                {"sid": "SM-test-1", "estado": "queued"},
                {"sid": "SM-test-2", "estado": "queued"},
            ],
        ) as enviar:
            respuesta = self.cliente.post(
                "/notificaciones/prueba",
                headers=self.headers_admin,
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["canales_enviados"], ["sms"])
        self.assertEqual(respuesta.get_json()["mensajes_enviados"], 2)
        self.assertEqual(respuesta.get_json()["destinatarios_enviados"], 2)
        self.assertEqual(enviar.call_args.args[0], "sms")
        self.assertEqual(
            [llamada.args[1] for llamada in enviar.call_args_list],
            ["+50680000001", "+50680000002"],
        )
        self.assertIn("PRUEBA", enviar.call_args.args[2])

    def test_whatsapp_falla_y_la_prueba_usa_sms_si_esta_configurado(self):
        self.guardar_configuracion(canal="whatsapp")
        with patch.dict(
            app_module.os.environ,
            {"TWILIO_SMS_FROM": "+15550000000"},
        ):
            with patch.object(
                app_module,
                "_enviar_mensaje_twilio",
                side_effect=[
                    app_module.ErrorNotificacionExterna("WhatsApp no disponible"),
                    {"sid": "SM-fallback", "estado": "queued"},
                ],
            ) as enviar:
                respuesta = self.cliente.post(
                    "/notificaciones/prueba",
                    headers=self.headers_admin,
                )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["canales_enviados"], ["sms"])
        self.assertEqual(enviar.call_args_list[0].args[0], "whatsapp")
        self.assertEqual(enviar.call_args_list[1].args[0], "sms")

    def test_opcion_ambos_envia_un_mensaje_por_cada_canal(self):
        self.guardar_configuracion(canal="ambos")
        with patch.object(
            app_module,
            "_enviar_mensaje_twilio",
            side_effect=[
                {"sid": "SM-wa", "estado": "queued"},
                {"sid": "SM-sms", "estado": "queued"},
            ],
        ) as enviar:
            respuesta = self.cliente.post(
                "/notificaciones/prueba",
                headers=self.headers_admin,
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.get_json()["canales_enviados"],
            ["whatsapp", "sms"],
        )
        self.assertEqual(
            [llamada.args[0] for llamada in enviar.call_args_list],
            ["whatsapp", "sms"],
        )

    def test_falla_parcial_informa_que_el_sms_si_fue_enviado(self):
        self.guardar_configuracion(canal="ambos")
        with patch.object(
            app_module,
            "_enviar_mensaje_twilio",
            side_effect=[
                app_module.ErrorNotificacionExterna(
                    "WhatsApp no disponible"
                ),
                {"sid": "SM-sms", "estado": "queued"},
            ],
        ):
            respuesta = self.cliente.post(
                "/notificaciones/prueba",
                headers=self.headers_admin,
            )

        self.assertEqual(respuesta.status_code, 502)
        self.assertEqual(respuesta.get_json()["canales_enviados"], ["sms"])
        self.assertIn(
            "WhatsApp no disponible",
            respuesta.get_json()["errores"][0],
        )

    def test_twilio_envia_plantilla_aprobada_con_variables_y_destino_whatsapp(self):
        with patch.dict(
            app_module.os.environ,
            {
                "TWILIO_ACCOUNT_SID": "AC" + "1" * 32,
                "TWILIO_API_KEY": "SK" + "1" * 32,
                "TWILIO_API_SECRET": "secreto-de-prueba",
                "TWILIO_WHATSAPP_FROM": "+14155550123",
                "TWILIO_MESSAGING_SERVICE_SID": "MG" + "2" * 32,
                "TWILIO_WHATSAPP_CONTENT_SID": "HX" + "3" * 32,
            },
        ):
            respuesta = MagicMock()
            respuesta.read.return_value = json.dumps({
                "sid": "SM-whatsapp",
                "status": "queued",
            }).encode("utf-8")
            respuesta.__enter__.return_value = respuesta
            with patch.object(
                app_module.urllib.request,
                "urlopen",
                return_value=respuesta,
            ) as urlopen:
                resultado = app_module._enviar_mensaje_twilio(
                    "whatsapp",
                    "+50688887777",
                    "Celo postparto V-123: revisar. Fecha: 2026-06-01.",
                )

        self.assertEqual(resultado["sid"], "SM-whatsapp")
        request = urlopen.call_args.args[0]
        campos = urllib.parse.parse_qs(request.data.decode("utf-8"))
        self.assertEqual(campos["To"], ["whatsapp:+50688887777"])
        self.assertEqual(campos["From"], ["whatsapp:+14155550123"])
        self.assertEqual(
            json.loads(campos["ContentVariables"][0])["1"],
            "Celo postparto V-123: revisar. Fecha: 2026-06-01.",
        )

    def test_twilio_envia_sms_con_el_mensaje_formateado(self):
        with patch.dict(
            app_module.os.environ,
            {
                "TWILIO_ACCOUNT_SID": "AC" + "1" * 32,
                "TWILIO_API_KEY": "SK" + "1" * 32,
                "TWILIO_API_SECRET": "secreto-de-prueba",
                "TWILIO_SMS_FROM": "+14155550123",
            },
        ):
            respuesta = MagicMock()
            respuesta.read.return_value = json.dumps({
                "sid": "SM-sms",
                "status": "queued",
            }).encode("utf-8")
            respuesta.__enter__.return_value = respuesta
            with patch.object(
                app_module.urllib.request,
                "urlopen",
                return_value=respuesta,
            ) as urlopen:
                resultado = app_module._enviar_mensaje_twilio(
                    "sms",
                    "+50688887777",
                    "Celo postparto V-123: revisar. Fecha: 2026-06-01.",
                )

        self.assertEqual(resultado["sid"], "SM-sms")
        campos = urllib.parse.parse_qs(
            urlopen.call_args.args[0].data.decode("utf-8")
        )
        self.assertEqual(campos["To"], ["+50688887777"])
        self.assertEqual(campos["From"], ["+14155550123"])
        self.assertEqual(
            campos["Body"],
            [
                "🐄 Alerta Ganadera: Celo postparto V-123: revisar. "
                "Fecha: 2026-06-01. Revisa la app."
            ],
        )

    def test_cron_envia_cada_alerta_una_vez_y_no_quita_alerta_interna(self):
        hoy = date(2026, 6, 1)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute("""
                INSERT INTO animales (
                    arete, sexo, etapa, finca_id, ultima_fecha_parto
                )
                VALUES (?, 'Hembra', 'Ganado', 1, ?)
            """, (
                "VACA-22",
                (hoy - timedelta(days=22)).isoformat(),
            ))
            conexion.commit()
        finally:
            conexion.close()
        self.guardar_configuracion(canal="sms", habilitadas=True)

        with patch.object(app_module, "_fecha_hoy_local", return_value=hoy):
            with patch.object(
                app_module,
                "_enviar_mensaje_twilio",
                return_value={"sid": "SM-alerta", "estado": "queued"},
            ) as enviar:
                primera = self.cliente.get(
                    "/cron/notificaciones",
                    headers={"Authorization": f"Bearer {'B' * 32}"},
                )
                segunda = self.cliente.get(
                    "/cron/notificaciones",
                    headers={"Authorization": f"Bearer {'B' * 32}"},
                )
            alertas_internas = self.cliente.get("/alertas").get_json()

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(primera.get_json()["enviadas"], 2)
        self.assertEqual(segunda.get_json()["enviadas"], 0)
        self.assertEqual(enviar.call_count, 2)
        self.assertIn(
            "celo_postparto",
            {alerta["tipo"] for alerta in alertas_internas},
        )
        self.assertIn(
            "palpacion",
            {alerta["tipo"] for alerta in alertas_internas},
        )

    def test_cron_envia_alertas_a_cada_dispositivo_y_deduplica(self):
        hoy = date(2026, 6, 1)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute("""
                INSERT INTO animales (
                    arete, sexo, etapa, finca_id, ultima_fecha_parto
                )
                VALUES (?, 'Hembra', 'Ganado', 1, ?)
            """, (
                "VACA-DOS",
                (hoy - timedelta(days=22)).isoformat(),
            ))
            conexion.execute("""
                INSERT INTO palpaciones (arete, fecha, resultado)
                VALUES (?, ?, 'No concluyente')
            """, ("VACA-DOS", hoy.isoformat()))
            conexion.commit()
        finally:
            conexion.close()
        with patch.dict(
            app_module.os.environ,
            {"VAPID_PUBLIC_KEY": "A" * 87},
        ):
            for identificador in ("telefono-1", "telefono-2"):
                guardada = self.guardar_suscripcion_push(
                    self.suscripcion_push(identificador)
                )
                self.assertEqual(guardada.status_code, 200)
            self.guardar_configuracion(
                canal="push",
                habilitadas=True,
                numeros_telefono=[],
            )

        with patch.object(app_module, "_fecha_hoy_local", return_value=hoy):
            with patch.object(
                app_module,
                "_enviar_mensaje_push",
                side_effect=[
                    {"sid": "uno", "estado": "201"},
                    {"sid": "dos", "estado": "201"},
                ],
            ) as enviar:
                primera = self.cliente.get(
                    "/cron/notificaciones",
                    headers={"Authorization": f"Bearer {'B' * 32}"},
                )
                segunda = self.cliente.get(
                    "/cron/notificaciones",
                    headers={"Authorization": f"Bearer {'B' * 32}"},
                )

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(primera.get_json()["enviadas"], 2)
        self.assertEqual(segunda.get_json()["enviadas"], 0)
        self.assertEqual(
            {
                llamada.args[0]["endpoint"]
                for llamada in enviar.call_args_list
            },
            {
                "https://fcm.googleapis.com/fcm/send/telefono-1",
                "https://fcm.googleapis.com/fcm/send/telefono-2",
            },
        )

    def test_cron_requiere_secreto_y_respeta_notificaciones_desactivadas(self):
        sin_clave = self.cliente.get("/cron/notificaciones")
        self.assertEqual(sin_clave.status_code, 401)
        self.guardar_configuracion(habilitadas=False)

        respuesta = self.cliente.get(
            "/cron/notificaciones",
            headers={"Authorization": f"Bearer {'B' * 32}"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["enviadas"], 0)

    def test_cron_no_envia_desde_el_proyecto_de_solo_consulta(self):
        self.guardar_configuracion(habilitadas=True)
        with patch.dict(
            app_module.os.environ,
            {"CONTROL_GANADO_SOLO_CONSULTA": "1"},
        ):
            with patch.object(
                app_module,
                "_enviar_mensaje_twilio",
            ) as enviar:
                respuesta = self.cliente.get(
                    "/cron/notificaciones",
                    headers={"Authorization": f"Bearer {'B' * 32}"},
                )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["enviadas"], 0)
        enviar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
