import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import app as app_module
from backend import database


class NotificacionesSoloAppTests(unittest.TestCase):
    def setUp(self):
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.ruta_db = str(Path(self.directorio_temporal.name) / "pruebas.db")
        self.parche_db = patch.object(database, "DB_PATH", self.ruta_db)
        self.parche_app = patch.object(app_module, "DB_PATH", self.ruta_db)
        self.parche_db.start()
        self.parche_app.start()
        database.crear_base_datos()
        self.cliente = app_module.app.test_client()

    def tearDown(self):
        self.parche_app.stop()
        self.parche_db.stop()
        self.directorio_temporal.cleanup()

    def test_external_notification_endpoints_are_removed(self):
        endpoints = (
            ("GET", "/notificaciones/configuracion"),
            ("PUT", "/notificaciones/configuracion"),
            ("GET", "/notificaciones/push/clave-publica"),
            ("POST", "/notificaciones/push/suscripcion"),
            ("DELETE", "/notificaciones/push/suscripcion"),
            ("POST", "/notificaciones/prueba"),
            ("GET", "/cron/notificaciones"),
        )

        for method, path in endpoints:
            with self.subTest(method=method, path=path):
                respuesta = self.cliente.open(path, method=method)
                self.assertIn(respuesta.status_code, (404, 405))

    def test_migration_removes_external_data_and_keeps_cattle_and_alerts(self):
        conexion = sqlite3.connect(self.ruta_db)
        try:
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
                INSERT INTO configuracion_notificaciones
                VALUES (1, '+50680000001', 'sms', 1, '2026-01-01')
            """)
            conexion.execute("""
                CREATE TABLE notificaciones_push (
                    endpoint TEXT PRIMARY KEY,
                    suscripcion_json TEXT NOT NULL,
                    fecha_creada TEXT NOT NULL
                )
            """)
            conexion.execute("""
                INSERT INTO notificaciones_push
                VALUES ('https://push.example/device', '{}', '2026-01-01')
            """)
            conexion.execute("""
                CREATE TABLE alertas_externas_enviadas (
                    alerta_id TEXT NOT NULL,
                    canal TEXT NOT NULL,
                    fecha_enviada TEXT NOT NULL,
                    sid_mensaje TEXT NOT NULL,
                    PRIMARY KEY (alerta_id, canal)
                )
            """)
            conexion.execute("""
                INSERT INTO alertas_externas_enviadas
                VALUES ('alerta', 'sms', '2026-01-01', 'mensaje')
            """)
            conexion.execute("""
                INSERT INTO animales (arete, sexo, etapa, finca_id)
                VALUES ('VACA-1', 'Hembra', 'Ganado', 1)
            """)
            conexion.execute("""
                INSERT INTO alertas_descartadas (id, fecha_descartada)
                VALUES (?, '2026-01-01')
            """, ("a" * 64,))
            conexion.commit()
        finally:
            conexion.close()

        database._crear_base_sqlite()

        conexion = sqlite3.connect(self.ruta_db)
        try:
            tablas = {
                fila[0]
                for fila in conexion.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            animales = conexion.execute(
                "SELECT arete FROM animales"
            ).fetchall()
            alertas_descartadas = conexion.execute(
                "SELECT id FROM alertas_descartadas"
            ).fetchall()
        finally:
            conexion.close()

        self.assertNotIn("configuracion_notificaciones", tablas)
        self.assertNotIn("notificaciones_push", tablas)
        self.assertNotIn("alertas_externas_enviadas", tablas)
        self.assertEqual(animales, [("VACA-1",)])
        self.assertEqual(alertas_descartadas, [("a" * 64,)])

        respuesta = self.cliente.get("/alertas")
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(
            "palpacion",
            {alerta["tipo"] for alerta in respuesta.get_json()},
        )
