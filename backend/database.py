import sqlite3
import os
import sys
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL")
USAR_POSTGRES = bool(DATABASE_URL)

DB_PATH = os.environ.get("CONTROL_GANADO_DATABASE_PATH")
if DB_PATH is None:
    if os.environ.get("VERCEL") and not DATABASE_URL:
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


class _FilaPostgres(dict):
    def __init__(self, columnas, valores):
        super().__init__(zip(columnas, valores))
        self._valores = valores

    def __getitem__(self, clave):
        if isinstance(clave, int):
            return self._valores[clave]
        return super().__getitem__(clave)


def _crear_fabrica_filas_postgres(cursor):
    def crear_fila(valores):
        columnas = [columna.name for columna in cursor.description]
        return _FilaPostgres(columnas, valores)

    return crear_fila


class _CursorPostgres:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, consulta, parametros=()):
        consulta = consulta.replace("?", "%s")
        try:
            if parametros:
                self._cursor.execute(consulta, parametros)
            else:
                self._cursor.execute(consulta)
        except Exception as error:
            if getattr(error, "sqlstate", None) == "23505":
                raise sqlite3.IntegrityError(str(error)) from error
            raise
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _ConexionPostgres:
    def __init__(self, conexion):
        self._conexion = conexion

    def cursor(self):
        return _CursorPostgres(self._conexion.cursor())

    def execute(self, consulta, parametros=()):
        return self.cursor().execute(consulta, parametros)

    def commit(self):
        self._conexion.commit()

    def rollback(self):
        self._conexion.rollback()

    def close(self):
        self._conexion.close()


def conectar_base_datos(ruta=DB_PATH):
    if DATABASE_URL:
        import psycopg

        return _ConexionPostgres(psycopg.connect(
            DATABASE_URL,
            row_factory=_crear_fabrica_filas_postgres
        ))

    conexion = sqlite3.connect(ruta)
    conexion.row_factory = sqlite3.Row
    return conexion


def crear_base_datos():
    if os.environ.get("VERCEL") and not DATABASE_URL:
        raise RuntimeError(
            "Configure DATABASE_URL con la conexión PostgreSQL de Neon. "
            "No se usará la base temporal de /tmp."
        )
    if DATABASE_URL:
        _crear_base_postgres()
        return

    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    _crear_base_sqlite()


