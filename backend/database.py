import sqlite3
import os
import sys
from pathlib import Path

DB_PATH = os.environ.get("CONTROL_GANADO_DATABASE_PATH")
if DB_PATH is None:
    if os.environ.get("VERCEL"):
        DB_PATH = "/tmp/control_ganado.db"
    elif getattr(sys, "frozen", False):
        DB_PATH = str(
            Path(sys.executable).resolve().parent
            / "database"
            / "control_ganado.db"
        )
    else:
        DB_PATH = str(
            Path(__file__).resolve().parent.parent
            / "database"
            / "control_ganado.db"
        )


def crear_base_datos():

    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(DB_PATH)

    cursor = conexion.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS animales (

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

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS gestaciones (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        arete TEXT NOT NULL,

        fecha_monta TEXT NOT NULL,

        fecha_probable_parto TEXT NOT NULL,

        estado TEXT NOT NULL DEFAULT 'Activa',

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete)

    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS partos (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        arete TEXT NOT NULL,

        gestacion_id INTEGER,

        fecha_parto TEXT NOT NULL,

        sexo_cria TEXT,

        arete_cria TEXT,

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete),

        FOREIGN KEY (gestacion_id) REFERENCES gestaciones (id)

    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS vacunas (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        arete TEXT NOT NULL,

        vacuna TEXT NOT NULL,

        fecha_aplicacion TEXT NOT NULL,

        proxima_dosis TEXT,

        dosis TEXT,

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete)

    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS celos (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        arete TEXT NOT NULL,

        fecha_celo TEXT NOT NULL,

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete)

    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS palpaciones (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        arete TEXT NOT NULL,

        fecha TEXT NOT NULL,

        resultado TEXT NOT NULL,

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete)

    )
    """)

    for columna, tipo in (
        ("arete_madre", "TEXT"),
        ("arete_padre", "TEXT"),
        ("color_pelaje", "TEXT"),
    ):
        existe = cursor.execute(
            "SELECT 1 FROM pragma_table_info('animales') WHERE name = ?",
            (columna,)
        ).fetchone()
        if existe is None:
            cursor.execute(
                f"ALTER TABLE animales ADD COLUMN {columna} {tipo}"
            )

    existe_etapa = cursor.execute(
        "SELECT 1 FROM pragma_table_info('animales') WHERE name = 'etapa'"
    ).fetchone()
    if existe_etapa is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN etapa TEXT NOT NULL DEFAULT 'Ganado'"
        )
        cursor.execute("""
            UPDATE animales
            SET etapa = 'Cría'
            WHERE COALESCE(TRIM(arete_madre), '') <> ''
               OR COALESCE(TRIM(arete_padre), '') <> ''
        """)
        cursor.execute("""
            UPDATE animales
            SET etapa = 'Ganado'
            WHERE arete IN (
                SELECT arete FROM gestaciones
                UNION
                SELECT arete FROM partos
            )
        """)

    conexion.commit()

    conexion.close()


if __name__ == "__main__":

    crear_base_datos()

    print(
        "Base de datos creada correctamente"
    )