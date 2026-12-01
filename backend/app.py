from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

import sqlite3
import os
from pathlib import Path
from datetime import date, timedelta

try:
    from .database import DB_PATH, crear_base_datos
except ImportError:
    from database import DB_PATH, crear_base_datos

app = Flask(__name__)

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
    if os.environ.get("VERCEL"):
        directorio_frontend = Path(__file__).resolve().parent.parent / "frontend"
        return send_from_directory(directorio_frontend, "index.html")
    return {
        "sistema": "Control Ganado",
        "estado": "funcionando"
    }


# =========================
# ANIMALES
# =========================

@app.route("/animales", methods=["GET"])
def listar_animales():

    conexion = sqlite3.connect(DB_PATH)

    conexion.row_factory = sqlite3.Row

    cursor = conexion.cursor()

    cursor.execute("""
        SELECT *
        FROM animales
        ORDER BY id DESC
    """)

    animales = [
        dict(fila)
        for fila in cursor.fetchall()
    ]

    conexion.close()

    return jsonify(animales)


@app.route("/animales", methods=["POST"])
def crear_animal():

    try:

        datos = request.json
        etapa = datos.get("etapa", "Ganado")
        if etapa not in ("Cría", "Ganado"):
            return jsonify({
                "ok": False,
                "mensaje": "La etapa del animal no es válida"
            }), 400

        conexion = sqlite3.connect(DB_PATH)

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
            etapa
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (

            datos["arete"],
            datos["raza"],
            datos["sexo"],
            datos["fecha_nacimiento"],
            datos["observaciones"],
            datos["estado"],
            datos["color"],
            datos.get("arete_madre", ""),
            datos.get("arete_padre", ""),
            datos.get("color_pelaje", ""),
            etapa

        ))

        conexion.commit()

        conexion.close()

        return jsonify({
            "ok": True,
            "mensaje": "Animal guardado correctamente"
        })

    except sqlite3.IntegrityError:

        return jsonify({
            "ok": False,
            "mensaje": "Ese arete ya existe"
        }), 400

    except Exception as error:

        return jsonify({
            "ok": False,
            "mensaje": str(error)
        }), 500


