import unittest

from backend.database import _crear_fabrica_filas_postgres


class CursorFalso:
    description = None


class ColumnaFalsa:
    def __init__(self, name):
        self.name = name


class FabricaFilasPostgresTests(unittest.TestCase):
    def test_crea_filas_despues_de_que_la_consulta_define_columnas(self):
        cursor = CursorFalso()
        crear_fila = _crear_fabrica_filas_postgres(cursor)
        cursor.description = [
            ColumnaFalsa("id"),
            ColumnaFalsa("arete"),
        ]

        fila = crear_fila((7, "A-7"))

        self.assertEqual(fila["arete"], "A-7")
        self.assertEqual(fila[0], 7)
        self.assertEqual(dict(fila), {"id": 7, "arete": "A-7"})


if __name__ == "__main__":
    unittest.main()
