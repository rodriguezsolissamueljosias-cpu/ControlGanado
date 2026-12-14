from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

import calendar
import hashlib
import json
import sqlite3
import os
import sys
from pathlib import Path
from datetime import date, timedelta

try:
    from .database import DB_PATH, conectar_base_datos, crear_base_datos
except ImportError:
    from database import DB_PATH, conectar_base_datos, crear_base_datos

app = Flask(__name__)
INTERVALO_PALPACION_MESES = 3
MESES_ANTES_PARTO_PARA_SECADO = 2
FRONTEND_DIR = (
    Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    / "frontend"
)


def _sumar_meses(fecha, meses):
    indice_mes = fecha.year * 12 + fecha.month - 1 + meses
    anio, indice_mes = divmod(indice_mes, 12)
    mes = indice_mes + 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def _meses_completos(fecha_inicio, fecha_fin):
    meses = (
        (fecha_fin.year - fecha_inicio.year) * 12
        + fecha_fin.month
        - fecha_inicio.month
    )
    if fecha_fin.day < fecha_inicio.day:
        meses -= 1
    return meses


def _id_alerta(alerta):
    identidad = [
        alerta["tipo"],
        alerta["arete"],
        alerta["finca_id"],
        alerta["fecha"],
    ]
    contenido = json.dumps(
        identidad,
        ensure_ascii=True,
        separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(contenido).hexdigest()


def _finca_id_consultada():
    valor = request.args.get("finca_id")
    if valor is None:
        return None
    if valor not in ("0", "1", "2"):
        return False
    return int(valor)


ALLOWED_FRONTEND_ORIGINS = tuple(
    origin.strip().rstrip("/")
    for origin in os.environ.get(
        "CONTROL_GANADO_ALLOWED_ORIGINS",
        "http://127.0.0.1:8080,http://localhost:8080"
    ).split(",")
    if origin.strip()
)

CORS(app, resources={
    r"/*": {
        "origins": ALLOWED_FRONTEND_ORIGINS
    }
})

app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024


@app.before_request
def validar_origen():
    origen = request.headers.get("Origin")
    origen_actual = request.host_url.rstrip("/")
    if (
        request.path != "/"
        and origen is not None
        and origen != origen_actual
        and origen not in ALLOWED_FRONTEND_ORIGINS
    ):
        return jsonify({
            "ok": False,
            "mensaje": "La solicitud debe provenir de una interfaz autorizada"
        }), 403


@app.before_request
def bloquear_escrituras_en_modo_consulta():
    if (
        os.environ.get("CONTROL_GANADO_SOLO_CONSULTA") == "1"
        and request.method not in ("GET", "HEAD", "OPTIONS")
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Esta aplicación está en modo de solo consulta"
        }), 403


@app.after_request
def agregar_encabezados_seguridad(respuesta):
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["X-Frame-Options"] = "DENY"
    respuesta.headers["Referrer-Policy"] = "no-referrer"
    respuesta.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )
    return respuesta

crear_base_datos()


@app.route("/")
def inicio():
    if (
        os.environ.get("VERCEL")
        or os.environ.get("CONTROL_GANADO_DESKTOP")
        or getattr(sys, "frozen", False)
    ):
        nombre_archivo = (
            "consulta.html"
            if os.environ.get("CONTROL_GANADO_SOLO_CONSULTA") == "1"
            else "index.html"
        )
        return send_from_directory(FRONTEND_DIR, nombre_archivo)
    return {
        "sistema": "Control Ganado",
        "estado": "funcionando"
    }


@app.route("/<path:archivo>")
def servir_interfaz(archivo):
    if (
        os.environ.get("VERCEL")
        or os.environ.get("CONTROL_GANADO_DESKTOP")
        or getattr(sys, "frozen", False)
    ):
        return send_from_directory(FRONTEND_DIR, archivo)
    return jsonify({
        "ok": False,
        "mensaje": "Recurso no encontrado"
    }), 404


# =========================
# ANIMALES
# =========================

@app.route("/animales", methods=["GET"])
def listar_animales():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)

    cursor = conexion.cursor()

    cursor.execute("""
        SELECT a.*,
            COALESCE(a.partos_anteriores, 0) + (
                SELECT COUNT(*) FROM partos p WHERE p.arete = a.arete
            ) AS partos
        FROM animales a
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY a.id DESC
    """, (finca_id, finca_id))

    animales = [
        dict(fila)
        for fila in cursor.fetchall()
    ]

    conexion.close()

    return jsonify(animales)