@app.route("/animales/<arete>/etapa", methods=["PATCH"])
def cambiar_etapa_animal(arete):
    datos = request.get_json(silent=True) or {}
    etapa = datos.get("etapa")
    if etapa not in ("Cría", "Ganado", "Vendido"):
        return jsonify({
            "ok": False,
            "mensaje": "La etapa debe ser Cría, Ganado o Vendido"
        }), 400

    conexion = sqlite3.connect(DB_PATH)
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
    conexion = sqlite3.connect(DB_PATH)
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

    conexion = sqlite3.connect(DB_PATH)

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
    conexion = sqlite3.connect(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute(
        """
        UPDATE animales
        SET raza = COALESCE(?, raza),
            sexo = COALESCE(?, sexo),
            fecha_nacimiento = COALESCE(?, fecha_nacimiento),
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
    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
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

    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row

    cursor = conexion.cursor()
    cursor.execute("""
        SELECT g.*, a.raza
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        ORDER BY g.fecha_probable_parto ASC
    """)

    gestaciones = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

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

        conexion = sqlite3.connect(DB_PATH)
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

    conexion = sqlite3.connect(DB_PATH)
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

    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
    cursor = conexion.cursor()

    cursor.execute("""
        SELECT
            g.id,
            g.arete,
            g.fecha_monta,
            g.fecha_probable_parto,
            g.estado,
            g.observaciones,
            CAST(julianday(g.fecha_probable_parto) - julianday('now') AS INTEGER)
                AS dias_restantes
        FROM gestaciones g
        WHERE g.estado != 'Finalizada'
          AND g.fecha_probable_parto >= date('now')
        ORDER BY g.fecha_probable_parto ASC
    """)

    proximos = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    return jsonify(proximos)


@app.route("/partos", methods=["GET"])
def listar_partos():

    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
    cursor = conexion.cursor()

    cursor.execute("""
        SELECT *
        FROM partos
        ORDER BY fecha_parto DESC
    """)

    partos = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    return jsonify(partos)


@app.route("/partos", methods=["POST"])
def registrar_parto():

    try:
        datos = request.get_json(silent=True) or {}
        arete = datos.get("arete")
        fecha_parto = datos.get("fecha_parto")

        if not arete or not fecha_parto:
            return jsonify({
                "ok": False,
                "mensaje": "Complete el animal y la fecha del parto"
            }), 400

        conexion = sqlite3.connect(DB_PATH)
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
                "mensaje": "Solo las hembras incorporadas al ganado pueden registrar partos"
            }), 400

        gestacion_id = datos.get("gestacion_id")
        if gestacion_id:
            gestacion = cursor.execute(
                "SELECT 1 FROM gestaciones WHERE id = ? AND arete = ?",
                (gestacion_id, arete)
            ).fetchone()

            if gestacion is None:
                conexion.close()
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

        arete_cria = datos.get("arete_cria", "").strip()
        if arete_cria:
            cursor.execute(
                """
                INSERT INTO animales (
                    arete, raza, sexo, fecha_nacimiento,
                    observaciones, estado, color, arete_madre, arete_padre,
                    color_pelaje, etapa
                )
                VALUES (?, ?, ?, ?, ?, 'Activo', 'blanco', ?, ?, ?, 'Cría')
                ON CONFLICT(arete) DO UPDATE SET
                    raza = CASE
                        WHEN excluded.raza <> '' THEN excluded.raza
                        ELSE raza
                    END,
                    sexo = CASE
                        WHEN excluded.sexo <> '' THEN excluded.sexo
                        ELSE sexo
                    END,
                    fecha_nacimiento = CASE
                        WHEN excluded.fecha_nacimiento <> '' THEN excluded.fecha_nacimiento
                        ELSE fecha_nacimiento
                    END,
                    arete_madre = excluded.arete_madre,
                    arete_padre = CASE
                        WHEN excluded.arete_padre <> '' THEN excluded.arete_padre
                        ELSE arete_padre
                    END,
                    color_pelaje = CASE
                        WHEN excluded.color_pelaje <> '' THEN excluded.color_pelaje
                        ELSE color_pelaje
                    END
                """,
                (
                    arete_cria,
                    datos.get("raza_cria", ""),
                    datos.get("sexo_cria", ""),
                    fecha_parto,
                    "Cría registrada automáticamente",
                    arete,
                    (datos.get("arete_padre_cria") or "").strip(),
                    (datos.get("color_pelaje_cria") or "").strip()
                )
            )

        if gestacion_id:
            cursor.execute(
                "UPDATE gestaciones SET estado = 'Finalizada' WHERE id = ?",
                (gestacion_id,)
            )

        conexion.commit()
        conexion.close()

        return jsonify({
            "ok": True,
            "mensaje": "Parto registrado correctamente"
        }), 201

    except Exception as error:
        return jsonify({
            "ok": False,
            "mensaje": str(error)
        }), 500


@app.route("/partos/<int:parto_id>", methods=["DELETE"])
def eliminar_parto(parto_id):
    conexion = sqlite3.connect(DB_PATH)
    cursor = conexion.cursor()
    cursor.execute("DELETE FROM partos WHERE id = ?", (parto_id,))
    eliminados = cursor.rowcount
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
    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
    cursor = conexion.cursor()
    cursor.execute("""
        SELECT c.*, a.raza
        FROM celos c
        LEFT JOIN animales a ON a.arete = c.arete
        ORDER BY c.fecha_celo DESC
    """)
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

    conexion = sqlite3.connect(DB_PATH)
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
    conexion = sqlite3.connect(DB_PATH)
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


@app.route("/alertas", methods=["GET"])
def listar_alertas():
    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
    cursor = conexion.cursor()
    hoy = date.today()
    alertas = []

    cursor.execute("""
        SELECT arete, fecha_celo
        FROM celos
        ORDER BY fecha_celo DESC
    """)
    ultimo_celo_por_animal = {}
    for fila in cursor.fetchall():
        if fila["arete"] not in ultimo_celo_por_animal:
            ultimo_celo_por_animal[fila["arete"]] = fila["fecha_celo"]

    for arete, fecha_texto in ultimo_celo_por_animal.items():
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
                "fecha": objetivo.isoformat(),
                "dias": dias,
                "mensaje": "Celo probable" if dias >= 0 else "Celo vencido"
            })

    cursor.execute("""
        SELECT arete, fecha_probable_parto, estado
        FROM gestaciones
        WHERE estado != 'Finalizada'
    """)
    for fila in cursor.fetchall():
        try:
            fecha = date.fromisoformat(fila["fecha_probable_parto"])
        except ValueError:
            continue
        dias = (fecha - hoy).days
        if dias <= 30:
            alertas.append({
                "tipo": "parto",
                "arete": fila["arete"],
                "fecha": fila["fecha_probable_parto"],
                "dias": dias,
                "mensaje": "Parto próximo" if dias >= 0 else "Parto atrasado"
            })

    conexion.close()
    alertas.sort(key=lambda item: (item["dias"], item["arete"]))
    return jsonify(alertas)


# =========================
# VACUNAS
# =========================

@app.route("/vacunas", methods=["GET"])
def listar_vacunas():
    conexion = sqlite3.connect(DB_PATH)
    conexion.row_factory = sqlite3.Row
    cursor = conexion.cursor()
    cursor.execute("SELECT * FROM vacunas ORDER BY fecha_aplicacion DESC")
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

        conexion = sqlite3.connect(DB_PATH)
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
    conexion = sqlite3.connect(DB_PATH)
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