import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend import app as app_module
from backend import database


class PalpacionesAlertasTests(unittest.TestCase):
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

    def agregar_animal(self, arete, etapa="Ganado", finca_id=1):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO animales (arete, sexo, etapa, finca_id)
                VALUES (?, 'Hembra', ?, ?)
                """,
                (arete, etapa, finca_id)
            )
            conexion.commit()
        finally:
            conexion.close()

    def agregar_palpacion(self, arete, dias_atras):
        fecha = (date.today() - timedelta(days=dias_atras)).isoformat()
        self.agregar_palpacion_en_fecha(arete, fecha)

    def agregar_palpacion_en_fecha(self, arete, fecha):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO palpaciones (arete, fecha, resultado)
                VALUES (?, ?, 'No concluyente')
                """,
                (arete, fecha)
            )
            conexion.commit()
        finally:
            conexion.close()

    def test_alertas_incluyen_palpacion_y_parto_sin_alertar_registros_recientes(self):
        self.agregar_animal("A-1")
        self.agregar_animal("B-2")
        self.agregar_animal("C-3")
        self.agregar_animal("V-4", etapa="Vendido")
        hoy = app_module._fecha_hoy_local()
        fecha_limite = app_module._sumar_meses(hoy, -3)
        self.agregar_palpacion_en_fecha("A-1", fecha_limite.isoformat())
        self.agregar_palpacion_en_fecha(
            "B-2",
            (fecha_limite + timedelta(days=1)).isoformat()
        )

        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO gestaciones (
                    arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, 'Activa')
                """,
                (
                    "A-1",
                    (hoy - timedelta(days=250)).isoformat(),
                    (hoy + timedelta(days=10)).isoformat()
                )
            )
            conexion.commit()
        finally:
            conexion.close()

        respuesta = self.cliente.get("/alertas")

        self.assertEqual(respuesta.status_code, 200)
        alertas = respuesta.get_json()
        palpaciones = {
            alerta["arete"]: alerta
            for alerta in alertas
            if alerta["tipo"] == "palpacion"
        }
        self.assertEqual(set(palpaciones), {"A-1", "C-3"})
        self.assertEqual(
            palpaciones["A-1"]["dias_transcurridos"],
            (hoy - fecha_limite).days
        )
        self.assertEqual(
            palpaciones["A-1"]["fecha_referencia"],
            fecha_limite.isoformat()
        )
        self.assertEqual(
            palpaciones["A-1"]["fecha_aviso"],
            hoy.isoformat()
        )
        self.assertEqual(palpaciones["C-3"]["mensaje"], "Sin palpación registrada")
        self.assertNotIn("B-2", palpaciones)
        self.assertNotIn("V-4", palpaciones)
        self.assertIn("parto", {alerta["tipo"] for alerta in alertas})

    def test_alerta_secado_desde_siete_meses_hasta_la_fecha_probable_de_parto(self):
        hoy = app_module._fecha_hoy_local()
        parto_proximo = hoy + timedelta(days=50)
        parto_futuro = hoy + timedelta(days=120)
        parto_pasado = hoy - timedelta(days=10)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.executemany(
                """
                INSERT INTO gestaciones (
                    arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    (
                        "SECADO",
                        hoy.isoformat(),
                        parto_proximo.isoformat(),
                        "Confirmada",
                    ),
                    (
                        "AUN_NO",
                        hoy.isoformat(),
                        parto_futuro.isoformat(),
                        "Activa",
                    ),
                    (
                        "PARTO_PASADO",
                        hoy.isoformat(),
                        parto_pasado.isoformat(),
                        "Activa",
                    ),
                    (
                        "FINALIZADA",
                        hoy.isoformat(),
                        parto_proximo.isoformat(),
                        "Finalizada",
                    ),
                ),
            )
            conexion.commit()
        finally:
            conexion.close()

        respuesta = self.cliente.get("/alertas")

        self.assertEqual(respuesta.status_code, 200)
        secados = [
            alerta for alerta in respuesta.get_json()
            if alerta["tipo"] == "secado"
        ]
        self.assertEqual([alerta["arete"] for alerta in secados], ["SECADO"])
        self.assertLessEqual(secados[0]["dias"], 0)
        self.assertEqual(
            secados[0]["fecha"],
            app_module._sumar_meses(parto_proximo, -2).isoformat(),
        )
        self.assertEqual(
            secados[0]["fecha_referencia"],
            parto_proximo.isoformat(),
        )
        self.assertEqual(
            secados[0]["fecha_aviso"],
            app_module._sumar_meses(parto_proximo, -2).isoformat(),
        )
        self.assertIn("Secado pendiente", secados[0]["mensaje"])

    def test_alerta_regreso_a_lecheria_15_dias_antes_solo_para_ganado_suelto(self):
        hoy = date(2026, 6, 1)
        casos = (
            ("REGRESO_HOY", 15, 0, "Confirmada"),
            ("AUN_NO", 16, 0, "Activa"),
            ("ATRASADA_SUELTA", -3, 0, "Activa"),
            ("EN_FINCA", 15, 1, "Activa"),
            ("FINALIZADA", 15, 0, "Finalizada"),
        )
        for arete, _, finca_id, _ in casos:
            self.agregar_animal(arete, finca_id=finca_id)

        conexion = sqlite3.connect(self.ruta_db)
        try:
            for arete, dias_hasta_parto, finca_id, estado in casos:
                conexion.execute(
                    """
                    INSERT INTO gestaciones (
                        arete, fecha_monta, fecha_probable_parto, estado
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        arete,
                        (hoy - timedelta(days=250)).isoformat(),
                        (hoy + timedelta(days=dias_hasta_parto)).isoformat(),
                        estado,
                    ),
                )
            conexion.commit()
        finally:
            conexion.close()

        with patch.object(app_module, "_fecha_hoy_local", return_value=hoy):
            respuesta = self.cliente.get("/alertas")

        self.assertEqual(respuesta.status_code, 200)
        regresos = [
            alerta for alerta in respuesta.get_json()
            if alerta["tipo"] == "regreso_lecheria"
        ]
        por_arete = {alerta["arete"]: alerta for alerta in regresos}
        self.assertEqual(set(por_arete), {"REGRESO_HOY", "ATRASADA_SUELTA"})
        alerta = por_arete["REGRESO_HOY"]
        self.assertEqual(alerta["fecha_aviso"], hoy.isoformat())
        self.assertEqual(
            alerta["fecha_referencia"],
            (hoy + timedelta(days=15)).isoformat(),
        )
        self.assertIn("lechería para el ordeño", alerta["mensaje"])
        self.assertEqual(por_arete["ATRASADA_SUELTA"]["dias"], -18)

    def test_alerta_celo_postparto_persiste_y_muestra_todos_los_dias_desde_el_parto(self):
        hoy = app_module._fecha_hoy_local()
        casos = (
            ("POSTPARTO-21", 21),
            ("POSTPARTO-22", 22),
            ("POSTPARTO-30", 30),
            ("POSTPARTO-43", 43),
            ("POSTPARTO-52", 52),
            ("POSTPARTO-PREÑADA", 22),
        )
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.executemany(
                """
                INSERT INTO animales (
                    arete, sexo, etapa, finca_id, ultima_fecha_parto
                )
                VALUES (?, 'Hembra', 'Ganado', 1, ?)
                """,
                (
                    (arete, (hoy - timedelta(days=dias)).isoformat())
                    for arete, dias in casos
                ),
            )
            conexion.execute(
                """
                INSERT INTO gestaciones (
                    arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, 'Activa')
                """,
                ("POSTPARTO-PREÑADA", hoy.isoformat(), hoy.isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        avisos = [
            alerta for alerta in self.cliente.get("/alertas").get_json()
            if alerta["tipo"] == "celo_postparto"
        ]
        por_arete = {alerta["arete"]: alerta for alerta in avisos}
        self.assertEqual(
            set(por_arete),
            {"POSTPARTO-22", "POSTPARTO-30", "POSTPARTO-43", "POSTPARTO-52"},
        )
        self.assertEqual(por_arete["POSTPARTO-22"]["dias"], 0)
        self.assertEqual(por_arete["POSTPARTO-30"]["dias"], -8)
        self.assertEqual(por_arete["POSTPARTO-43"]["dias"], -21)
        self.assertEqual(por_arete["POSTPARTO-52"]["dias"], -30)
        self.assertEqual(
            por_arete["POSTPARTO-22"]["fecha_referencia"],
            (hoy - timedelta(days=22)).isoformat()
        )
        self.assertEqual(
            por_arete["POSTPARTO-22"]["fecha_aviso"],
            hoy.isoformat()
        )
        self.assertEqual(
            por_arete["POSTPARTO-52"]["fecha_aviso"],
            (hoy - timedelta(days=30)).isoformat()
        )
        self.assertEqual(
            por_arete["POSTPARTO-52"]["dias_desde_parto"],
            52
        )
        self.assertIn("Han pasado 52 días", por_arete["POSTPARTO-52"]["mensaje"])

    def test_parto_probable_no_reemplaza_ultimo_parto_hasta_confirmar_nacimiento(self):
        self.agregar_animal("PARTO-PENDIENTE")
        hoy = app_module._fecha_hoy_local()
        ultimo_parto_real = hoy - timedelta(days=22)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                "UPDATE animales SET ultima_fecha_parto = ? WHERE arete = ?",
                (ultimo_parto_real.isoformat(), "PARTO-PENDIENTE"),
            )
            conexion.commit()
        finally:
            conexion.close()

        respuesta = self.cliente.post("/partos", json={
            "arete": "PARTO-PENDIENTE",
            "fecha_parto": (hoy + timedelta(days=30)).isoformat(),
        })
        self.assertEqual(respuesta.status_code, 201)
        animal = next(
            item for item in self.cliente.get("/animales").get_json()
            if item["arete"] == "PARTO-PENDIENTE"
        )
        self.assertEqual(
            animal["ultima_fecha_parto"],
            ultimo_parto_real.isoformat()
        )
        self.assertNotIn(
            "celo_postparto",
            {
                alerta["tipo"]
                for alerta in self.cliente.get("/alertas").get_json()
                if alerta["arete"] == "PARTO-PENDIENTE"
            }
        )

        parto = self.cliente.get("/partos").get_json()[0]
        nacimiento_real = hoy.isoformat()
        resultado_nacimiento = self.cliente.post(
            f"/partos/{parto['id']}/resultado",
            json={
                "arete": "TERNERO-PENDIENTE",
                "sexo_cria": "Hembra",
                "fecha_nacimiento": nacimiento_real,
                "resultado_cria": "Vivo",
            },
        )
        self.assertEqual(resultado_nacimiento.status_code, 201)
        animal_actualizado = next(
            item for item in self.cliente.get("/animales").get_json()
            if item["arete"] == "PARTO-PENDIENTE"
        )
        self.assertEqual(
            animal_actualizado["ultima_fecha_parto"],
            nacimiento_real
        )

    def test_alerta_novilla_al_cumplir_18_meses(self):
        hoy = app_module._fecha_hoy_local()
        nacimiento_18_meses = app_module._sumar_meses(hoy, -18)
        nacimiento_17_meses = app_module._sumar_meses(hoy, -17)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.executemany(
                """
                INSERT INTO animales (
                    arete, sexo, fecha_nacimiento, etapa, arete_madre, finca_id
                )
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (
                    (
                        "NOVILLA-18",
                        "Hembra",
                        nacimiento_18_meses.isoformat(),
                        "Cría",
                        "MADRE",
                    ),
                    (
                        "NOVILLA-FUTURA",
                        "Hembra",
                        nacimiento_17_meses.isoformat(),
                        "Cría",
                        "MADRE",
                    ),
                    (
                        "MACHO-18",
                        "Macho",
                        nacimiento_18_meses.isoformat(),
                        "Cría",
                        "MADRE",
                    ),
                    (
                        "NOVILLA-VENDIDA",
                        "Hembra",
                        nacimiento_18_meses.isoformat(),
                        "Vendido",
                        "MADRE",
                    ),
                    (
                        "NOVILLA-PREÑADA",
                        "Hembra",
                        nacimiento_18_meses.isoformat(),
                        "Cría",
                        "MADRE",
                    ),
                ),
            )
            conexion.execute(
                """
                INSERT INTO gestaciones (
                    arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, 'Confirmada')
                """,
                ("NOVILLA-PREÑADA", hoy.isoformat(), hoy.isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        avisos = [
            alerta for alerta in self.cliente.get("/alertas").get_json()
            if alerta["tipo"] == "primer_celo"
        ]
        self.assertEqual([alerta["arete"] for alerta in avisos], ["NOVILLA-18"])
        self.assertEqual(avisos[0]["fecha"], hoy.isoformat())
        self.assertEqual(
            avisos[0]["fecha_referencia"],
            nacimiento_18_meses.isoformat()
        )
        self.assertEqual(avisos[0]["fecha_aviso"], hoy.isoformat())

    def test_tiempo_gestacion_muestra_meses_y_dias_hasta_el_fin_correspondiente(self):
        hoy = date(2026, 6, 16)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.executemany(
                """
                INSERT INTO animales (arete, sexo, etapa, finca_id)
                VALUES (?, 'Hembra', 'Ganado', 1)
                """,
                (
                    ("GESTACION-ACTIVA",),
                    ("GESTACION-FINALIZADA",),
                    ("GESTACION-FUTURA",),
                ),
            )
            conexion.executemany(
                """
                INSERT INTO gestaciones (
                    id, arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    (
                        101,
                        "GESTACION-ACTIVA",
                        "2026-01-15",
                        "2026-10-25",
                        "Confirmada",
                    ),
                    (
                        102,
                        "GESTACION-FINALIZADA",
                        "2026-01-15",
                        "2026-10-25",
                        "Finalizada",
                    ),
                    (
                        103,
                        "GESTACION-FUTURA",
                        "2026-06-17",
                        "2027-03-27",
                        "Activa",
                    ),
                ),
            )
            conexion.execute(
                """
                INSERT INTO partos (arete, gestacion_id, fecha_parto)
                VALUES (?, ?, ?)
                """,
                ("GESTACION-FINALIZADA", 102, "2026-06-16"),
            )
            conexion.commit()
        finally:
            conexion.close()

        with patch.object(app_module, "_fecha_hoy_local", return_value=hoy):
            respuesta = self.cliente.get("/gestaciones")

        self.assertEqual(respuesta.status_code, 200)
        gestaciones = {
            gestacion["arete"]: gestacion
            for gestacion in respuesta.get_json()
        }
        for arete in ("GESTACION-ACTIVA", "GESTACION-FINALIZADA"):
            self.assertEqual(gestaciones[arete]["meses_gestacion"], 5)
            self.assertEqual(gestaciones[arete]["dias_gestacion"], 1)
        self.assertEqual(
            gestaciones["GESTACION-FUTURA"]["tiempo_gestacion_estado"],
            "Aún no inicia",
        )

    def test_tiempo_gestacion_cumple_mes_en_ultimo_dia_de_febrero(self):
        self.agregar_animal("GESTACION-FIN-MES")
        respuesta = self.cliente.post("/gestaciones", json={
            "arete": "GESTACION-FIN-MES",
            "fecha_monta": "2024-01-31",
            "fecha_probable_parto": "2024-10-10",
        })
        self.assertEqual(respuesta.status_code, 201)

        with patch.object(
            app_module,
            "_fecha_hoy_local",
            return_value=date(2024, 2, 29),
        ):
            respuesta_lista = self.cliente.get("/gestaciones")

        self.assertEqual(respuesta_lista.status_code, 200)
        gestacion = respuesta_lista.get_json()[0]
        self.assertEqual(gestacion["meses_gestacion"], 1)
        self.assertEqual(gestacion["dias_gestacion"], 0)

    def test_descarta_alertas_sin_eliminar_el_animal_ni_crear_alertas_de_celo(self):
        hoy = app_module._fecha_hoy_local()
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO animales (
                    arete, sexo, etapa, finca_id, ultima_fecha_parto
                )
                VALUES (?, 'Hembra', 'Ganado', 1, ?)
                """,
                ("DESCARTAR-18", (hoy - timedelta(days=18)).isoformat()),
            )
            conexion.execute(
                """
                INSERT INTO gestaciones (
                    arete, fecha_monta, fecha_probable_parto, estado
                )
                VALUES (?, ?, ?, 'Activa')
                """,
                ("DESCARTAR-18", hoy.isoformat(), hoy.isoformat()),
            )
            conexion.execute(
                """
                INSERT INTO palpaciones (arete, fecha, resultado)
                VALUES (?, ?, 'Preñada')
                """,
                ("DESCARTAR-18", hoy.isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        alertas = self.cliente.get("/alertas").get_json()
        alerta = next(
            item for item in alertas
            if item["tipo"] == "parto"
        )
        self.assertNotIn("celo", {item["tipo"] for item in alertas})
        respuesta = self.cliente.post(
            "/alertas/descartar",
            json={"ids": [alerta["id"]]},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["cantidad"], 1)
        self.assertNotIn(
            alerta["id"],
            {
                item["id"]
                for item in self.cliente.get("/alertas").get_json()
            }
        )
        conexion = sqlite3.connect(self.ruta_db)
        try:
            existe = conexion.execute(
                "SELECT 1 FROM animales WHERE arete = ?",
                ("DESCARTAR-18",),
            ).fetchone()
        finally:
            conexion.close()
        self.assertIsNotNone(existe)

    def test_alerta_limpiada_reaparece_a_los_15_dias_y_reinicia_al_limpiar(self):
        hoy = app_module._fecha_hoy_local()
        arete = "ALERTA-REAPARECE"
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO animales (
                    arete, sexo, etapa, finca_id, ultima_fecha_parto
                )
                VALUES (?, 'Hembra', 'Ganado', 1, ?)
                """,
                (arete, (hoy - timedelta(days=22)).isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        alerta = next(
            item for item in self.cliente.get("/alertas").get_json()
            if item["arete"] == arete and item["tipo"] == "celo_postparto"
        )
        respuesta = self.cliente.post(
            "/alertas/descartar",
            json={"ids": [alerta["id"]]},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn(
            alerta["id"],
            {item["id"] for item in self.cliente.get("/alertas").get_json()}
        )

        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                "UPDATE alertas_descartadas SET fecha_descartada = ? WHERE id = ?",
                ((hoy - timedelta(days=14)).isoformat(), alerta["id"]),
            )
            conexion.commit()
        finally:
            conexion.close()
        self.assertNotIn(
            alerta["id"],
            {item["id"] for item in self.cliente.get("/alertas").get_json()}
        )

        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                "UPDATE alertas_descartadas SET fecha_descartada = ? WHERE id = ?",
                ((hoy - timedelta(days=15)).isoformat(), alerta["id"]),
            )
            conexion.commit()
        finally:
            conexion.close()
        self.assertIn(
            alerta["id"],
            {item["id"] for item in self.cliente.get("/alertas").get_json()}
        )

        respuesta_relimpieza = self.cliente.post(
            "/alertas/descartar",
            json={"ids": [alerta["id"]]},
        )
        self.assertEqual(respuesta_relimpieza.status_code, 200)
        self.assertNotIn(
            alerta["id"],
            {item["id"] for item in self.cliente.get("/alertas").get_json()}
        )

    def test_registra_palpacion_valida_y_rechaza_fecha_futura(self):
        self.agregar_animal("A-1")
        fecha = date.today().isoformat()

        respuesta = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": fecha,
            "resultado": "Preñada",
            "meses_gestacion": 3,
            "observaciones": "Revisión de prueba"
        })

        self.assertEqual(respuesta.status_code, 201)
        self.assertTrue(respuesta.get_json()["ok"])
        historial = self.cliente.get("/palpaciones").get_json()
        self.assertEqual(len(historial), 1)
        self.assertEqual(historial[0]["arete"], "A-1")
        self.assertEqual(historial[0]["resultado"], "Preñada")
        gestaciones = self.cliente.get("/gestaciones").get_json()
        self.assertEqual(len(gestaciones), 1)
        self.assertEqual(gestaciones[0]["meses_gestacion"], 3)
        self.assertEqual(
            gestaciones[0]["fecha_probable_parto"],
            (
                date.fromisoformat(gestaciones[0]["fecha_monta"])
                + timedelta(days=283)
            ).isoformat()
        )

        respuesta_sin_meses = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": fecha,
            "resultado": "Preñada"
        })
        self.assertEqual(respuesta_sin_meses.status_code, 400)
        self.assertEqual(len(self.cliente.get("/palpaciones").get_json()), 1)

        futura = (date.today() + timedelta(days=1)).isoformat()
        respuesta_futura = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": futura,
            "resultado": "Preñada"
        })
        self.assertEqual(respuesta_futura.status_code, 400)

    def test_palpacion_positiva_actualiza_gestacion_activa_existente(self):
        self.agregar_animal("A-1")
        hoy = date.today()
        respuesta_inicial = self.cliente.post("/gestaciones", json={
            "arete": "A-1",
            "fecha_monta": (hoy - timedelta(days=120)).isoformat(),
            "observaciones": "Nota previa conservada",
        })
        self.assertEqual(respuesta_inicial.status_code, 201)

        respuesta = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": hoy.isoformat(),
            "resultado": "Preñada",
            "meses_gestacion": 4,
        })

        self.assertEqual(respuesta.status_code, 201)
        gestaciones = self.cliente.get("/gestaciones").get_json()
        self.assertEqual(len(gestaciones), 1)
        self.assertEqual(gestaciones[0]["estado"], "Confirmada")
        self.assertEqual(gestaciones[0]["meses_gestacion"], 4)
        self.assertIn(
            "Nota previa conservada",
            gestaciones[0]["observaciones"]
        )

    def test_palpacion_vacia_no_crea_gestacion(self):
        self.agregar_animal("A-1")

        respuesta = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": date.today().isoformat(),
            "resultado": "Vacía",
        })

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(self.cliente.get("/gestaciones").get_json(), [])

    def test_elimina_palpacion_registrada(self):
        self.agregar_animal("A-1")
        respuesta = self.cliente.post("/palpaciones", json={
            "arete": "A-1",
            "fecha": date.today().isoformat(),
            "resultado": "Vacía",
        })
        self.assertEqual(respuesta.status_code, 201)
        palpacion = self.cliente.get("/palpaciones").get_json()[0]

        eliminacion = self.cliente.delete(
            f"/palpaciones/{palpacion['id']}"
        )
        no_encontrada = self.cliente.delete(
            f"/palpaciones/{palpacion['id']}"
        )

        self.assertEqual(eliminacion.status_code, 200)
        self.assertTrue(eliminacion.get_json()["ok"])
        self.assertEqual(self.cliente.get("/palpaciones").get_json(), [])
        self.assertEqual(no_encontrada.status_code, 404)

    def test_modulo_celos_ya_no_existe(self):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute("""
                CREATE TABLE celos (
                    id INTEGER PRIMARY KEY,
                    arete TEXT NOT NULL,
                    fecha_celo TEXT NOT NULL
                )
            """)
            conexion.execute(
                "INSERT INTO celos (arete, fecha_celo) VALUES (?, ?)",
                ("A-1", date.today().isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        database.crear_base_datos()

        self.assertEqual(self.cliente.get("/celos").status_code, 404)
        self.assertEqual(
            self.cliente.post("/celos", json={}).status_code,
            405,
        )
        conexion = sqlite3.connect(self.ruta_db)
        try:
            tabla = conexion.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = 'celos'"
            ).fetchone()
        finally:
            conexion.close()
        self.assertIsNone(tabla)

    def test_sumar_meses_ajusta_al_ultimo_dia_del_mes(self):
        self.assertEqual(
            app_module._sumar_meses(date(2024, 5, 31), -3),
            date(2024, 2, 29)
        )

    def test_partos_proximos_incluye_gestaciones_hasta_que_se_registra_el_parto(self):
        hoy = date.today()
        casos = (
            ("HOY", 0, "Activa"),
            ("ATRASADA", -5, "Confirmada"),
            ("FUTURA", 25, "Activa"),
            ("FINALIZADA", 10, "Finalizada"),
        )

        for arete, dias, estado in casos:
            self.agregar_animal(arete)
            respuesta = self.cliente.post("/gestaciones", json={
                "arete": arete,
                "fecha_monta": (hoy - timedelta(days=283)).isoformat(),
                "fecha_probable_parto": (
                    hoy + timedelta(days=dias)
                ).isoformat(),
                "estado": estado,
            })
            self.assertEqual(respuesta.status_code, 201)

        respuesta = self.cliente.get("/partos/proximos")

        self.assertEqual(respuesta.status_code, 200)
        partos = respuesta.get_json()
        por_arete = {parto["arete"]: parto for parto in partos}
        self.assertEqual(set(por_arete), {"HOY", "ATRASADA", "FUTURA"})
        self.assertEqual(por_arete["HOY"]["dias_restantes"], 0)
        self.assertEqual(por_arete["ATRASADA"]["dias_restantes"], -5)
        self.assertEqual(por_arete["FUTURA"]["dias_restantes"], 25)

    def test_registrar_nacimiento_relaciona_ternero_con_parto_y_padres(self):
        self.agregar_animal("A-1")
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                "UPDATE animales SET raza = 'Angus' WHERE arete = 'A-1'"
            )
            conexion.execute(
                """
                INSERT INTO animales (arete, raza, sexo, etapa, finca_id)
                VALUES ('PADRE-1', 'Hereford', 'Macho', 'Ganado', 1)
                """
            )
            conexion.commit()
        finally:
            conexion.close()

        fecha_monta = (date.today() - timedelta(days=283)).isoformat()
        respuesta_gestacion = self.cliente.post("/gestaciones", json={
            "arete": "A-1",
            "fecha_monta": fecha_monta,
            "fecha_probable_parto": date.today().isoformat(),
        })
        self.assertEqual(respuesta_gestacion.status_code, 201)
        gestacion = self.cliente.get("/gestaciones").get_json()[0]

        respuesta_invalida = self.cliente.post("/partos", json={
            "arete": "A-1",
            "fecha_parto": "no-es-una-fecha",
            "sexo_cria": "Hembra",
        })
        self.assertEqual(respuesta_invalida.status_code, 400)

        respuesta_parto = self.cliente.post("/partos", json={
            "arete": "A-1",
            "gestacion_id": gestacion["id"],
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
            "arete_padre_cria": "PADRE-1",
        })
        self.assertEqual(respuesta_parto.status_code, 201)
        parto = next(
            registro for registro in self.cliente.get("/partos").get_json()
            if registro["arete_padre_cria"] == "PADRE-1"
        )
        self.assertIsNone(parto["arete_cria"])
        self.assertEqual(parto["arete_padre_cria"], "PADRE-1")
        self.assertEqual(self.cliente.get("/partos/proximos").get_json(), [])
        self.assertEqual(len(self.cliente.get("/animales").get_json()), 2)

        respuesta_sin_arete = self.cliente.post(
            f"/partos/{parto['id']}/cria",
            json={},
        )
        self.assertEqual(respuesta_sin_arete.status_code, 400)
        respuesta_cria = self.cliente.post(
            f"/partos/{parto['id']}/cria",
            json={"arete": "TERNERA-1"},
        )
        self.assertEqual(respuesta_cria.status_code, 201)
        ternero = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "TERNERA-1"
        )
        self.assertEqual(ternero["raza"], "Angus")
        self.assertEqual(ternero["sexo"], "Hembra")
        self.assertEqual(ternero["arete_madre"], "A-1")
        self.assertEqual(ternero["arete_padre"], "PADRE-1")
        self.assertEqual(ternero["fecha_nacimiento"], date.today().isoformat())
        self.assertEqual(ternero["identificacion_madre"], "A-1")
        self.assertEqual(ternero["raza_madre"], "Angus")
        self.assertEqual(ternero["identificacion_padre"], "PADRE-1")
        self.assertEqual(ternero["raza_padre"], "Hereford")
        self.assertEqual(
            next(
                registro for registro in self.cliente.get("/partos").get_json()
                if registro["id"] == parto["id"]
            )["resultado_cria"],
            "Vivo"
        )
        self.assertEqual(
            self.cliente.post(
                f"/partos/{parto['id']}/cria",
                json={"arete": "OTRA-TERNERA"},
            ).status_code,
            409,
        )

    def test_registrar_cria_rechaza_un_arete_ya_existente(self):
        self.agregar_animal("MADRE")
        respuesta_cria = self.cliente.post("/animales", json={
            "arete": "CRIA-1",
            "raza": "Criolla",
            "sexo": "Hembra",
            "etapa": "Cría",
            "finca_id": 1,
        })
        self.assertEqual(respuesta_cria.status_code, 200)

        respuesta_parto = self.cliente.post("/partos", json={
            "arete": "MADRE",
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
        })
        self.assertEqual(respuesta_parto.status_code, 201)
        parto = self.cliente.get("/partos").get_json()[0]

        respuesta = self.cliente.post(
            f"/partos/{parto['id']}/cria",
            json={"arete": "CRIA-1"},
        )
        self.assertEqual(respuesta.status_code, 400)
        cria = next(animal for animal in self.cliente.get("/animales").get_json()
                    if animal["arete"] == "CRIA-1")
        self.assertEqual(cria["raza"], "Criolla")

    def test_registrar_nacimiento_actualiza_sexo_y_fecha_del_parto(self):
        self.agregar_animal("MADRE")
        respuesta_parto = self.cliente.post("/partos", json={
            "arete": "MADRE",
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
        })
        self.assertEqual(respuesta_parto.status_code, 201)
        parto = self.cliente.get("/partos").get_json()[0]
        fecha_nacimiento = (date.today() - timedelta(days=1)).isoformat()

        respuesta = self.cliente.post(
            f"/partos/{parto['id']}/resultado",
            json={
                "arete": "TERNERO-1",
                "sexo_cria": "Macho",
                "fecha_nacimiento": fecha_nacimiento,
                "resultado_cria": "Vivo",
            },
        )

        self.assertEqual(respuesta.status_code, 201)
        ternero = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "TERNERO-1"
        )
        self.assertEqual(ternero["sexo"], "Macho")
        self.assertEqual(ternero["fecha_nacimiento"], fecha_nacimiento)
        parto_actualizado = self.cliente.get("/partos").get_json()[0]
        self.assertEqual(parto_actualizado["fecha_parto"], fecha_nacimiento)
        self.assertEqual(parto_actualizado["resultado_cria"], "Vivo")

    def test_registrar_cria_que_no_sobrevivio_cierra_parto_sin_crear_animal(self):
        self.agregar_animal("MADRE")
        respuesta_parto = self.cliente.post("/partos", json={
            "arete": "MADRE",
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
        })
        self.assertEqual(respuesta_parto.status_code, 201)
        parto = self.cliente.get("/partos").get_json()[0]

        respuesta = self.cliente.post(
            f"/partos/{parto['id']}/resultado",
            json={
                "sexo_cria": "Hembra",
                "fecha_nacimiento": date.today().isoformat(),
                "resultado_cria": "No sobrevivió",
            },
        )

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(
            [animal["arete"] for animal in self.cliente.get("/animales").get_json()],
            ["MADRE"],
        )
        parto_actualizado = self.cliente.get("/partos").get_json()[0]
        self.assertEqual(parto_actualizado["resultado_cria"], "No sobrevivió")
        self.assertIsNone(parto_actualizado["arete_cria"])
        self.assertEqual(
            self.cliente.post(
                f"/partos/{parto['id']}/resultado",
                json={
                    "sexo_cria": "Hembra",
                    "fecha_nacimiento": date.today().isoformat(),
                    "resultado_cria": "No sobrevivió",
                },
            ).status_code,
            409,
        )
