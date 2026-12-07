from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

import calendar
import sqlite3
import os
import sys
from pathlib import Path
from datetime import date, timedelta
from urllib.parse import urlparse

try:
    from .database import DB_PATH, conectar_base_datos, crear_base_datos
except ImportError:
    from database import DB_PATH, conectar_base_datos, crear_base_datos

app = Flask(__name__)
INTERVALO_PALPACION_MESES = 3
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
RUTAS_API = (
    "/api/session",
    "/animales",
    "/gestaciones",
    "/partos",
    "/celos",
    "/palpaciones",
    "/alertas",
    "/vacunas",
)
_CLIENTE_JWKS = None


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


def _verificar_token_neon(token):
    global _CLIENTE_JWKS

    url_jwks = os.environ.get("NEON_AUTH_JWKS_URL")
    url_auth = os.environ.get("NEON_AUTH_BASE_URL")
    email_permitido = os.environ.get("CONTROL_GANADO_ALLOWED_EMAIL")
    if not url_jwks or not url_auth or not email_permitido:
        return "configuracion_incompleta"

    try:
        import jwt
        from jwt import PyJWKClient
        from jwt.exceptions import PyJWKClientError

        if _CLIENTE_JWKS is None:
            _CLIENTE_JWKS = PyJWKClient(url_jwks)

        clave = _CLIENTE_JWKS.get_signing_key_from_jwt(token)
        origen_auth = urlparse(url_auth)
        emisor = f"{origen_auth.scheme}://{origen_auth.netloc}"
        reclamos = jwt.decode(
            token,
            clave.key,
            algorithms=["EdDSA"],
            issuer=emisor,
            audience=emisor,
        )
    except PyJWKClientError:
        app.logger.exception("No se pudo consultar la llave pública de Neon Auth")
        return "servicio_auth_no_disponible"
    except jwt.PyJWTError:
        return None

    correo = reclamos.get("email")
    if (
        not isinstance(correo, str)
        or correo.casefold() != email_permitido.strip().casefold()
    ):
        return "correo_no_autorizado"
    return correo


@app.before_request
def exigir_autenticacion_en_produccion():
    if not os.environ.get("VERCEL"):
        return None
    if not any(
        request.path == ruta or request.path.startswith(ruta + "/")
        for ruta in RUTAS_API
    ):
        return None

    autorizacion = request.headers.get("Authorization", "")
    esquema, separador, token = autorizacion.partition(" ")
    if esquema.lower() != "bearer" or not separador or not token.strip():
        return jsonify({
            "ok": False,
            "mensaje": "Inicia sesión para continuar"
        }), 401

    resultado = _verificar_token_neon(token.strip())
    if resultado == "configuracion_incompleta":
        app.logger.error(
            "Faltan NEON_AUTH_BASE_URL, NEON_AUTH_JWKS_URL o "
            "CONTROL_GANADO_ALLOWED_EMAIL en el entorno de producción"
        )
        return jsonify({
            "ok": False,
            "mensaje": "La autenticación aún no está configurada en el servidor"
        }), 503
    if resultado == "servicio_auth_no_disponible":
        return jsonify({
            "ok": False,
            "mensaje": "El servicio de autenticación no está disponible"
        }), 503
    if resultado is None:
        return jsonify({
            "ok": False,
            "mensaje": "La sesión no es válida; inicia sesión de nuevo"
        }), 401
    if resultado == "correo_no_autorizado":
        return jsonify({
            "ok": False,
            "codigo": "correo_no_autorizado",
            "mensaje": "Esta cuenta no está autorizada para acceder a los datos"
        }), 403
    return None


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
        return send_from_directory(FRONTEND_DIR, "index.html")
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


@app.route("/api/session", methods=["GET"])
def verificar_sesion():
    return jsonify({"ok": True})


# =========================
# ANIMALES
# =========================

@app.route("/animales", methods=["GET"])
def listar_animales():

    conexion = conectar_base_datos(DB_PATH)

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
    conexion = conectar_base_datos(DB_PATH)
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

    conexion = conectar_base_datos(DB_PATH)

    cursor = conexion.cursor()
    cursor.execute("""
        SELECT g.*, a.raza
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        ORDER BY g.fecha_probable_parto ASC
    """)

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
        WHERE g.estado != 'Finalizada'
        ORDER BY g.fecha_probable_parto ASC
    """)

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

    conexion = conectar_base_datos(DB_PATH)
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
    conexion = conectar_base_datos(DB_PATH)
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
    conexion = conectar_base_datos(DB_PATH)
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
    conexion = conectar_base_datos(DB_PATH)
    filas = conexion.execute("""
        SELECT p.*, a.sexo, a.etapa
        FROM palpaciones p
        JOIN animales a ON a.arete = p.arete
        ORDER BY p.fecha DESC, p.id DESC
    """).fetchall()
    conexion.close()
    return jsonify([dict(fila) for fila in filas])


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
    conexion = conectar_base_datos(DB_PATH)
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

    cursor.execute("""
        SELECT a.arete, MAX(p.fecha) AS ultima_palpacion
        FROM animales a
        LEFT JOIN palpaciones p ON p.arete = a.arete
        WHERE a.sexo = 'Hembra' AND a.etapa = 'Ganado'
        GROUP BY a.arete
    """)
    for fila in cursor.fetchall():
        fecha_texto = fila["ultima_palpacion"]
        if not fecha_texto:
            alertas.append({
                "tipo": "palpacion",
                "arete": fila["arete"],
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
                "fecha": fecha.isoformat(),
                "dias": dias_hasta_siguiente,
                "dias_transcurridos": dias_transcurridos,
                "mensaje": "Palpación pendiente"
            })

    conexion.close()
    alertas.sort(key=lambda item: (item["dias"], item["arete"]))
    return jsonify(alertas)


# =========================
# VACUNAS
# =========================

@app.route("/vacunas", methods=["GET"])
def listar_vacunas():
    conexion = conectar_base_datos(DB_PATH)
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