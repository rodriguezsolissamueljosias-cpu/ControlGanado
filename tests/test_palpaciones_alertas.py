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

    def agregar_animal(self, arete, etapa="Ganado"):
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO animales (arete, sexo, etapa)
                VALUES (?, 'Hembra', ?)
                """,
                (arete, etapa)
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

    def test_celo_postparto_se_alerta_entre_18_y_22_dias(self):
        hoy = date.today()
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
                    ("POST-PARTO-18", (hoy - timedelta(days=18)).isoformat()),
                    ("POST-PARTO-22", (hoy - timedelta(days=22)).isoformat()),
                    ("POST-PARTO-17", (hoy - timedelta(days=17)).isoformat()),
                    ("POST-PARTO-23", (hoy - timedelta(days=23)).isoformat()),
                )
            )
            conexion.commit()
        finally:
            conexion.close()

        alertas = self.cliente.get("/alertas").get_json()
        alertas_celo_postparto = [
            alerta
            for alerta in alertas
            if alerta["tipo"] == "celo"
            and alerta["arete"].startswith("POST-PARTO")
        ]

        self.assertEqual(
            {alerta["arete"] for alerta in alertas_celo_postparto},
            {"POST-PARTO-18", "POST-PARTO-22"}
        )
        for alerta in alertas_celo_postparto:
            self.assertIn("Debe entrar o está en celo", alerta["mensaje"])

    def test_alertas_incluyen_palpar_celo_y_parto_sin_alertar_registros_recientes(self):
        self.agregar_animal("A-1")
        self.agregar_animal("B-2")
        self.agregar_animal("C-3")
        self.agregar_animal("V-4", etapa="Vendido")
        fecha_limite = app_module._sumar_meses(date.today(), -3)
        self.agregar_palpacion_en_fecha("A-1", fecha_limite.isoformat())
        self.agregar_palpacion_en_fecha(
            "B-2",
            (fecha_limite + timedelta(days=1)).isoformat()
        )

        hoy = date.today()
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                "INSERT INTO celos (arete, fecha_celo) VALUES (?, ?)",
                ("A-1", (hoy - timedelta(days=20)).isoformat())
            )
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
            (date.today() - fecha_limite).days
        )
        self.assertEqual(palpaciones["C-3"]["mensaje"], "Sin palpación registrada")
        self.assertNotIn("B-2", palpaciones)
        self.assertNotIn("V-4", palpaciones)
        self.assertIn("celo", {alerta["tipo"] for alerta in alertas})
        self.assertIn("parto", {alerta["tipo"] for alerta in alertas})

    def test_alerta_secado_desde_siete_meses_hasta_la_fecha_probable_de_parto(self):
        hoy = date.today()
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
        self.assertIn("Secado pendiente", secados[0]["mensaje"])

    def test_alerta_primer_celo_al_cumplir_18_meses_y_no_lo_repite(self):
        fecha_nacimiento = app_module._sumar_meses(date.today(), -18)
        fecha_futura = fecha_nacimiento + timedelta(days=1)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.executemany(
                """
                INSERT INTO animales (
                    arete, sexo, fecha_nacimiento, etapa, finca_id
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    (
                        "HEMBRA-18",
                        "Hembra",
                        fecha_nacimiento.isoformat(),
                        "Cría",
                        0,
                    ),
                    (
                        "HEMBRA-FUTURA",
                        "Hembra",
                        fecha_futura.isoformat(),
                        "Cría",
                        0,
                    ),
                    (
                        "MACHO-18",
                        "Macho",
                        fecha_nacimiento.isoformat(),
                        "Cría",
                        0,
                    ),
                    (
                        "VENDIDA-18",
                        "Hembra",
                        fecha_nacimiento.isoformat(),
                        "Vendido",
                        0,
                    ),
                    (
                        "CELO-REGISTRADO",
                        "Hembra",
                        fecha_nacimiento.isoformat(),
                        "Ganado",
                        0,
                    ),
                ),
            )
            conexion.execute(
                "INSERT INTO celos (arete, fecha_celo) VALUES (?, ?)",
                (
                    "CELO-REGISTRADO",
                    (date.today() - timedelta(days=30)).isoformat(),
                ),
            )
            conexion.commit()
        finally:
            conexion.close()

        respuesta = self.cliente.get("/alertas?finca_id=0")
        primeros_celos = [
            alerta for alerta in respuesta.get_json()
            if alerta["tipo"] == "primer_celo"
        ]

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [alerta["arete"] for alerta in primeros_celos],
            ["HEMBRA-18"],
        )
        fecha_alerta = app_module._sumar_meses(fecha_nacimiento, 18)
        self.assertLessEqual(primeros_celos[0]["dias"], 0)
        self.assertEqual(
            primeros_celos[0]["dias"],
            (fecha_alerta - date.today()).days,
        )
        self.assertEqual(
            primeros_celos[0]["fecha"],
            fecha_alerta.isoformat(),
        )
        self.assertIn(
            fecha_alerta.strftime("%d/%m/%Y"),
            primeros_celos[0]["mensaje"],
        )
        self.assertIn("HEMBRA-18", primeros_celos[0]["mensaje"])
        self.assertIn("Ganado suelto", primeros_celos[0]["mensaje"])

    def test_descarta_alertas_sin_eliminar_el_animal(self):
        fecha_nacimiento = app_module._sumar_meses(date.today(), -18)
        conexion = sqlite3.connect(self.ruta_db)
        try:
            conexion.execute(
                """
                INSERT INTO animales (
                    arete, sexo, fecha_nacimiento, etapa, finca_id
                )
                VALUES (?, 'Hembra', ?, 'Cría', 1)
                """,
                ("DESCARTAR-18", fecha_nacimiento.isoformat()),
            )
            conexion.commit()
        finally:
            conexion.close()

        alertas = self.cliente.get("/alertas").get_json()
        alerta = next(
            item for item in alertas
            if item["tipo"] == "primer_celo"
        )
        self.assertIn("Finca 1", alerta["mensaje"])
        respuesta = self.cliente.post(
            "/alertas/descartar",
            json={"ids": [alerta["id"]]},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()["cantidad"], 1)
        self.assertEqual(self.cliente.get("/alertas").get_json(), [])
        conexion = sqlite3.connect(self.ruta_db)
        try:
            existe = conexion.execute(
                "SELECT 1 FROM animales WHERE arete = ?",
                ("DESCARTAR-18",),
            ).fetchone()
        finally:
            conexion.close()
        self.assertIsNotNone(existe)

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

    def test_pronostico_de_celo_conserva_ciclo_y_ventana_estimados(self):
        self.agregar_animal("A-1")
        fecha_celo = date.today() - timedelta(days=5)

        respuesta = self.cliente.post("/celos", json={
            "arete": "A-1",
            "fecha_celo": fecha_celo.isoformat(),
        })
        self.assertEqual(respuesta.status_code, 201)

        celos = self.cliente.get("/celos").get_json()
        self.assertEqual(len(celos), 1)
        self.assertEqual(
            celos[0]["ventana_inicio"],
            (fecha_celo + timedelta(days=18)).isoformat()
        )
        self.assertEqual(
            celos[0]["proximo_celo"],
            (fecha_celo + timedelta(days=21)).isoformat()
        )
        self.assertEqual(
            celos[0]["ventana_fin"],
            (fecha_celo + timedelta(days=24)).isoformat()
        )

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

    def test_registrar_parto_rechaza_fecha_invalida_y_finaliza_gestacion(self):
        self.agregar_animal("A-1")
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
        })
        self.assertEqual(respuesta_invalida.status_code, 400)

        respuesta_parto = self.cliente.post("/partos", json={
            "arete": "A-1",
            "gestacion_id": gestacion["id"],
            "fecha_parto": date.today().isoformat(),
        })
        self.assertEqual(respuesta_parto.status_code, 201)
        self.assertEqual(len(self.cliente.get("/partos").get_json()), 1)
        self.assertEqual(self.cliente.get("/partos/proximos").get_json(), [])

    def test_parto_actualiza_cria_existente_con_raza_calificada(self):
        self.agregar_animal("MADRE")
        respuesta_cria = self.cliente.post("/animales", json={
            "arete": "CRIA-1",
            "raza": "Criolla",
            "sexo": "Hembra",
            "etapa": "Cría",
            "finca_id": 1,
        })
        self.assertEqual(respuesta_cria.status_code, 200)

        respuesta = self.cliente.post("/partos", json={
            "arete": "MADRE",
            "fecha_parto": date.today().isoformat(),
            "sexo_cria": "Hembra",
            "arete_cria": "CRIA-1",
        })

        self.assertEqual(respuesta.status_code, 201)
        cria = next(
            animal for animal in self.cliente.get("/animales").get_json()
            if animal["arete"] == "CRIA-1"
        )
        self.assertEqual(cria["raza"], "Criolla")
        self.assertEqual(cria["arete_madre"], "MADRE")
