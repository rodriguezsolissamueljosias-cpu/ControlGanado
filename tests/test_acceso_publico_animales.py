import sqlite3
import os
import tempfile
import unittest
from datetime import date, timedelta, timedelta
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
            "partos_anteriores": 2,
            "ultima_fecha_parto": "2026-10-15",
            "observaciones": "",
            "estado": "Activo",
            "color": "verde",
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.get_json()["ok"])

        animales = self.cliente.get("/animales")
        self.assertEqual(animales.status_code, 200)
        self.assertEqual(animales.get_json()[0]["arete"], "A-1")
        self.assertEqual(animales.get_json()[0]["finca_id"], 1)
        self.assertEqual(animales.get_json()[0]["partos"], 2)
        self.assertEqual(animales.get_json()[0]["ultima_fecha_parto"], "2026-10-15")

        parto = self.cliente.post("/partos", json={
            "arete": "A-1",
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
        })
        self.assertEqual(parto.status_code, 201)
        animal_actualizado = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "A-1"
        )
        self.assertEqual(animal_actualizado["partos"], 3)

    def test_partos_anteriores_son_opcionales_y_rechaza_valores_invalidos(self):
        respuesta = self.cliente.post("/animales", json={
            "arete": "SIN-PARTOS",
            "sexo": "Hembra",
        })
        self.assertEqual(respuesta.status_code, 200)
        animal = self.cliente.get("/animales").get_json()[0]
        self.assertEqual(animal["partos"], 0)

        respuesta_invalida = self.cliente.post("/animales", json={
            "arete": "PARTOS-INVALIDOS",
            "sexo": "Hembra",
            "partos_anteriores": -1,
        })
        self.assertEqual(respuesta_invalida.status_code, 400)

        fecha_futura = (app_module._fecha_hoy_local() + timedelta(days=1)).isoformat()
        parto_futuro = self.cliente.post("/animales", json={
            "arete": "FECHA-PARTO-FUTURA",
            "sexo": "Hembra",
            "ultima_fecha_parto": fecha_futura,
        })
        self.assertEqual(parto_futuro.status_code, 400)

    def test_partos_anteriores_no_vuelve_a_contar_historial_existente_del_arete(self):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO partos (arete, fecha_parto)
                VALUES ('ARETE-REUTILIZADO', '2020-05-01')
                """
            )
            conexion.commit()
        finally:
            conexion.close()

        respuesta = self.cliente.post("/animales", json={
            "arete": "ARETE-REUTILIZADO",
            "sexo": "Hembra",
            "partos_anteriores": 3,
        })
        self.assertEqual(respuesta.status_code, 200)

        animal = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "ARETE-REUTILIZADO"
        )
        self.assertEqual(animal["partos"], 3)

        parto_nuevo = self.cliente.post("/partos", json={
            "arete": "ARETE-REUTILIZADO",
            "fecha_parto": date.today().isoformat(),
        })
        self.assertEqual(parto_nuevo.status_code, 201)
        animal_despues = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "ARETE-REUTILIZADO"
        )
        self.assertEqual(animal_despues["partos"], 4)

    def test_partos_futuros_no_se_suman_al_total_de_partos_registrados(self):
        respuesta = self.cliente.post("/animales", json={
            "arete": "PARTO-FUTURO",
            "sexo": "Hembra",
            "partos_anteriores": 3,
        })
        self.assertEqual(respuesta.status_code, 200)

        conexion = sqlite3.connect(self.ruta_db)
        try:
            fecha_futura = (date.today() + timedelta(days=1)).isoformat()
            conexion.execute(
                """
                INSERT INTO partos (arete, fecha_parto)
                VALUES (?, ?)
                """,
                ("PARTO-FUTURO", fecha_futura),
            )
            conexion.commit()
        finally:
            conexion.close()

        animal = next(
            item for item in self.cliente.get("/animales").get_json()
            if item["arete"] == "PARTO-FUTURO"
        )
        self.assertEqual(animal["partos"], 3)

    def test_actualiza_informacion_del_animal_y_valida_los_partos_anteriores(self):
        creacion = self.cliente.post("/animales", json={
            "arete": "VACA-EDITAR",
            "sexo": "Hembra",
            "partos_anteriores": 2,
            "ultima_fecha_parto": "2024-06-10",
        })
        self.assertEqual(creacion.status_code, 200)

        actualizacion = self.cliente.put("/animales/VACA-EDITAR", json={
            "raza": "Angus",
            "sexo": "Hembra",
            "fecha_nacimiento": "2020-03-15",
            "partos_anteriores": 3,
            "ultima_fecha_parto": "",
            "arete_madre": "MADRE-1",
            "arete_padre": "PADRE-1",
            "estado": "Activo",
            "color": "azul",
            "observaciones": "Información corregida",
        })
        self.assertEqual(actualizacion.status_code, 200)

        animal = next(
            item for item in self.cliente.get("/animales").get_json()
            if item["arete"] == "VACA-EDITAR"
        )
        self.assertEqual(animal["raza"], "Angus")
        self.assertEqual(animal["fecha_nacimiento"], "2020-03-15")
        self.assertEqual(animal["partos_anteriores"], 3)
        self.assertEqual(animal["partos"], 3)
        self.assertEqual(animal["ultima_fecha_parto"], "")
        self.assertEqual(animal["arete_madre"], "MADRE-1")
        self.assertEqual(animal["arete_padre"], "PADRE-1")
        self.assertEqual(animal["observaciones"], "Información corregida")

        fecha_invalida = self.cliente.put("/animales/VACA-EDITAR", json={
            "fecha_nacimiento": "fecha-invalida",
        })
        self.assertEqual(fecha_invalida.status_code, 400)
        ultima_fecha_futura = self.cliente.put("/animales/VACA-EDITAR", json={
            "ultima_fecha_parto": (
                app_module._fecha_hoy_local() + timedelta(days=1)
            ).isoformat(),
        })
        self.assertEqual(ultima_fecha_futura.status_code, 400)

    def test_separa_animales_por_finca_y_permite_trasladarlos(self):
        for arete, finca_id in (("A-1", 1), ("B-2", 2)):
            respuesta = self.cliente.post("/animales", json={
                "arete": arete,
                "sexo": "Hembra",
                "finca_id": finca_id,
            })
            self.assertEqual(respuesta.status_code, 200)

        finca_uno = self.cliente.get("/animales?finca_id=1").get_json()
        finca_dos = self.cliente.get("/animales?finca_id=2").get_json()
        self.assertEqual([animal["arete"] for animal in finca_uno], ["A-1"])
        self.assertEqual([animal["arete"] for animal in finca_dos], ["B-2"])

        traslado = self.cliente.patch(
            "/animales/A-1/finca",
            json={"finca_id": 2},
        )
        self.assertEqual(traslado.status_code, 200)
        self.assertEqual(self.cliente.get("/animales?finca_id=1").get_json(), [])
        self.assertEqual(
            {animal["arete"] for animal in self.cliente.get(
                "/animales?finca_id=2"
            ).get_json()},
            {"A-1", "B-2"},
        )

    def test_ganado_suelto_es_ubicacion_valida_y_permite_traslados_en_ambos_sentidos(self):
        for arete, finca_id in (("A-1", 1), ("S-3", 0)):
            respuesta = self.cliente.post("/animales", json={
                "arete": arete,
                "sexo": "Hembra",
                "finca_id": finca_id,
            })
            self.assertEqual(respuesta.status_code, 200)

        self.assertEqual(
            [animal["arete"] for animal in
             self.cliente.get("/animales?finca_id=0").get_json()],
            ["S-3"],
        )
        a_suelto = self.cliente.patch(
            "/animales/A-1/finca",
            json={"finca_id": 0},
        )
        s_a_finca_dos = self.cliente.patch(
            "/animales/S-3/finca",
            json={"finca_id": 2},
        )
        self.assertEqual(a_suelto.status_code, 200)
        self.assertEqual(s_a_finca_dos.status_code, 200)
        self.assertEqual(
            [animal["arete"] for animal in
             self.cliente.get("/animales?finca_id=0").get_json()],
            ["A-1"],
        )
        self.assertEqual(
            [animal["arete"] for animal in
             self.cliente.get("/animales?finca_id=2").get_json()],
            ["S-3"],
        )
    def test_rechaza_finca_invalida_y_filtra_historial_por_finca(self):
        self.cliente.post("/animales", json={
            "arete": "A-1",
            "sexo": "Hembra",
            "finca_id": 1,
        })
        self.cliente.post("/animales", json={
            "arete": "B-2",
            "sexo": "Hembra",
            "finca_id": 2,
        })
        conexion = sqlite3.connect(self.ruta_db)
        try:
            for arete in ("A-1", "B-2"):
                conexion.execute(
                    """
                    INSERT INTO gestaciones (
                        arete, fecha_monta, fecha_probable_parto, estado
                    )
                    VALUES (?, ?, ?, 'Activa')
                    """,
                    (
                        arete,
                        date.today().isoformat(),
                        date.today().isoformat(),
                    ),
                )
                conexion.execute(
                    "INSERT INTO partos (arete, fecha_parto) VALUES (?, ?)",
                    (arete, date.today().isoformat()),
                )
                conexion.execute(
                    """
                    INSERT INTO palpaciones (arete, fecha, resultado)
                    VALUES (?, ?, 'Vacía')
                    """,
                    (arete, date.today().isoformat()),
                )
                conexion.execute(
                    """
                    INSERT INTO vacunas (
                        arete, vacuna, fecha_aplicacion
                    )
                    VALUES (?, 'Prueba', ?)
                    """,
                    (arete, date.today().isoformat()),
                )
            conexion.commit()
        finally:
            conexion.close()

        invalida = self.cliente.get("/animales?finca_id=3")
        alertas_inicio = self.cliente.get("/alertas").get_json()
        fincas = {
            finca_id: {
                "gestaciones": self.cliente.get(
                    f"/gestaciones?finca_id={finca_id}"
                ).get_json(),
                "partos_proximos": self.cliente.get(
                    f"/partos/proximos?finca_id={finca_id}"
                ).get_json(),
                "partos": self.cliente.get(
                    f"/partos?finca_id={finca_id}"
                ).get_json(),
                "palpaciones": self.cliente.get(
                    f"/palpaciones?finca_id={finca_id}"
                ).get_json(),
                "vacunas": self.cliente.get(
                    f"/vacunas?finca_id={finca_id}"
                ).get_json(),
                "alertas": self.cliente.get(
                    f"/alertas?finca_id={finca_id}"
                ).get_json(),
            }
            for finca_id in (1, 2)
        }

        self.assertEqual(invalida.status_code, 400)
        self.assertEqual(
            {(alerta["arete"], alerta["finca_id"]) for alerta in alertas_inicio},
            {("A-1", 1), ("B-2", 2)},
        )
        for finca_id, arete in ((1, "A-1"), (2, "B-2")):
            self.assertEqual(
                [item["arete"] for item in fincas[finca_id]["gestaciones"]],
                [arete],
            )
            self.assertEqual(
                [item["arete"] for item in fincas[finca_id]["partos_proximos"]],
                [arete],
            )
            self.assertEqual(
                [item["arete"] for item in fincas[finca_id]["partos"]],
                [arete],
            )
            self.assertEqual(
                [item["arete"] for item in fincas[finca_id]["palpaciones"]],
                [arete],
            )
            self.assertEqual(
                [item["arete"] for item in fincas[finca_id]["vacunas"]],
                [arete],
            )
            self.assertEqual(
                {item["arete"] for item in fincas[finca_id]["alertas"]},
                {arete},
            )
            self.assertTrue(all(
                item["finca_id"] == finca_id
                for item in fincas[finca_id]["alertas"]
            ))

    def test_migra_los_animales_existentes_a_finca_uno(self):
        ruta_legacy = str(Path(self.directorio_temporal.name) / "legacy.db")
        conexion = sqlite3.connect(ruta_legacy)
        try:
            conexion.execute("""
                CREATE TABLE animales (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    arete TEXT UNIQUE NOT NULL,
                    raza TEXT,
                    sexo TEXT,
                    fecha_nacimiento TEXT,
                    observaciones TEXT,
                    estado TEXT,
                    color TEXT,
                    etapa TEXT NOT NULL DEFAULT 'Ganado'
                )
            """)
            conexion.execute(
                "INSERT INTO animales (arete) VALUES ('LEGACY-1')"
            )
            conexion.commit()
        finally:
            conexion.close()

        with patch.object(database, "DB_PATH", ruta_legacy):
            database._crear_base_sqlite()

        conexion = sqlite3.connect(ruta_legacy)
        try:
            finca_id = conexion.execute(
                "SELECT finca_id FROM animales WHERE arete = 'LEGACY-1'"
            ).fetchone()[0]
        finally:
            conexion.close()
        self.assertEqual(finca_id, 1)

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

    def test_modo_consulta_sirve_interfaz_sin_edicion_en_inicio(self):
        with patch.dict(os.environ, {
            "VERCEL": "1",
            "CONTROL_GANADO_SOLO_CONSULTA": "1",
        }):
            respuesta = self.cliente.get("/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"Consulta de informaci", respuesta.data)
        respuesta.close()

    def test_modo_consulta_bloquea_escrituras_aunque_se_llame_la_api(self):
        self.cliente.post("/animales", json={
            "arete": "CONSULTA-1",
            "sexo": "Hembra",
        })

        with patch.dict(os.environ, {
            "CONTROL_GANADO_SOLO_CONSULTA": "1",
        }):
            lectura = self.cliente.get("/animales")
            creacion = self.cliente.post("/animales", json={
                "arete": "CONSULTA-2",
                "sexo": "Hembra",
            })
            actualizacion = self.cliente.patch(
                "/animales/CONSULTA-1/finca",
                json={"finca_id": 2},
            )
            eliminacion = self.cliente.delete("/animales/CONSULTA-1")
            limpiar_alertas = self.cliente.post(
                "/alertas/descartar",
                json={"ids": []},
            )

        self.assertEqual(lectura.status_code, 200)
        self.assertEqual(creacion.status_code, 403)
        self.assertEqual(actualizacion.status_code, 403)
        self.assertEqual(eliminacion.status_code, 403)
        self.assertEqual(limpiar_alertas.status_code, 403)
        self.assertEqual(
            [animal["arete"] for animal in self.cliente.get(
                "/animales"
            ).get_json()],
            ["CONSULTA-1"],
        )


if __name__ == "__main__":
    unittest.main()