def _crear_base_sqlite():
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

        etapa TEXT NOT NULL DEFAULT 'Ganado',

        finca_id INTEGER NOT NULL DEFAULT 1,

        partos_anteriores INTEGER NOT NULL DEFAULT 0,

        partos_anteriores_hasta_id INTEGER NOT NULL DEFAULT 0,

        ultima_fecha_parto TEXT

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

        arete_padre_cria TEXT,

        resultado_cria TEXT NOT NULL DEFAULT 'Pendiente',

        observaciones TEXT,

        FOREIGN KEY (arete) REFERENCES animales (arete),

        FOREIGN KEY (gestacion_id) REFERENCES gestaciones (id)

    )
    """)

    existe_arete_padre_cria = cursor.execute(
        "SELECT 1 FROM pragma_table_info('partos') "
        "WHERE name = 'arete_padre_cria'"
    ).fetchone()
    if existe_arete_padre_cria is None:
        cursor.execute(
            "ALTER TABLE partos ADD COLUMN arete_padre_cria TEXT"
        )

    existe_resultado_cria = cursor.execute(
        "SELECT 1 FROM pragma_table_info('partos') "
        "WHERE name = 'resultado_cria'"
    ).fetchone()
    if existe_resultado_cria is None:
        cursor.execute(
            "ALTER TABLE partos "
            "ADD COLUMN resultado_cria TEXT NOT NULL DEFAULT 'Pendiente'"
        )
    cursor.execute("""
        UPDATE partos
        SET resultado_cria = 'Vivo'
        WHERE COALESCE(TRIM(arete_cria), '') != ''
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

    cursor.execute("DROP TABLE IF EXISTS celos")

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

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alertas_descartadas (
        id TEXT PRIMARY KEY,
        fecha_descartada TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS configuracion_notificaciones (
        id INTEGER PRIMARY KEY,
        numero_telefono TEXT NOT NULL,
        telegram_chat_ids TEXT NOT NULL DEFAULT '',
        canal TEXT NOT NULL,
        habilitadas INTEGER NOT NULL,
        fecha_actualizada TEXT NOT NULL
    )
    """)
    existe_chat_ids = cursor.execute("""
        SELECT 1
        FROM pragma_table_info('configuracion_notificaciones')
        WHERE name = ?
    """, ("telegram_chat_ids",)).fetchone()
    if existe_chat_ids is None:
        cursor.execute("""
            ALTER TABLE configuracion_notificaciones
            ADD COLUMN telegram_chat_ids TEXT NOT NULL DEFAULT ''
        """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notificaciones_push (
            endpoint TEXT PRIMARY KEY,
            suscripcion_json TEXT NOT NULL,
            fecha_creada TEXT NOT NULL
        )
    """)
    cursor.execute("""
        UPDATE configuracion_notificaciones
        SET canal = 'push', habilitadas = 0
        WHERE canal = 'telegram'
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alertas_externas_enviadas (
        alerta_id TEXT NOT NULL,
        canal TEXT NOT NULL,
        fecha_enviada TEXT NOT NULL,
        sid_mensaje TEXT NOT NULL,
        PRIMARY KEY (alerta_id, canal)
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

    existe_finca = cursor.execute(
        "SELECT 1 FROM pragma_table_info('animales') WHERE name = 'finca_id'"
    ).fetchone()
    if existe_finca is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN finca_id INTEGER NOT NULL DEFAULT 1"
        )

    existe_partos_anteriores = cursor.execute(
        "SELECT 1 FROM pragma_table_info('animales') "
        "WHERE name = 'partos_anteriores'"
    ).fetchone()
    if existe_partos_anteriores is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN "
            "partos_anteriores INTEGER NOT NULL DEFAULT 0"
        )

    existe_partos_anteriores_hasta_id = cursor.execute(
        "SELECT 1 FROM pragma_table_info('animales') "
        "WHERE name = 'partos_anteriores_hasta_id'"
    ).fetchone()
    if existe_partos_anteriores_hasta_id is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN "
            "partos_anteriores_hasta_id INTEGER NOT NULL DEFAULT 0"
        )

    existe_ultima_fecha_parto = cursor.execute(
        "SELECT 1 FROM pragma_table_info('animales') "
        "WHERE name = 'ultima_fecha_parto'"
    ).fetchone()
    if existe_ultima_fecha_parto is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN ultima_fecha_parto TEXT"
        )

    cursor.execute("""
        UPDATE animales
        SET ultima_fecha_parto = (
            SELECT MAX(p.fecha_parto)
            FROM partos p
            WHERE p.arete = animales.arete
        )
        WHERE EXISTS (
            SELECT 1 FROM partos p WHERE p.arete = animales.arete
        )
          AND COALESCE(TRIM(ultima_fecha_parto), '') = ''
    """)

    conexion.commit()

    conexion.close()


def _crear_base_postgres():
    conexion = conectar_base_datos()
    cursor = conexion.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS animales (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT UNIQUE NOT NULL,
            raza TEXT,
            sexo TEXT,
            fecha_nacimiento TEXT,
            observaciones TEXT,
            estado TEXT,
            color TEXT,
            etapa TEXT NOT NULL DEFAULT 'Ganado',
            finca_id INTEGER NOT NULL DEFAULT 1,
            partos_anteriores INTEGER NOT NULL DEFAULT 0,
            partos_anteriores_hasta_id INTEGER NOT NULL DEFAULT 0,
            ultima_fecha_parto TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gestaciones (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT NOT NULL,
            fecha_monta TEXT NOT NULL,
            fecha_probable_parto TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'Activa',
            observaciones TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS partos (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT NOT NULL,
            gestacion_id INTEGER,
            fecha_parto TEXT NOT NULL,
            sexo_cria TEXT,
            arete_cria TEXT,
            arete_padre_cria TEXT,
            resultado_cria TEXT NOT NULL DEFAULT 'Pendiente',
            observaciones TEXT
        )
    """)
    existe_arete_padre_cria = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'partos'
          AND column_name = 'arete_padre_cria'
    """).fetchone()
    if existe_arete_padre_cria is None:
        cursor.execute(
            "ALTER TABLE partos ADD COLUMN arete_padre_cria TEXT"
        )
    existe_resultado_cria = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'partos'
          AND column_name = 'resultado_cria'
    """).fetchone()
    if existe_resultado_cria is None:
        cursor.execute(
            "ALTER TABLE partos "
            "ADD COLUMN resultado_cria TEXT NOT NULL DEFAULT 'Pendiente'"
        )
    cursor.execute("""
        UPDATE partos
        SET resultado_cria = 'Vivo'
        WHERE COALESCE(TRIM(arete_cria), '') != ''
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vacunas (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT NOT NULL,
            vacuna TEXT NOT NULL,
            fecha_aplicacion TEXT NOT NULL,
            proxima_dosis TEXT,
            dosis TEXT,
            observaciones TEXT
        )
    """)
    cursor.execute("DROP TABLE IF EXISTS celos")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS palpaciones (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT NOT NULL,
            fecha TEXT NOT NULL,
            resultado TEXT NOT NULL,
            observaciones TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS alertas_descartadas (
            id TEXT PRIMARY KEY,
            fecha_descartada TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS configuracion_notificaciones (
            id INTEGER PRIMARY KEY,
            numero_telefono TEXT NOT NULL,
            telegram_chat_ids TEXT NOT NULL DEFAULT '',
            canal TEXT NOT NULL,
            habilitadas INTEGER NOT NULL,
            fecha_actualizada TEXT NOT NULL
        )
    """)
    existe_chat_ids = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_name = 'configuracion_notificaciones'
          AND column_name = 'telegram_chat_ids'
    """).fetchone()
    if existe_chat_ids is None:
        cursor.execute("""
            ALTER TABLE configuracion_notificaciones
            ADD COLUMN telegram_chat_ids TEXT NOT NULL DEFAULT ''
        """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notificaciones_push (
            endpoint TEXT PRIMARY KEY,
            suscripcion_json TEXT NOT NULL,
            fecha_creada TEXT NOT NULL
        )
    """)
    cursor.execute("""
        UPDATE configuracion_notificaciones
        SET canal = 'push', habilitadas = 0
        WHERE canal = 'telegram'
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS alertas_externas_enviadas (
            alerta_id TEXT NOT NULL,
            canal TEXT NOT NULL,
            fecha_enviada TEXT NOT NULL,
            sid_mensaje TEXT NOT NULL,
            PRIMARY KEY (alerta_id, canal)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS produccion_leche (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            arete TEXT,
            fecha TEXT,
            litros REAL
        )
    """)

    for columna in ("arete_madre", "arete_padre", "color_pelaje"):
        existe = cursor.execute("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'animales'
              AND column_name = ?
        """, (columna,)).fetchone()
        if existe is None:
            cursor.execute(
                f"ALTER TABLE animales ADD COLUMN {columna} TEXT"
            )

    existe_etapa = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'animales'
          AND column_name = 'etapa'
    """).fetchone()
    if existe_etapa is None:
        cursor.execute(
            "ALTER TABLE animales "
            "ADD COLUMN etapa TEXT NOT NULL DEFAULT 'Ganado'"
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

    existe_finca = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'animales'
          AND column_name = 'finca_id'
    """).fetchone()
    if existe_finca is None:
        cursor.execute(
            "ALTER TABLE animales "
            "ADD COLUMN finca_id INTEGER NOT NULL DEFAULT 1"
        )

    existe_partos_anteriores = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'animales'
          AND column_name = 'partos_anteriores'
    """).fetchone()
    if existe_partos_anteriores is None:
        cursor.execute(
            "ALTER TABLE animales "
            "ADD COLUMN partos_anteriores INTEGER NOT NULL DEFAULT 0"
        )

    existe_partos_anteriores_hasta_id = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'animales'
          AND column_name = 'partos_anteriores_hasta_id'
    """).fetchone()
    if existe_partos_anteriores_hasta_id is None:
        cursor.execute(
            "ALTER TABLE animales "
            "ADD COLUMN partos_anteriores_hasta_id INTEGER NOT NULL DEFAULT 0"
        )

    existe_ultima_fecha_parto = cursor.execute("""
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'animales'
          AND column_name = 'ultima_fecha_parto'
    """).fetchone()
    if existe_ultima_fecha_parto is None:
        cursor.execute(
            "ALTER TABLE animales ADD COLUMN ultima_fecha_parto TEXT"
        )

    cursor.execute("""
        UPDATE animales
        SET ultima_fecha_parto = (
            SELECT MAX(p.fecha_parto)
            FROM partos p
            WHERE p.arete = animales.arete
        )
        WHERE EXISTS (
            SELECT 1 FROM partos p WHERE p.arete = animales.arete
        )
          AND COALESCE(TRIM(ultima_fecha_parto), '') = ''
    """)

    conexion.commit()
    conexion.close()


if __name__ == "__main__":

    crear_base_datos()

    print(
        "Base de datos creada correctamente"
    )