@app.route("/animales", methods=["POST"])
def crear_animal():
    conexion = None
    try:
        datos = request.get_json(silent=True)
        if not isinstance(datos, dict):
            return jsonify({
                "ok": False,
                "mensaje": "Envía los datos del animal en formato JSON"
            }), 400

        arete = datos.get("arete")
        if not isinstance(arete, str) or not arete.strip():
            return jsonify({
                "ok": False,
                "mensaje": "Ingrese el número de arete"
            }), 400

        etapa = datos.get("etapa", "Ganado")
        if etapa not in ("Cría", "Ganado"):
            return jsonify({
                "ok": False,
                "mensaje": "La etapa del animal no es válida"
            }), 400

        finca_id = datos.get("finca_id", 1)
        if (
            not isinstance(finca_id, int)
            or isinstance(finca_id, bool)
            or finca_id not in (0, 1, 2)
        ):
            return jsonify({
                "ok": False,
                "mensaje": "La finca del animal no es válida"
            }), 400

        partos_anteriores = datos.get("partos_anteriores", 0)
        if partos_anteriores == "" or partos_anteriores is None:
            partos_anteriores = 0
        if (
            not isinstance(partos_anteriores, int)
            or isinstance(partos_anteriores, bool)
            or partos_anteriores < 0
        ):
            return jsonify({
                "ok": False,
                "mensaje": "Los partos anteriores deben ser un número entero igual o mayor que cero"
            }), 400
        if partos_anteriores and datos.get("sexo") != "Hembra":
            return jsonify({
                "ok": False,
                "mensaje": "Solo se pueden registrar partos anteriores para hembras"
            }), 400

        ultima_fecha_parto = datos.get("ultima_fecha_parto", "")
        if ultima_fecha_parto in (None, ""):
            ultima_fecha_parto = ""
        else:
            try:
                ultima_fecha_parto = date.fromisoformat(str(ultima_fecha_parto)).isoformat()
            except (TypeError, ValueError):
                return jsonify({
                    "ok": False,
                    "mensaje": "La última fecha de parto no es válida"
                }), 400
            if datos.get("sexo") != "Hembra":
                return jsonify({
                    "ok": False,
                    "mensaje": "Solo se puede registrar la última fecha de parto para hembras"
                }), 400

        conexion = conectar_base_datos(DB_PATH)

        cursor = conexion.cursor()

        cursor.execute("""
        INSERT INTO animales (
            arete,
            raza,
            sexo,
            fecha_nacimiento,
            observaciones,
            estado,
            color,
            arete_madre,
            arete_padre,
            color_pelaje,
            etapa,
            finca_id,
            partos_anteriores,
            ultima_fecha_parto
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (

            arete.strip(),
            datos.get("raza", ""),
            datos.get("sexo", ""),
            datos.get("fecha_nacimiento", ""),
            datos.get("observaciones", ""),
            datos.get("estado", "Activo"),
            datos.get("color", ""),
            datos.get("arete_madre", ""),
            datos.get("arete_padre", ""),
            datos.get("color_pelaje", ""),
            etapa,
            finca_id,
            partos_anteriores,
            ultima_fecha_parto

        ))

        conexion.commit()

        return jsonify({
            "ok": True,
            "mensaje": "Animal guardado correctamente"
        })

    except sqlite3.IntegrityError:

        return jsonify({
            "ok": False,
            "mensaje": "Ese arete ya existe"
        }), 400

    except Exception:
        app.logger.exception("No se pudo guardar el animal")
        return jsonify({
            "ok": False,
            "mensaje": "No se pudo guardar el animal. Inténtalo de nuevo."
        }), 500
    finally:
        if conexion is not None:
            conexion.close()


@app.route("/animales/<arete>/finca", methods=["PATCH"])
def cambiar_finca_animal(arete):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({
            "ok": False,
            "mensaje": "Envía la finca de destino en formato JSON"
        }), 400
    finca_id = datos.get("finca_id")
    if (
        not isinstance(finca_id, int)
        or isinstance(finca_id, bool)
        or finca_id not in (0, 1, 2)
    ):
        return jsonify({
            "ok": False,
            "mensaje": "La finca de destino no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute(
        "UPDATE animales SET finca_id = ? WHERE arete = ?",
        (finca_id, arete)
    )
    actualizados = cursor.rowcount
    conexion.commit()
    conexion.close()
    if actualizados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Animal no encontrado"
        }), 404
    return jsonify({
        "ok": True,
        "mensaje": "Animal trasladado a la finca seleccionada"
    })


@app.route("/animales/<arete>/etapa", methods=["PATCH"])
def cambiar_etapa_animal(arete):
    datos = request.get_json(silent=True) or {}
    etapa = datos.get("etapa")
    if etapa not in ("Cría", "Ganado", "Vendido"):
        return jsonify({
            "ok": False,
            "mensaje": "La etapa debe ser Cría, Ganado o Vendido"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute(
        "UPDATE animales SET etapa = ? WHERE arete = ?",
        (etapa, arete)
    )
    actualizados = cursor.rowcount
    conexion.commit()
    conexion.close()
    if actualizados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Animal no encontrado"
        }), 404
    return jsonify({
        "ok": True,
        "mensaje": "Etapa del animal actualizada"
    })


@app.route("/animales/<arete>/cria", methods=["DELETE"])
def eliminar_cria(arete):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    animal = cursor.execute(
        "SELECT etapa FROM animales WHERE arete = ?",
        (arete,)
    ).fetchone()

    if animal is None:
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "Cría no encontrada"
        }), 404
    if animal[0] != "Cría":
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "Solo se pueden eliminar animales registrados como crías"
        }), 400

    cursor.execute("DELETE FROM animales WHERE arete = ?", (arete,))
    conexion.commit()
    conexion.close()
    return jsonify({
        "ok": True,
        "mensaje": "Cría eliminada; se conservaron sus registros históricos"
    })


@app.route("/animales/<arete>", methods=["DELETE"])
def eliminar_animal(arete):

    conexion = conectar_base_datos(DB_PATH)

    cursor = conexion.cursor()

    cursor.execute(
        """
        DELETE FROM animales
        WHERE arete = ?
        """,
        (arete,)
    )

    conexion.commit()

    conexion.close()

    return jsonify({
        "ok": True,
        "mensaje": "Animal eliminado"
    })


@app.route("/animales/<arete>", methods=["PUT"])
def actualizar_animal(arete):
    datos = request.get_json(silent=True) or {}

    ultima_fecha_parto = datos.get("ultima_fecha_parto")
    if ultima_fecha_parto:
        try:
            ultima_fecha_parto = date.fromisoformat(str(ultima_fecha_parto)).isoformat()
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "mensaje": "La última fecha de parto no es válida"
            }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute(
        """
        UPDATE animales
        SET raza = COALESCE(?, raza),
            sexo = COALESCE(?, sexo),
            fecha_nacimiento = COALESCE(?, fecha_nacimiento),
            ultima_fecha_parto = COALESCE(?, ultima_fecha_parto),
            observaciones = COALESCE(?, observaciones),
            estado = COALESCE(?, estado),
            color = COALESCE(?, color),
            color_pelaje = COALESCE(?, color_pelaje),
            arete_madre = COALESCE(?, arete_madre),
            arete_padre = COALESCE(?, arete_padre)
        WHERE arete = ?
        """,
        (
            datos.get("raza"),
            datos.get("sexo"),
            datos.get("fecha_nacimiento"),
            ultima_fecha_parto,
            datos.get("observaciones"),
            datos.get("estado"),
            datos.get("color"),
            datos.get("color_pelaje"),
            datos.get("arete_madre"),
            datos.get("arete_padre"),
            arete
        )
    )
    conexion.commit()
    actualizados = cursor.rowcount
    conexion.close()
    if actualizados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Animal no encontrado"
        }), 404
    return jsonify({
        "ok": True,
        "mensaje": "Animal actualizado"
    })


@app.route("/animales/<arete>/genealogia", methods=["GET"])
def obtener_genealogia(arete):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    animal = cursor.execute(
        "SELECT * FROM animales WHERE arete = ?",
        (arete,)
    ).fetchone()
    if animal is None:
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "Animal no encontrado"
        }), 404

    hijos = cursor.execute(
        "SELECT arete, sexo, fecha_nacimiento FROM animales WHERE arete_madre = ? ORDER BY fecha_nacimiento DESC",
        (arete,)
    ).fetchall()
    conexion.close()
    resultado = dict(animal)
    resultado["criaturas"] = [dict(fila) for fila in hijos]
    return jsonify(resultado)


# =========================
# GESTACIONES
# =========================

@app.route("/gestaciones", methods=["GET"])
def listar_gestaciones():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)

    cursor = conexion.cursor()
    cursor.execute("""
        SELECT g.*, a.raza
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY g.fecha_probable_parto ASC
    """, (finca_id, finca_id))

    gestaciones = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    hoy = date.today()
    for gestacion in gestaciones:
        gestacion["meses_gestacion"] = None
        if gestacion["estado"] == "Finalizada":
            continue
        try:
            fecha_monta = date.fromisoformat(gestacion["fecha_monta"])
        except (TypeError, ValueError):
            continue
        if fecha_monta <= hoy:
            gestacion["meses_gestacion"] = _meses_completos(fecha_monta, hoy)

    return jsonify(gestaciones)


@app.route("/gestaciones", methods=["POST"])
def registrar_gestacion():

    try:
        datos = request.get_json(silent=True) or {}

        arete = datos.get("arete")
        fecha_monta = datos.get("fecha_monta")

        if not arete or not fecha_monta:
            return jsonify({
                "ok": False,
                "mensaje": "Complete el animal y la fecha de monta"
            }), 400

        try:
            fecha_monta_obj = date.fromisoformat(fecha_monta)
        except ValueError:
            return jsonify({
                "ok": False,
                "mensaje": "La fecha de monta no es válida"
            }), 400

        fecha_probable = datos.get("fecha_probable_parto")
        if not fecha_probable:
            fecha_probable = (fecha_monta_obj + timedelta(days=283)).isoformat()
        else:
            try:
                date.fromisoformat(fecha_probable)
            except ValueError:
                return jsonify({
                    "ok": False,
                    "mensaje": "La fecha probable de parto no es válida"
                }), 400

        conexion = conectar_base_datos(DB_PATH)
        cursor = conexion.cursor()

        animal = cursor.execute(
            "SELECT etapa, sexo FROM animales WHERE arete = ?",
            (datos["arete"],)
        ).fetchone()

        if animal is None:
            conexion.close()
            return jsonify({
                "ok": False,
                "mensaje": "El animal seleccionado no existe"
            }), 400
        if animal[0] != "Ganado" or animal[1] != "Hembra":
            conexion.close()
            return jsonify({
                "ok": False,
                "mensaje": "Solo las hembras incorporadas al ganado pueden registrar gestaciones"
            }), 400

        cursor.execute("""
        INSERT INTO gestaciones (
            arete,
            fecha_monta,
            fecha_probable_parto,
            estado,
            observaciones
        )
        VALUES (?, ?, ?, ?, ?)
        """, (
            arete,
            fecha_monta,
            fecha_probable,
            datos.get("estado", "Activa"),
            datos.get("observaciones", "")
        ))

        conexion.commit()
        conexion.close()

        return jsonify({
            "ok": True,
            "mensaje": "Gestación registrada correctamente"
        }), 201

    except Exception as error:
        return jsonify({
            "ok": False,
            "mensaje": str(error)
        }), 500


@app.route("/gestaciones/<int:gestacion_id>", methods=["DELETE"])
def eliminar_gestacion(gestacion_id):

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()

    parto = cursor.execute(
        "SELECT 1 FROM partos WHERE gestacion_id = ? LIMIT 1",
        (gestacion_id,)
    ).fetchone()
    if parto is not None:
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "Esta gestación tiene un parto registrado. Elimine primero ese registro de parto."
        }), 409

    cursor.execute(
        "DELETE FROM gestaciones WHERE id = ?",
        (gestacion_id,)
    )

    conexion.commit()
    eliminados = cursor.rowcount
    conexion.close()

    if eliminados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Gestación no encontrada"
        }), 404

    return jsonify({
        "ok": True,
        "mensaje": "Gestación eliminada"
    })


# =========================
# PARTOS
# =========================

@app.route("/partos/proximos", methods=["GET"])
def listar_proximos_partos():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()

    cursor.execute("""
        SELECT
            g.id,
            g.arete,
            g.fecha_monta,
            g.fecha_probable_parto,
            g.estado,
            g.observaciones
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        WHERE g.estado != 'Finalizada'
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY g.fecha_probable_parto ASC
    """, (finca_id, finca_id))

    hoy = date.today()
    proximos = []
    for fila in cursor.fetchall():
        parto = dict(fila)
        parto["dias_restantes"] = (
            date.fromisoformat(parto["fecha_probable_parto"]) - hoy
        ).days
        proximos.append(parto)
    conexion.close()

    return jsonify(proximos)


@app.route("/partos", methods=["GET"])
def listar_partos():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()

    cursor.execute("""
        SELECT *
        FROM partos
        WHERE (CAST(? AS INTEGER) IS NULL OR EXISTS (
            SELECT 1
            FROM animales a
            WHERE a.arete = partos.arete
              AND a.finca_id = ?
        ))
        ORDER BY fecha_parto DESC
    """, (finca_id, finca_id))

    partos = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    return jsonify(partos)


@app.route("/partos", methods=["POST"])
def registrar_parto():
    conexion = None
    try:
        datos = request.get_json(silent=True) or {}
        arete = datos.get("arete")
        fecha_parto = datos.get("fecha_parto")

        if not arete or not fecha_parto:
            return jsonify({
                "ok": False,
                "mensaje": "Complete el animal y la fecha del parto"
            }), 400
        try:
            fecha_parto = date.fromisoformat(fecha_parto).isoformat()
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "mensaje": "La fecha del parto no es válida"
            }), 400

        conexion = conectar_base_datos(DB_PATH)
        cursor = conexion.cursor()

        animal = cursor.execute(
            "SELECT etapa, sexo, finca_id FROM animales WHERE arete = ?",
            (arete,)
        ).fetchone()

        if animal is None:
            return jsonify({
                "ok": False,
                "mensaje": "El animal seleccionado no existe"
            }), 400
        if animal[0] != "Ganado" or animal[1] != "Hembra":
            return jsonify({
                "ok": False,
                "mensaje": "Solo las hembras incorporadas al ganado pueden registrar partos"
            }), 400

        gestacion_id = datos.get("gestacion_id")
        if gestacion_id:
            gestacion = cursor.execute(
                "SELECT 1 FROM gestaciones WHERE id = ? AND arete = ?",
                (gestacion_id, arete)
            ).fetchone()

            if gestacion is None:
                return jsonify({
                    "ok": False,
                    "mensaje": "La gestación seleccionada no corresponde al animal"
                }), 400

        cursor.execute("""
        INSERT INTO partos (
            arete,
            gestacion_id,
            fecha_parto,
            sexo_cria,
            arete_cria,
            observaciones
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """, (
            arete,
            gestacion_id,
            fecha_parto,
            datos.get("sexo_cria", ""),
            datos.get("arete_cria", ""),
            datos.get("observaciones", "")
        ))

        cursor.execute(
            """
            UPDATE animales
            SET ultima_fecha_parto = ?
            WHERE arete = ?
              AND (ultima_fecha_parto IS NULL
                   OR ultima_fecha_parto = ''
                   OR ultima_fecha_parto < ?)
            """,
            (fecha_parto, arete, fecha_parto)
        )

        arete_cria = datos.get("arete_cria", "").strip()
        if arete_cria:
            cursor.execute(
                """
                INSERT INTO animales AS animal (
                    arete, raza, sexo, fecha_nacimiento,
                    observaciones, estado, color, arete_madre, arete_padre,
                    color_pelaje, etapa, finca_id
                )
                VALUES (?, ?, ?, ?, ?, 'Activo', 'blanco', ?, ?, ?, 'Cría', ?)
                ON CONFLICT(arete) DO UPDATE SET
                    raza = CASE
                        WHEN excluded.raza <> '' THEN excluded.raza
                        ELSE animal.raza
                    END,
                    sexo = CASE
                        WHEN excluded.sexo <> '' THEN excluded.sexo
                        ELSE animal.sexo
                    END,
                    fecha_nacimiento = CASE
                        WHEN excluded.fecha_nacimiento <> '' THEN excluded.fecha_nacimiento
                        ELSE animal.fecha_nacimiento
                    END,
                    arete_madre = excluded.arete_madre,
                    arete_padre = CASE
                        WHEN excluded.arete_padre <> '' THEN excluded.arete_padre
                        ELSE animal.arete_padre
                    END,
                    color_pelaje = CASE
                        WHEN excluded.color_pelaje <> '' THEN excluded.color_pelaje
                        ELSE animal.color_pelaje
                    END,
                    finca_id = excluded.finca_id
                """,
                (
                    arete_cria,
                    datos.get("raza_cria", ""),
                    datos.get("sexo_cria", ""),
                    fecha_parto,
                    "Cría registrada automáticamente",
                    arete,
                    (datos.get("arete_padre_cria") or "").strip(),
                    (datos.get("color_pelaje_cria") or "").strip(),
                    animal[2]
                )
            )

        if gestacion_id:
            cursor.execute(
                "UPDATE gestaciones SET estado = 'Finalizada' WHERE id = ?",
                (gestacion_id,)
            )

        conexion.commit()

        return jsonify({
            "ok": True,
            "mensaje": "Parto registrado correctamente"
        }), 201

    except Exception as error:
        if conexion is not None:
            conexion.rollback()
        return jsonify({
            "ok": False,
            "mensaje": str(error)
        }), 500
    finally:
        if conexion is not None:
            conexion.close()


@app.route("/partos/<int:parto_id>", methods=["DELETE"])
def eliminar_parto(parto_id):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    parto = cursor.execute(
        "SELECT arete FROM partos WHERE id = ?",
        (parto_id,)
    ).fetchone()
    arete = parto[0] if parto is not None else None
    cursor.execute("DELETE FROM partos WHERE id = ?", (parto_id,))
    eliminados = cursor.rowcount
    if eliminados and arete:
        cursor.execute(
            """
            UPDATE animales
            SET ultima_fecha_parto = (
                SELECT MAX(fecha_parto) FROM partos WHERE arete = ?
            )
            WHERE arete = ?
              AND EXISTS (
                  SELECT 1 FROM partos WHERE arete = ?
              )
            """,
            (arete, arete, arete)
        )
    conexion.commit()
    conexion.close()

    if eliminados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Registro de parto no encontrado"
        }), 404

    return jsonify({
        "ok": True,
        "mensaje": "Registro de parto eliminado. La cría, si fue creada, sigue en Mis Animales."
    })


# =========================
# CELOS Y ALERTAS
# =========================

@app.route("/celos", methods=["GET"])
def listar_celos():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute("""
        SELECT c.*, a.raza
        FROM celos c
        LEFT JOIN animales a ON a.arete = c.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY c.fecha_celo DESC
    """, (finca_id, finca_id))
    celos = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    hoy = date.today()
    for celo in celos:
        try:
            fecha = date.fromisoformat(celo["fecha_celo"])
        except ValueError:
            continue
        celo["proximo_celo"] = (fecha + timedelta(days=21)).isoformat()
        celo["ventana_inicio"] = (fecha + timedelta(days=18)).isoformat()
        celo["ventana_fin"] = (fecha + timedelta(days=24)).isoformat()
        celo["dias_restantes"] = (date.fromisoformat(celo["proximo_celo"]) - hoy).days

    return jsonify(celos)


@app.route("/celos", methods=["POST"])
def registrar_celo():
    datos = request.get_json(silent=True) or {}
    arete = datos.get("arete")
    fecha_celo = datos.get("fecha_celo")

    if not arete or not fecha_celo:
        return jsonify({
            "ok": False,
            "mensaje": "Complete el animal y la fecha del celo"
        }), 400

    try:
        date.fromisoformat(fecha_celo)
    except ValueError:
        return jsonify({
            "ok": False,
            "mensaje": "La fecha del celo no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    animal = cursor.execute(
        "SELECT etapa, sexo FROM animales WHERE arete = ?",
        (arete,)
    ).fetchone()
    if animal is None:
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "El animal seleccionado no existe"
        }), 400
    if animal[0] != "Ganado" or animal[1] != "Hembra":
        conexion.close()
        return jsonify({
            "ok": False,
            "mensaje": "Solo las hembras incorporadas al ganado pueden registrar celos"
        }), 400

    cursor.execute(
        """
        INSERT INTO celos (arete, fecha_celo, observaciones)
        VALUES (?, ?, ?)
        """,
        (arete, fecha_celo, datos.get("observaciones", ""))
    )
    conexion.commit()
    conexion.close()
    return jsonify({
        "ok": True,
        "mensaje": "Celo registrado correctamente"
    }), 201


@app.route("/celos/<int:celo_id>", methods=["DELETE"])
def eliminar_celo(celo_id):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute("DELETE FROM celos WHERE id = ?", (celo_id,))
    conexion.commit()
    eliminados = cursor.rowcount
    conexion.close()
    if eliminados == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Celo no encontrado"
        }), 404
    return jsonify({
        "ok": True,
        "mensaje": "Celo eliminado"
    })


@app.route("/palpaciones", methods=["GET"])
def listar_palpaciones():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    filas = conexion.execute("""
        SELECT p.*, a.sexo, a.etapa
        FROM palpaciones p
        JOIN animales a ON a.arete = p.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY p.fecha DESC, p.id DESC
    """, (finca_id, finca_id)).fetchall()
    conexion.close()
    return jsonify([dict(fila) for fila in filas])


@app.route("/palpaciones/<int:palpacion_id>", methods=["DELETE"])
def eliminar_palpacion(palpacion_id):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute(
        "DELETE FROM palpaciones WHERE id = ?",
        (palpacion_id,)
    )
    eliminadas = cursor.rowcount
    conexion.commit()
    conexion.close()
    if eliminadas == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Palpación no encontrada"
        }), 404
    return jsonify({
        "ok": True,
        "mensaje": "Palpación eliminada"
    })


@app.route("/palpaciones", methods=["POST"])
def registrar_palpacion():
    datos = request.get_json(silent=True) or {}
    arete = datos.get("arete")
    fecha_texto = datos.get("fecha")
    resultado = datos.get("resultado")
    observaciones = datos.get("observaciones", "")
    resultados_validos = {"Preñada", "Vacía", "No concluyente"}

    if (
        not isinstance(arete, str)
        or not arete.strip()
        or not isinstance(fecha_texto, str)
        or not fecha_texto
        or not isinstance(resultado, str)
        or resultado not in resultados_validos
        or not isinstance(observaciones, str)
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Complete la vaca, la fecha y un resultado válido"
        }), 400

    try:
        fecha = date.fromisoformat(fecha_texto)
    except (TypeError, ValueError):
        return jsonify({
            "ok": False,
            "mensaje": "La fecha de palpación no es válida"
        }), 400

    if fecha > date.today():
        return jsonify({
            "ok": False,
            "mensaje": "La fecha de palpación no puede ser futura"
        }), 400

    meses_gestacion = datos.get("meses_gestacion")
    if resultado == "Preñada" and (
        not isinstance(meses_gestacion, int)
        or isinstance(meses_gestacion, bool)
        or not 1 <= meses_gestacion <= 9
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Indique los meses de gestación (de 1 a 9)"
        }), 400

    arete = arete.strip()
    conexion = conectar_base_datos(DB_PATH)
    try:
        animal = conexion.execute(
            "SELECT sexo, etapa FROM animales WHERE arete = ?",
            (arete,)
        ).fetchone()
        if animal is None or animal[0] != "Hembra" or animal[1] != "Ganado":
            return jsonify({
                "ok": False,
                "mensaje": "Solo se pueden registrar palpaciones de vacas del ganado"
            }), 400

        conexion.execute("""
            INSERT INTO palpaciones (arete, fecha, resultado, observaciones)
            VALUES (?, ?, ?, ?)
        """, (
            arete,
            fecha.isoformat(),
            resultado,
            observaciones
        ))

        mensaje = "Palpación registrada correctamente"
        if resultado == "Preñada":
            fecha_monta = _sumar_meses(fecha, -meses_gestacion)
            fecha_probable_parto = fecha_monta + timedelta(days=283)
            nota_gestacion = (
                f"Confirmada por palpación del {fecha.isoformat()}; "
                f"edad estimada: {meses_gestacion} "
                f"{'mes' if meses_gestacion == 1 else 'meses'}."
            )
            if observaciones.strip():
                nota_gestacion += f"\n{observaciones.strip()}"

            gestacion_existente = conexion.execute("""
                SELECT id, observaciones
                FROM gestaciones
                WHERE arete = ? AND estado != 'Finalizada'
                ORDER BY id DESC
                LIMIT 1
            """, (arete,)).fetchone()
            if gestacion_existente:
                observaciones_anteriores = gestacion_existente[1]
                if (
                    isinstance(observaciones_anteriores, str)
                    and observaciones_anteriores.strip()
                ):
                    nota_gestacion = (
                        f"{observaciones_anteriores.strip()}\n{nota_gestacion}"
                    )
                conexion.execute("""
                    UPDATE gestaciones
                    SET fecha_monta = ?,
                        fecha_probable_parto = ?,
                        estado = 'Confirmada',
                        observaciones = ?
                    WHERE id = ?
                """, (
                    fecha_monta.isoformat(),
                    fecha_probable_parto.isoformat(),
                    nota_gestacion,
                    gestacion_existente[0]
                ))
                mensaje = (
                    "Palpación registrada y gestación existente actualizada"
                )
            else:
                conexion.execute("""
                    INSERT INTO gestaciones (
                        arete,
                        fecha_monta,
                        fecha_probable_parto,
                        estado,
                        observaciones
                    )
                    VALUES (?, ?, ?, 'Confirmada', ?)
                """, (
                    arete,
                    fecha_monta.isoformat(),
                    fecha_probable_parto.isoformat(),
                    nota_gestacion
                ))
                mensaje = "Palpación registrada y gestación confirmada"

        conexion.commit()
    finally:
        conexion.close()

    return jsonify({
        "ok": True,
        "mensaje": mensaje
    }), 201


@app.route("/alertas", methods=["GET"])
def listar_alertas():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    return jsonify(_generar_alertas(finca_id))


def _generar_alertas(finca_id):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    hoy = date.today()
    alertas = []

    cursor.execute("""
        SELECT c.arete, c.fecha_celo, a.finca_id
        FROM celos c
        LEFT JOIN animales a ON a.arete = c.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY fecha_celo DESC
    """, (finca_id, finca_id))
    ultimo_celo_por_animal = {}
    for fila in cursor.fetchall():
        if fila["arete"] not in ultimo_celo_por_animal:
            ultimo_celo_por_animal[fila["arete"]] = (
                fila["fecha_celo"],
                fila["finca_id"]
            )

    for arete, (fecha_texto, finca_id_animal) in ultimo_celo_por_animal.items():
        try:
            fecha = date.fromisoformat(fecha_texto)
            inicio = fecha + timedelta(days=18)
            fin = fecha + timedelta(days=24)
            objetivo = fecha + timedelta(days=21)
        except ValueError:
            continue

        if hoy <= fin:
            dias = (objetivo - hoy).days
            alertas.append({
                "tipo": "celo",
                "arete": arete,
                "finca_id": finca_id_animal,
                "fecha": objetivo.isoformat(),
                "dias": dias,
                "mensaje": "Celo probable" if dias >= 0 else "Celo vencido"
            })

    cursor.execute("""
        SELECT a.arete, a.ultima_fecha_parto, a.finca_id
        FROM animales a
        WHERE a.sexo = 'Hembra'
          AND a.etapa = 'Ganado'
          AND COALESCE(a.ultima_fecha_parto, '') != ''
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        arete = fila["arete"]
        try:
            fecha_parto = date.fromisoformat(fila["ultima_fecha_parto"])
        except (TypeError, ValueError):
            continue

        inicio_celo = fecha_parto + timedelta(days=18)
        fin_celo = fecha_parto + timedelta(days=22)
        if inicio_celo <= hoy <= fin_celo:
            existe_celo_reciente = False
            if arete in ultimo_celo_por_animal:
                try:
                    fecha_celo = date.fromisoformat(
                        ultimo_celo_por_animal[arete][0]
                    )
                    existe_celo_reciente = fecha_celo >= fecha_parto
                except (TypeError, ValueError):
                    pass

            if not existe_celo_reciente:
                fecha_objetivo = fecha_parto + timedelta(days=21)
                dias = (fecha_objetivo - hoy).days
                alertas.append({
                    "tipo": "celo",
                    "arete": arete,
                    "finca_id": fila["finca_id"],
                    "fecha": fecha_objetivo.isoformat(),
                    "dias": dias,
                    "mensaje": (
                        "Debe entrar o está en celo "
                        f"después del parto del {fecha_parto.isoformat()}"
                    )
                })

    cursor.execute("""
        SELECT a.arete, a.fecha_nacimiento, a.finca_id
        FROM animales a
        WHERE a.sexo = 'Hembra'
          AND a.etapa != 'Vendido'
          AND COALESCE(a.fecha_nacimiento, '') != ''
          AND NOT EXISTS (
              SELECT 1 FROM celos c WHERE c.arete = a.arete
          )
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        try:
            fecha_nacimiento = date.fromisoformat(fila["fecha_nacimiento"])
        except (TypeError, ValueError):
            continue
        fecha_objetivo = _sumar_meses(fecha_nacimiento, 18)
        dias = (fecha_objetivo - hoy).days
        if dias <= 0:
            ubicacion = {
                0: "Ganado suelto",
                1: "Finca 1",
                2: "Finca 2",
            }.get(fila["finca_id"], "ubicación desconocida")
            alertas.append({
                "tipo": "primer_celo",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha": fecha_objetivo.isoformat(),
                "dias": dias,
                "mensaje": (
                    f"La novilla {fila['arete']} cumplió 18 meses el "
                    f"{fecha_objetivo.strftime('%d/%m/%Y')}; "
                    f"está registrada en {ubicacion}. "
                    "Vigilar el inicio del celo."
                )
            })

    cursor.execute("""
        SELECT g.arete, g.fecha_probable_parto, g.estado, a.finca_id
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        WHERE g.estado != 'Finalizada'
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        try:
            fecha = date.fromisoformat(fila["fecha_probable_parto"])
        except ValueError:
            continue

        fecha_secado = _sumar_meses(
            fecha,
            -MESES_ANTES_PARTO_PARA_SECADO
        )
        dias_para_secado = (fecha_secado - hoy).days
        if fecha_secado <= hoy < fecha:
            alertas.append({
                "tipo": "secado",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha": fecha_secado.isoformat(),
                "dias": dias_para_secado,
                "mensaje": (
                    "Cumple 7 meses: iniciar el secado y preparar la vaca "
                    f"para el parto previsto el {fecha.isoformat()}"
                    if dias_para_secado == 0
                    else "Secado pendiente; preparar la vaca para el parto "
                    f"previsto el {fecha.isoformat()}"
                )
            })

        dias = (fecha - hoy).days
        if dias <= 30:
            alertas.append({
                "tipo": "parto",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha": fila["fecha_probable_parto"],
                "dias": dias,
                "mensaje": "Parto próximo" if dias >= 0 else "Parto atrasado"
            })

    cursor.execute("""
        SELECT a.arete, a.finca_id, MAX(p.fecha) AS ultima_palpacion
        FROM animales a
        LEFT JOIN palpaciones p ON p.arete = a.arete
        WHERE a.sexo = 'Hembra' AND a.etapa = 'Ganado'
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        GROUP BY a.arete, a.finca_id
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        fecha_texto = fila["ultima_palpacion"]
        if not fecha_texto:
            alertas.append({
                "tipo": "palpacion",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha": "",
                "dias": 0,
                "dias_transcurridos": None,
                "mensaje": "Sin palpación registrada"
            })
            continue

        try:
            fecha = date.fromisoformat(fecha_texto)
        except ValueError:
            continue

        dias_transcurridos = (hoy - fecha).days
        fecha_siguiente = _sumar_meses(
            fecha,
            INTERVALO_PALPACION_MESES
        )
        dias_hasta_siguiente = (fecha_siguiente - hoy).days
        if dias_hasta_siguiente <= 0:
            alertas.append({
                "tipo": "palpacion",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha": fecha.isoformat(),
                "dias": dias_hasta_siguiente,
                "dias_transcurridos": dias_transcurridos,
                "mensaje": "Palpación pendiente"
            })

    alertas.sort(key=lambda item: (item["dias"], item["arete"]))
    for alerta in alertas:
        alerta["id"] = _id_alerta(alerta)

    cursor.execute("SELECT id FROM alertas_descartadas")
    descartadas = {fila["id"] for fila in cursor.fetchall()}
    conexion.close()
    return [alerta for alerta in alertas if alerta["id"] not in descartadas]


@app.route("/alertas/descartar", methods=["POST"])
def descartar_alertas():
    datos = request.get_json(silent=True)
    ids = datos.get("ids") if isinstance(datos, dict) else None
    if (
        not isinstance(ids, list)
        or len(ids) > 2000
        or any(
            not isinstance(alerta_id, str)
            or len(alerta_id) != 64
            or any(
                caracter not in "0123456789abcdef"
                for caracter in alerta_id
            )
            for alerta_id in ids
        )
    ):
        return jsonify({
            "ok": False,
            "mensaje": "La lista de notificaciones no es válida"
        }), 400

    ids = set(ids)
    ids_activas = {
        alerta["id"] for alerta in _generar_alertas(None)
    }
    if not ids.issubset(ids_activas):
        return jsonify({
            "ok": False,
            "mensaje": "La lista contiene notificaciones que ya no están activas"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    fecha_descartada = date.today().isoformat()
    for alerta_id in ids:
        cursor.execute("""
            INSERT INTO alertas_descartadas (id, fecha_descartada)
            VALUES (?, ?)
            ON CONFLICT (id) DO NOTHING
        """, (alerta_id, fecha_descartada))
    conexion.commit()
    conexion.close()
    return jsonify({
        "ok": True,
        "cantidad": len(ids)
    })


# =========================
# VACUNAS
# =========================

@app.route("/vacunas", methods=["GET"])
def listar_vacunas():
    finca_id = _finca_id_consultada()
    if finca_id is False:
        return jsonify({
            "ok": False,
            "mensaje": "La finca solicitada no es válida"
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute("""
        SELECT v.*
        FROM vacunas v
        LEFT JOIN animales a ON a.arete = v.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY v.fecha_aplicacion DESC
    """, (finca_id, finca_id))
    vacunas = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()
    return jsonify(vacunas)


@app.route("/vacunas", methods=["POST"])
def registrar_vacuna():
    try:
        datos = request.get_json(silent=True) or {}
        arete = datos.get("arete")
        vacuna = datos.get("vacuna")
        fecha = datos.get("fecha_aplicacion")

        if not arete or not vacuna or not fecha:
            return jsonify({
                "ok": False,
                "mensaje": "Complete el animal, la vacuna y la fecha"
            }), 400

        conexion = conectar_base_datos(DB_PATH)
        cursor = conexion.cursor()
        animal = cursor.execute(
            "SELECT etapa FROM animales WHERE arete = ?",
            (arete,)
        ).fetchone()

        if animal is None:
            conexion.close()
            return jsonify({
                "ok": False,
                "mensaje": "El animal seleccionado no existe"
            }), 400
        if animal[0] == "Vendido":
            conexion.close()
            return jsonify({
                "ok": False,
                "mensaje": "No se puede vacunar un animal marcado como vendido"
            }), 400

        cursor.execute("""
            INSERT INTO vacunas (
                arete, vacuna, fecha_aplicacion,
                proxima_dosis, dosis, observaciones
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            arete,
            vacuna,
            fecha,
            datos.get("proxima_dosis", ""),
            datos.get("dosis", ""),
            datos.get("observaciones", "")
        ))

        conexion.commit()
        conexion.close()
        return jsonify({
            "ok": True,
            "mensaje": "Vacuna registrada correctamente"
        }), 201

    except Exception as error:
        return jsonify({
            "ok": False,
            "mensaje": str(error)
        }), 500


@app.route("/vacunas/<int:vacuna_id>", methods=["DELETE"])
def eliminar_vacuna(vacuna_id):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute("DELETE FROM vacunas WHERE id = ?", (vacuna_id,))
    eliminadas = cursor.rowcount
    conexion.commit()
    conexion.close()

    if eliminadas == 0:
        return jsonify({
            "ok": False,
            "mensaje": "Vacuna no encontrada"
        }), 404

    return jsonify({
        "ok": True,
        "mensaje": "Vacuna eliminada"
    })


if __name__ == "__main__":

    app.run(
        debug=False,
        host=os.environ.get("CONTROL_GANADO_BIND_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000"))
    )