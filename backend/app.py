from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

import base64
import calendar
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

from pywebpush import WebPushException, webpush

try:
    from .database import DB_PATH, conectar_base_datos, crear_base_datos
except ImportError:
    from database import DB_PATH, conectar_base_datos, crear_base_datos

app = Flask(__name__)
INTERVALO_PALPACION_MESES = 3
MESES_ANTES_PARTO_PARA_SECADO = 2
DIAS_ANTES_PARTO_PARA_REGRESO_LECHERIA = 15
DIAS_PRIMER_CELO_POSTPARTO = 22
DIAS_REAPARICION_ALERTA = 15
MESES_PRIMER_CELO_NOVILLA = 18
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


def _fecha_hoy_local():
    return datetime.now(timezone(timedelta(hours=-6))).date()


def _meses_completos(fecha_inicio, fecha_fin):
    meses = (
        (fecha_fin.year - fecha_inicio.year) * 12
        + fecha_fin.month
        - fecha_inicio.month
    )
    if _sumar_meses(fecha_inicio, meses) > fecha_fin:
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


class ErrorNotificacionExterna(Exception):
    pass


def _validar_token_notificaciones(nombre_variable):
    token_configurado = os.environ.get(nombre_variable, "").strip()
    if not token_configurado:
        return jsonify({
            "ok": False,
            "mensaje": (
                f"Configure la variable {nombre_variable} en el servidor."
            )
        }), 503

    longitud_minima = 16 if nombre_variable == "CRON_SECRET" else 32
    if (
        len(token_configurado) < longitud_minima
        or not token_configurado.isascii()
    ):
        return jsonify({
            "ok": False,
            "mensaje": (
                f"{nombre_variable} debe tener al menos "
                f"{longitud_minima} caracteres ASCII."
            )
        }), 503

    encabezado = request.headers.get("Authorization", "")
    prefijo = "Bearer "
    token_recibido = (
        encabezado[len(prefijo):]
        if encabezado.startswith(prefijo)
        else ""
    )
    if (
        not token_recibido.isascii()
        or not hmac.compare_digest(token_recibido, token_configurado)
    ):
        return jsonify({
            "ok": False,
            "mensaje": "La clave de notificaciones no es válida."
        }), 401
    return None


def _configuracion_notificaciones():
    try:
        _vapid_public_key()
        push_configurado = True
    except ErrorNotificacionExterna:
        push_configurado = False

    conexion = conectar_base_datos(DB_PATH)
    try:
        fila = conexion.execute("""
            SELECT numero_telefono, canal, habilitadas
            FROM configuracion_notificaciones
            WHERE id = 1
        """).fetchone()
        cantidad_suscripciones = conexion.execute("""
            SELECT COUNT(*) AS cantidad
            FROM notificaciones_push
        """).fetchone()["cantidad"]
    finally:
        conexion.close()

    if fila is None:
        return {
            "numeros_telefono": [],
            "suscripciones_push": cantidad_suscripciones,
            "push_configurado": push_configurado,
            "canal": "push",
            "habilitadas": False,
        }
    return {
        "numeros_telefono": [
            numero.strip()
            for numero in fila["numero_telefono"].splitlines()
            if numero.strip()
        ],
        "suscripciones_push": cantidad_suscripciones,
        "push_configurado": push_configurado,
        "canal": fila["canal"],
        "habilitadas": bool(fila["habilitadas"]),
    }


def _mensaje_alerta_externa(alerta):
    tipo = {
        "celo_postparto": "Celo postparto",
        "primer_celo": "Celo de novilla",
        "parto": "Próximo parto",
        "secado": "Secado",
        "regreso_lecheria": "Regreso a lechería",
        "palpacion": "Palpación",
    }.get(alerta["tipo"], alerta["tipo"])
    fecha = alerta.get("fecha_aviso") or "sin fecha"
    motivo = " ".join((alerta.get("mensaje") or "").split())
    return (
        f"{tipo} {alerta['arete']}: {motivo} Fecha: {fecha}."
    )


def _vapid_public_key():
    clave = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{80,100}", clave) is None:
        raise ErrorNotificacionExterna(
            "Configure una VAPID_PUBLIC_KEY válida en el servidor."
        )
    return clave


def _suscripciones_push():
    conexion = conectar_base_datos(DB_PATH)
    try:
        filas = conexion.execute("""
            SELECT endpoint, suscripcion_json
            FROM notificaciones_push
            ORDER BY fecha_creada
        """).fetchall()
    finally:
        conexion.close()

    suscripciones = []
    for fila in filas:
        try:
            suscripcion = json.loads(fila["suscripcion_json"])
        except json.JSONDecodeError as error:
            raise ErrorNotificacionExterna(
                "Hay una suscripción push inválida guardada."
            ) from error
        suscripciones.append(suscripcion)
    return suscripciones


def _borrar_suscripcion_push(endpoint):
    conexion = conectar_base_datos(DB_PATH)
    try:
        conexion.execute(
            "DELETE FROM notificaciones_push WHERE endpoint = ?",
            (endpoint,),
        )
        cantidad = conexion.execute("""
            SELECT COUNT(*) AS cantidad
            FROM notificaciones_push
        """).fetchone()["cantidad"]
        if cantidad == 0:
            conexion.execute("""
                UPDATE configuracion_notificaciones
                SET habilitadas = 0
                WHERE id = 1 AND canal = 'push'
            """)
        conexion.commit()
    finally:
        conexion.close()


def _enviar_mensaje_push(suscripcion, mensaje, alerta_id):
    clave_privada = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    subject = os.environ.get("VAPID_SUBJECT", "").strip()
    if not clave_privada or not subject:
        raise ErrorNotificacionExterna(
            "Configure VAPID_PRIVATE_KEY y VAPID_SUBJECT en el servidor."
        )
    if not (
        subject.startswith("mailto:")
        or subject.startswith("https://")
    ):
        raise ErrorNotificacionExterna(
            "VAPID_SUBJECT debe ser mailto:correo o una URL HTTPS."
        )

    payload = {
        "title": "Control Ganado",
        "body": f"🐄 {mensaje}",
        "url": "/",
        "tag": f"control-ganado-{alerta_id}",
    }
    try:
        respuesta = webpush(
            subscription_info=suscripcion,
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=clave_privada,
            vapid_claims={"sub": subject},
            ttl=3600,
            timeout=15,
        )
    except WebPushException as error:
        estado = (
            error.response.status_code
            if error.response is not None
            else None
        )
        if estado in (404, 410):
            _borrar_suscripcion_push(suscripcion["endpoint"])
            raise ErrorNotificacionExterna(
                "La suscripción push expiró y se quitó del dispositivo."
            ) from error
        detalle = f" (HTTP {estado})" if estado else ""
        raise ErrorNotificacionExterna(
            f"El servicio push rechazó el envío{detalle}."
        ) from error

    return {
        "sid": hashlib.sha256(
            suscripcion["endpoint"].encode("utf-8")
        ).hexdigest()[:16],
        "estado": str(respuesta.status_code),
    }


def _enviar_mensaje_twilio(canal, numero_telefono, mensaje):
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    api_key = os.environ.get("TWILIO_API_KEY", "").strip()
    api_secret = os.environ.get("TWILIO_API_SECRET", "").strip()
    if not account_sid or not api_key or not api_secret:
        raise ErrorNotificacionExterna(
            "Configure TWILIO_ACCOUNT_SID, TWILIO_API_KEY y "
            "TWILIO_API_SECRET."
        )

    campos = {"To": numero_telefono}
    if canal == "sms":
        remitente = os.environ.get("TWILIO_SMS_FROM", "").strip()
        if not remitente:
            raise ErrorNotificacionExterna(
                "Configure TWILIO_SMS_FROM para enviar SMS."
            )
        campos.update({
            "From": remitente,
            "Body": f"🐄 Alerta Ganadera: {mensaje} Revisa la app.",
        })
    elif canal == "whatsapp":
        remitente = os.environ.get("TWILIO_WHATSAPP_FROM", "").strip()
        servicio = os.environ.get(
            "TWILIO_MESSAGING_SERVICE_SID", ""
        ).strip()
        plantilla = os.environ.get(
            "TWILIO_WHATSAPP_CONTENT_SID", ""
        ).strip()
        if not remitente or not servicio or not plantilla:
            raise ErrorNotificacionExterna(
                "Configure el remitente, Messaging Service y plantilla "
                "aprobada de WhatsApp."
            )
        destino = numero_telefono
        if not destino.startswith("whatsapp:"):
            destino = f"whatsapp:{destino}"
        if not remitente.startswith("whatsapp:"):
            remitente = f"whatsapp:{remitente}"
        campos.update({
            "To": destino,
            "From": remitente,
            "MessagingServiceSid": servicio,
            "ContentSid": plantilla,
            "ContentVariables": json.dumps(
                {"1": mensaje},
                ensure_ascii=False,
            ),
        })
    else:
        raise ErrorNotificacionExterna("El canal de envío no es válido.")

    credenciales = base64.b64encode(
        f"{api_key}:{api_secret}".encode("utf-8")
    ).decode("ascii")
    solicitud = urllib.request.Request(
        (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{account_sid}/Messages.json"
        ),
        data=urllib.parse.urlencode(campos).encode("utf-8"),
        headers={
            "Authorization": f"Basic {credenciales}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(solicitud, timeout=15) as respuesta:
            resultado = json.loads(respuesta.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        error.close()
        raise ErrorNotificacionExterna(
            f"Twilio rechazó el mensaje por {canal} (HTTP {error.code})."
        ) from error
    except urllib.error.URLError as error:
        raise ErrorNotificacionExterna(
            f"No se pudo conectar con Twilio para enviar por {canal}."
        ) from error
    except TimeoutError as error:
        raise ErrorNotificacionExterna(
            f"Twilio tardó demasiado en responder al envío por {canal}."
        ) from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ErrorNotificacionExterna(
            "Twilio devolvió una respuesta no válida."
        ) from error

    if not isinstance(resultado, dict):
        raise ErrorNotificacionExterna(
            "Twilio devolvió una respuesta no válida."
        )
    sid = resultado.get("sid")
    if not isinstance(sid, str) or not sid:
        raise ErrorNotificacionExterna(
            "Twilio aceptó una respuesta sin identificador de mensaje."
        )
    return {
        "sid": sid,
        "estado": resultado.get("status", "accepted"),
    }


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

    hoy = _fecha_hoy_local().isoformat()
    conexion = conectar_base_datos(DB_PATH)

    cursor = conexion.cursor()

    cursor.execute("""
        SELECT a.*,
            madre.arete AS identificacion_madre,
            madre.raza AS raza_madre,
            padre.arete AS identificacion_padre,
            padre.raza AS raza_padre,
            COALESCE(a.partos_anteriores, 0) + (
                SELECT COUNT(*)
                FROM partos p
                WHERE p.arete = a.arete
                  AND p.id > a.partos_anteriores_hasta_id
                  AND p.fecha_parto <= ?
            ) AS partos
        FROM animales a
        LEFT JOIN animales madre ON madre.arete = a.arete_madre
        LEFT JOIN animales padre ON padre.arete = a.arete_padre
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY a.id DESC
    """, (hoy, finca_id, finca_id))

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
            if date.fromisoformat(ultima_fecha_parto) > _fecha_hoy_local():
                return jsonify({
                    "ok": False,
                    "mensaje": "La última fecha de parto no puede ser futura"
                }), 400
            if datos.get("sexo") != "Hembra":
                return jsonify({
                    "ok": False,
                    "mensaje": "Solo se puede registrar la última fecha de parto para hembras"
                }), 400

        conexion = conectar_base_datos(DB_PATH)

        cursor = conexion.cursor()
        partos_anteriores_hasta_id = cursor.execute(
            "SELECT COALESCE(MAX(id), 0) FROM partos WHERE arete = ?",
            (arete.strip(),)
        ).fetchone()[0]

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
            partos_anteriores_hasta_id,
            ultima_fecha_parto
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            "",
            etapa,
            finca_id,
            partos_anteriores,
            partos_anteriores_hasta_id,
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
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({
            "ok": False,
            "mensaje": "Envía los cambios del animal en formato JSON"
        }), 400

    sexo = datos.get("sexo")
    if sexo is not None and sexo not in ("", "Hembra", "Macho"):
        return jsonify({
            "ok": False,
            "mensaje": "El sexo del animal no es válido"
        }), 400

    partos_anteriores = datos.get("partos_anteriores")
    if partos_anteriores is not None and (
        not isinstance(partos_anteriores, int)
        or isinstance(partos_anteriores, bool)
        or partos_anteriores < 0
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Los partos anteriores deben ser un número entero igual o mayor que cero"
        }), 400
    if (
        partos_anteriores
        and sexo is not None
        and sexo != "Hembra"
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Solo se pueden registrar partos anteriores para hembras"
        }), 400

    ultima_fecha_parto = datos.get("ultima_fecha_parto")
    if ultima_fecha_parto:
        try:
            ultima_fecha_parto = date.fromisoformat(str(ultima_fecha_parto)).isoformat()
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "mensaje": "La última fecha de parto no es válida"
            }), 400
        if date.fromisoformat(ultima_fecha_parto) > _fecha_hoy_local():
            return jsonify({
                "ok": False,
                "mensaje": "La última fecha de parto no puede ser futura"
            }), 400

    fecha_nacimiento = datos.get("fecha_nacimiento")
    if fecha_nacimiento:
        try:
            fecha_nacimiento = date.fromisoformat(
                str(fecha_nacimiento)
            ).isoformat()
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "mensaje": "La fecha de nacimiento no es válida"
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
            arete_padre = COALESCE(?, arete_padre),
            partos_anteriores = COALESCE(?, partos_anteriores)
        WHERE arete = ?
        """,
        (
            datos.get("raza"),
            sexo,
            fecha_nacimiento,
            ultima_fecha_parto,
            datos.get("observaciones"),
            datos.get("estado"),
            datos.get("color"),
            datos.get("color_pelaje"),
            datos.get("arete_madre"),
            datos.get("arete_padre"),
            partos_anteriores,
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
        SELECT g.*, a.raza,
               (
                   SELECT MAX(p.fecha_parto)
                   FROM partos p
                   WHERE p.gestacion_id = g.id
               ) AS fecha_fin_gestacion
        FROM gestaciones g
        LEFT JOIN animales a ON a.arete = g.arete
        WHERE (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
        ORDER BY g.fecha_probable_parto ASC
    """, (finca_id, finca_id))

    gestaciones = [dict(fila) for fila in cursor.fetchall()]
    conexion.close()

    hoy = _fecha_hoy_local()
    for gestacion in gestaciones:
        gestacion["meses_gestacion"] = None
        gestacion["dias_gestacion"] = None
        try:
            fecha_monta = date.fromisoformat(gestacion["fecha_monta"])
        except (TypeError, ValueError):
            gestacion["tiempo_gestacion_estado"] = "Fecha de monta inválida"
            continue

        if gestacion["estado"] == "Finalizada":
            fecha_fin_texto = (
                gestacion.pop("fecha_fin_gestacion", None)
                or gestacion["fecha_probable_parto"]
            )
        else:
            gestacion.pop("fecha_fin_gestacion", None)
            fecha_fin_texto = hoy.isoformat()

        try:
            fecha_fin = date.fromisoformat(fecha_fin_texto)
        except (TypeError, ValueError):
            gestacion["tiempo_gestacion_estado"] = "Fecha de fin inválida"
            continue

        if gestacion["estado"] != "Finalizada" and fecha_monta > hoy:
            gestacion["tiempo_gestacion_estado"] = "Aún no inicia"
            continue

        if fecha_monta > fecha_fin:
            gestacion["tiempo_gestacion_estado"] = "Fechas por revisar"
            continue

        meses = _meses_completos(fecha_monta, fecha_fin)
        fecha_despues_de_meses = _sumar_meses(fecha_monta, meses)
        gestacion["meses_gestacion"] = meses
        gestacion["dias_gestacion"] = (fecha_fin - fecha_despues_de_meses).days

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

    hoy = _fecha_hoy_local()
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

        sexo_cria = datos.get("sexo_cria")
        if sexo_cria not in (None, "", "Hembra", "Macho"):
            return jsonify({
                "ok": False,
                "mensaje": "El sexo del ternero no es válido"
            }), 400
        sexo_cria = sexo_cria or None

        arete_padre_cria = datos.get("arete_padre_cria", "")
        if not isinstance(arete_padre_cria, str):
            return jsonify({
                "ok": False,
                "mensaje": "El arete del padre no es válido"
            }), 400
        arete_padre_cria = arete_padre_cria.strip()

        cursor.execute("""
        INSERT INTO partos (
            arete,
            gestacion_id,
            fecha_parto,
            sexo_cria,
            arete_padre_cria,
            observaciones
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """, (
            arete,
            gestacion_id,
            fecha_parto,
            sexo_cria,
            arete_padre_cria,
            ""
        ))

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


@app.route("/partos/<int:parto_id>/cria", methods=["POST"])
@app.route("/partos/<int:parto_id>/resultado", methods=["POST"])
def registrar_cria_parto(parto_id):
    conexion = None
    try:
        datos = request.get_json(silent=True) or {}
        resultado_cria = datos.get("resultado_cria", "Vivo")
        if resultado_cria not in ("Vivo", "No sobrevivió"):
            return jsonify({
                "ok": False,
                "mensaje": "Seleccione un resultado válido para el nacimiento"
            }), 400
        arete_cria = datos.get("arete", "")
        if not isinstance(arete_cria, str):
            return jsonify({
                "ok": False,
                "mensaje": "El arete del ternero no es válido"
            }), 400
        arete_cria = arete_cria.strip()
        if resultado_cria == "Vivo" and not arete_cria:
            return jsonify({
                "ok": False,
                "mensaje": "Ingrese el número de arete del ternero"
            }), 400
        if resultado_cria == "No sobrevivió" and arete_cria:
            return jsonify({
                "ok": False,
                "mensaje": "No ingrese arete si la cría no sobrevivió"
            }), 400

        conexion = conectar_base_datos(DB_PATH)
        cursor = conexion.cursor()
        parto = cursor.execute(
            """
            SELECT id, arete, fecha_parto, sexo_cria, arete_padre_cria,
                   arete_cria, resultado_cria
            FROM partos
            WHERE id = ?
            """,
            (parto_id,)
        ).fetchone()
        if parto is None:
            return jsonify({
                "ok": False,
                "mensaje": "Registro de parto no encontrado"
            }), 404
        if (
            (parto["arete_cria"] or "").strip()
            or parto["resultado_cria"] != "Pendiente"
        ):
            return jsonify({
                "ok": False,
                "mensaje": "Este parto ya tiene un resultado registrado"
            }), 409

        sexo_cria = datos.get("sexo_cria", parto["sexo_cria"])
        if sexo_cria not in ("Hembra", "Macho"):
            return jsonify({
                "ok": False,
                "mensaje": "Seleccione el sexo del ternero"
            }), 400

        fecha_nacimiento = datos.get("fecha_nacimiento", parto["fecha_parto"])
        try:
            fecha_nacimiento = date.fromisoformat(
                fecha_nacimiento
            ).isoformat()
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "mensaje": "La fecha de nacimiento no es válida"
            }), 400

        if resultado_cria == "Vivo" and cursor.execute(
            "SELECT 1 FROM animales WHERE arete = ?",
            (arete_cria,)
        ).fetchone():
            return jsonify({
                "ok": False,
                "mensaje": "Ese arete ya está registrado"
            }), 400

        madre = None
        if resultado_cria == "Vivo":
            madre = cursor.execute(
                "SELECT raza, finca_id FROM animales WHERE arete = ?",
                (parto["arete"],)
            ).fetchone()
            if madre is None:
                return jsonify({
                    "ok": False,
                    "mensaje": "No se encontró la madre del parto"
                }), 400

        if resultado_cria == "Vivo":
            arete_padre = (parto["arete_padre_cria"] or "").strip()
            cursor.execute(
                """
                INSERT INTO animales (
                    arete, raza, sexo, fecha_nacimiento,
                    observaciones, estado, color, arete_madre, arete_padre,
                    color_pelaje, etapa, finca_id
                )
                VALUES (?, ?, ?, ?, '', 'Activo', '', ?, ?, '', 'Cría', ?)
                """,
                (
                    arete_cria,
                    madre["raza"] or "",
                    sexo_cria,
                    fecha_nacimiento,
                    parto["arete"],
                    arete_padre,
                    madre["finca_id"]
                )
            )

        cursor.execute(
            """
            UPDATE partos
            SET arete_cria = ?, fecha_parto = ?, sexo_cria = ?,
                resultado_cria = ?
            WHERE id = ?
              AND COALESCE(TRIM(arete_cria), '') = ''
              AND resultado_cria = 'Pendiente'
            """,
            (
                arete_cria if resultado_cria == "Vivo" else None,
                fecha_nacimiento,
                sexo_cria,
                resultado_cria,
                parto_id
            )
        )
        if cursor.rowcount != 1:
            conexion.rollback()
            return jsonify({
                "ok": False,
                "mensaje": "Este parto ya tiene un resultado registrado"
            }), 409

        cursor.execute(
            """
            UPDATE animales
            SET ultima_fecha_parto = CASE
                WHEN COALESCE(ultima_fecha_parto, '') = ''
                  OR ultima_fecha_parto < (
                    SELECT MAX(fecha_parto)
                    FROM partos
                    WHERE arete = ?
                      AND resultado_cria != 'Pendiente'
                  )
                THEN (
                    SELECT MAX(fecha_parto)
                    FROM partos
                    WHERE arete = ?
                      AND resultado_cria != 'Pendiente'
                )
                ELSE ultima_fecha_parto
            END
            WHERE arete = ?
            """,
            (parto["arete"], parto["arete"], parto["arete"])
        )
        conexion.commit()
        return jsonify({
            "ok": True,
            "mensaje": (
                "Ternero registrado en Mis Animales > Terneros"
                if resultado_cria == "Vivo"
                else "Parto registrado como cría que no sobrevivió; no se creó un animal"
            )
        }), 201
    except sqlite3.IntegrityError:
        if conexion is not None:
            conexion.rollback()
        return jsonify({
            "ok": False,
            "mensaje": "El arete ya está registrado o el parto ya tiene ternero"
        }), 409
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
                SELECT MAX(fecha_parto)
                FROM partos
                WHERE arete = ?
                  AND resultado_cria != 'Pendiente'
            )
            WHERE arete = ?
              AND EXISTS (
                  SELECT 1
                  FROM partos
                  WHERE arete = ?
                    AND resultado_cria != 'Pendiente'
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

    if fecha > _fecha_hoy_local():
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


def _generar_alertas(finca_id, incluir_descartadas=False):
    conexion = conectar_base_datos(DB_PATH)
    cursor = conexion.cursor()
    hoy = _fecha_hoy_local()
    alertas = []

    cursor.execute("""
        SELECT a.arete, a.ultima_fecha_parto, a.finca_id
        FROM animales a
        WHERE a.sexo = 'Hembra'
          AND a.etapa = 'Ganado'
          AND COALESCE(a.ultima_fecha_parto, '') != ''
          AND NOT EXISTS (
              SELECT 1
              FROM partos p
              WHERE p.arete = a.arete
                AND p.resultado_cria = 'Pendiente'
          )
          AND NOT EXISTS (
              SELECT 1
              FROM gestaciones g
              WHERE g.arete = a.arete
                AND g.estado != 'Finalizada'
          )
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        try:
            fecha_parto = date.fromisoformat(fila["ultima_fecha_parto"])
        except (TypeError, ValueError):
            continue

        fecha_primer_aviso = fecha_parto + timedelta(
            days=DIAS_PRIMER_CELO_POSTPARTO
        )
        if fecha_primer_aviso > hoy:
            continue
        dias_desde_parto = (hoy - fecha_parto).days
        dias_desde_aviso = dias_desde_parto - DIAS_PRIMER_CELO_POSTPARTO
        alertas.append({
            "tipo": "celo_postparto",
            "arete": fila["arete"],
            "finca_id": fila["finca_id"],
            "fecha_referencia": fecha_parto.isoformat(),
            "fecha_aviso": fecha_primer_aviso.isoformat(),
            "fecha": fecha_primer_aviso.isoformat(),
            "dias": -dias_desde_aviso,
            "dias_desde_parto": dias_desde_parto,
            "mensaje": (
                f"Han pasado {dias_desde_parto} días desde el último parto; "
                "revisar si la vaca está en celo. El aviso inicia al día 22."
            )
        })

    cursor.execute("""
        SELECT a.arete, a.fecha_nacimiento, a.finca_id
        FROM animales a
        WHERE a.sexo = 'Hembra'
          AND a.etapa != 'Vendido'
          AND COALESCE(TRIM(a.arete_madre), '') != ''
          AND COALESCE(a.fecha_nacimiento, '') != ''
          AND NOT EXISTS (
              SELECT 1
              FROM gestaciones g
              WHERE g.arete = a.arete
                AND g.estado != 'Finalizada'
          )
          AND NOT EXISTS (
              SELECT 1
              FROM partos p
              WHERE p.arete = a.arete
          )
          AND (CAST(? AS INTEGER) IS NULL OR a.finca_id = ?)
    """, (finca_id, finca_id))
    for fila in cursor.fetchall():
        try:
            fecha_nacimiento = date.fromisoformat(fila["fecha_nacimiento"])
        except (TypeError, ValueError):
            continue

        fecha_primer_celo = _sumar_meses(
            fecha_nacimiento,
            MESES_PRIMER_CELO_NOVILLA
        )
        if fecha_primer_celo <= hoy:
            alertas.append({
                "tipo": "primer_celo",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha_referencia": fecha_nacimiento.isoformat(),
                "fecha_aviso": fecha_primer_celo.isoformat(),
                "fecha": fecha_primer_celo.isoformat(),
                "dias": (fecha_primer_celo - hoy).days,
                "mensaje": (
                    "La novilla cumplió 18 meses; revisar si está en celo."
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
                "fecha_referencia": fecha.isoformat(),
                "fecha_aviso": fecha_secado.isoformat(),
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

        fecha_regreso_lecheria = fecha - timedelta(
            days=DIAS_ANTES_PARTO_PARA_REGRESO_LECHERIA
        )
        if (
            fila["finca_id"] == 0
            and fecha_regreso_lecheria <= hoy
        ):
            alertas.append({
                "tipo": "regreso_lecheria",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha_referencia": fecha.isoformat(),
                "fecha_aviso": fecha_regreso_lecheria.isoformat(),
                "fecha": fecha_regreso_lecheria.isoformat(),
                "dias": (fecha_regreso_lecheria - hoy).days,
                "mensaje": (
                    "Regresar del ganado suelto a la lechería para el ordeño; "
                    f"parto previsto el {fecha.isoformat()}"
                )
            })

        dias = (fecha - hoy).days
        if dias <= 30:
            alertas.append({
                "tipo": "parto",
                "arete": fila["arete"],
                "finca_id": fila["finca_id"],
                "fecha_referencia": fecha.isoformat(),
                "fecha_aviso": fila["fecha_probable_parto"],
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
                "fecha_referencia": "",
                "fecha_aviso": "",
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
                "fecha_referencia": fecha.isoformat(),
                "fecha_aviso": fecha_siguiente.isoformat(),
                "fecha": fecha_siguiente.isoformat(),
                "dias": dias_hasta_siguiente,
                "dias_transcurridos": dias_transcurridos,
                "mensaje": "Palpación pendiente"
            })

    alertas.sort(key=lambda item: (item["dias"], item["arete"]))
    for alerta in alertas:
        alerta["id"] = _id_alerta(alerta)

    fecha_limite_descartadas = (
        hoy - timedelta(days=DIAS_REAPARICION_ALERTA)
    ).isoformat()
    cursor.execute(
        """
        SELECT id
        FROM alertas_descartadas
        WHERE fecha_descartada > ?
        """,
        (fecha_limite_descartadas,)
    )
    descartadas = {fila["id"] for fila in cursor.fetchall()}
    conexion.close()
    if incluir_descartadas:
        return alertas
    return [alerta for alerta in alertas if alerta["id"] not in descartadas]


def _clave_canal_destinatario(canal, destinatario):
    if isinstance(destinatario, dict):
        destinatario = destinatario["endpoint"]
    huella_destinatario = hashlib.sha256(
        destinatario.encode("utf-8")
    ).hexdigest()
    return f"{canal}:{huella_destinatario}"


def _alerta_externa_ya_enviada(alerta_id, canal_destinatario):
    conexion = conectar_base_datos(DB_PATH)
    try:
        fila = conexion.execute("""
            SELECT 1
            FROM alertas_externas_enviadas
            WHERE alerta_id = ? AND canal = ?
        """, (alerta_id, canal_destinatario)).fetchone()
    finally:
        conexion.close()
    return fila is not None


def _registrar_alerta_externa_enviada(
    alerta_id,
    canal_destinatario,
    sid,
):
    conexion = conectar_base_datos(DB_PATH)
    try:
        conexion.execute("""
            INSERT INTO alertas_externas_enviadas (
                alerta_id,
                canal,
                fecha_enviada,
                sid_mensaje
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT (alerta_id, canal) DO NOTHING
        """, (
            alerta_id,
            canal_destinatario,
            datetime.now(timezone.utc).isoformat(),
            sid,
        ))
        conexion.commit()
    finally:
        conexion.close()


def _enviar_canal_alerta(alerta, destinatario, canal, registrar):
    clave_deduplicacion = _clave_canal_destinatario(
        canal,
        destinatario,
    )
    if registrar and _alerta_externa_ya_enviada(
        alerta["id"],
        clave_deduplicacion,
    ):
        return False
    mensaje = _mensaje_alerta_externa(alerta)
    if canal == "push":
        resultado = _enviar_mensaje_push(
            destinatario,
            mensaje,
            alerta["id"],
        )
    else:
        resultado = _enviar_mensaje_twilio(canal, destinatario, mensaje)
    if registrar:
        _registrar_alerta_externa_enviada(
            alerta["id"],
            clave_deduplicacion,
            resultado["sid"],
        )
    return True


def _enviar_alerta_configurada(alerta, configuracion, registrar):
    canales_enviados = []
    errores = []
    avisos = []
    destinatarios_enviados = set()
    mensajes_enviados = 0

    if configuracion["canal"] not in (
        "push",
        "whatsapp",
        "sms",
        "ambos",
    ):
        return {
            "canales_enviados": canales_enviados,
            "errores": ["El canal guardado no es válido."],
            "avisos": avisos,
            "destinatarios_enviados": 0,
            "mensajes_enviados": 0,
        }

    destinatarios = (
        _suscripciones_push()
        if configuracion["canal"] == "push"
        else configuracion["numeros_telefono"]
    )
    if not isinstance(destinatarios, list) or not destinatarios:
        return {
            "canales_enviados": canales_enviados,
            "errores": ["No hay destinatarios guardados."],
            "avisos": avisos,
            "destinatarios_enviados": 0,
            "mensajes_enviados": 0,
        }

    for indice, destinatario in enumerate(destinatarios, start=1):
        if configuracion["canal"] == "push":
            try:
                if _enviar_canal_alerta(
                    alerta,
                    destinatario,
                    "push",
                    registrar,
                ):
                    canales_enviados.append("push")
                    destinatarios_enviados.add(
                        destinatario["endpoint"]
                    )
                    mensajes_enviados += 1
            except ErrorNotificacionExterna as error:
                errores.append(f"Dispositivo {indice}, push: {error}")
            continue

        if configuracion["canal"] == "whatsapp":
            try:
                if _enviar_canal_alerta(
                    alerta,
                    destinatario,
                    "whatsapp",
                    registrar,
                ):
                    canales_enviados.append("whatsapp")
                    destinatarios_enviados.add(destinatario)
                    mensajes_enviados += 1
            except ErrorNotificacionExterna as error:
                if os.environ.get("TWILIO_SMS_FROM", "").strip():
                    try:
                        if _enviar_canal_alerta(
                            alerta,
                            destinatario,
                            "sms",
                            registrar,
                        ):
                            canales_enviados.append("sms")
                            destinatarios_enviados.add(destinatario)
                            mensajes_enviados += 1
                        avisos.append(
                            f"WhatsApp no disponible para el destinatario "
                            f"{indice}; se usó SMS."
                        )
                    except ErrorNotificacionExterna as error_sms:
                        errores.append(
                            f"Destinatario {indice}, WhatsApp: {error}"
                        )
                        errores.append(
                            f"Destinatario {indice}, SMS: {error_sms}"
                        )
                else:
                    errores.append(
                        f"Destinatario {indice}, WhatsApp: {error}"
                    )
            continue

        canales = (
            ("whatsapp", "sms")
            if configuracion["canal"] == "ambos"
            else ("sms",)
        )
        for canal in canales:
            try:
                if _enviar_canal_alerta(
                    alerta,
                    destinatario,
                    canal,
                    registrar,
                ):
                    canales_enviados.append(canal)
                    destinatarios_enviados.add(destinatario)
                    mensajes_enviados += 1
            except ErrorNotificacionExterna as error:
                errores.append(
                    f"Destinatario {indice}, {canal}: {error}"
                )

    return {
        "canales_enviados": list(dict.fromkeys(canales_enviados)),
        "errores": errores,
        "avisos": avisos,
        "destinatarios_enviados": len(destinatarios_enviados),
        "mensajes_enviados": mensajes_enviados,
    }


@app.route("/notificaciones/configuracion", methods=["GET"])
def obtener_configuracion_notificaciones():
    error_autorizacion = _validar_token_notificaciones(
        "NOTIFICATIONS_ADMIN_TOKEN"
    )
    if error_autorizacion:
        return error_autorizacion
    respuesta = jsonify(_configuracion_notificaciones())
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


@app.route("/notificaciones/configuracion", methods=["PUT"])
def guardar_configuracion_notificaciones():
    error_autorizacion = _validar_token_notificaciones(
        "NOTIFICATIONS_ADMIN_TOKEN"
    )
    if error_autorizacion:
        return error_autorizacion

    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({
            "ok": False,
            "mensaje": "Envía la configuración en formato JSON."
        }), 400

    numeros_telefono = datos.get("numeros_telefono", [])
    canal = datos.get("canal")
    habilitadas = datos.get("habilitadas")
    if not isinstance(numeros_telefono, list) or len(numeros_telefono) > 10:
        return jsonify({
            "ok": False,
            "mensaje": "Agrega hasta 10 destinatarios."
        }), 400
    numeros_telefono = [
        numero.strip() if isinstance(numero, str) else ""
        for numero in numeros_telefono
    ]
    if (
        any(
            re.fullmatch(r"\+[1-9][0-9]{7,14}", numero) is None
            for numero in numeros_telefono
        )
        or len(set(numeros_telefono)) != len(numeros_telefono)
    ):
        return jsonify({
            "ok": False,
            "mensaje": "Revisa los teléfonos internacionales; no los repitas."
        }), 400
    if canal in ("whatsapp", "sms", "ambos") and not 1 <= len(
        numeros_telefono
    ) <= 10:
        return jsonify({
            "ok": False,
            "mensaje": "Agrega de 1 a 10 teléfonos en formato internacional."
        }), 400
    if (
        canal == "push"
        and habilitadas is True
        and not _suscripciones_push()
    ):
        return jsonify({
            "ok": False,
            "mensaje": (
                "Activa las notificaciones en al menos un teléfono antes "
                "de habilitar los avisos automáticos."
            )
        }), 400
    if canal not in ("push", "whatsapp", "sms", "ambos"):
        return jsonify({
            "ok": False,
            "mensaje": "Elige notificación push, WhatsApp, SMS o ambos canales."
        }), 400
    if not isinstance(habilitadas, bool):
        return jsonify({
            "ok": False,
            "mensaje": "Indica si las notificaciones externas están activas."
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    try:
        conexion.execute("""
            INSERT INTO configuracion_notificaciones (
                id,
                numero_telefono,
                canal,
                habilitadas,
                fecha_actualizada
            )
            VALUES (1, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                numero_telefono = excluded.numero_telefono,
                canal = excluded.canal,
                habilitadas = excluded.habilitadas,
                fecha_actualizada = excluded.fecha_actualizada
        """, (
            "\n".join(numeros_telefono),
            canal,
            int(habilitadas),
            datetime.now(timezone.utc).isoformat(),
        ))
        conexion.commit()
    finally:
        conexion.close()

    return jsonify({
        "ok": True,
        "mensaje": "Configuración de notificaciones guardada."
    })


@app.route("/notificaciones/push/clave-publica", methods=["GET"])
def obtener_clave_publica_push():
    try:
        clave = _vapid_public_key()
    except ErrorNotificacionExterna as error:
        return jsonify({"ok": False, "mensaje": str(error)}), 503
    respuesta = jsonify({"clave_publica": clave})
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def _validar_suscripcion_push(suscripcion):
    if not isinstance(suscripcion, dict):
        return False
    endpoint = suscripcion.get("endpoint")
    keys = suscripcion.get("keys")
    if (
        not isinstance(endpoint, str)
        or len(endpoint) > 4096
        or not isinstance(keys, dict)
    ):
        return False
    try:
        url = urllib.parse.urlsplit(endpoint)
        puerto = url.port
    except ValueError:
        return False
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or puerto not in (None, 443)
        or re.fullmatch(r"[A-Za-z0-9.-]+", url.hostname) is None
    ):
        return False
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    return (
        isinstance(p256dh, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{80,120}", p256dh) is not None
        and isinstance(auth, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{16,100}", auth) is not None
    )


@app.route("/notificaciones/push/suscripcion", methods=["POST"])
def guardar_suscripcion_push():
    error_autorizacion = _validar_token_notificaciones(
        "NOTIFICATIONS_ADMIN_TOKEN"
    )
    if error_autorizacion:
        return error_autorizacion

    try:
        _vapid_public_key()
    except ErrorNotificacionExterna as error:
        return jsonify({"ok": False, "mensaje": str(error)}), 503

    datos = request.get_json(silent=True)
    suscripcion = datos.get("suscripcion") if isinstance(datos, dict) else None
    if not _validar_suscripcion_push(suscripcion):
        return jsonify({
            "ok": False,
            "mensaje": "El navegador envió una suscripción push no válida."
        }), 400

    conexion = conectar_base_datos(DB_PATH)
    try:
        existente = conexion.execute("""
            SELECT 1
            FROM notificaciones_push
            WHERE endpoint = ?
        """, (suscripcion["endpoint"],)).fetchone()
        cantidad = conexion.execute("""
            SELECT COUNT(*) AS cantidad
            FROM notificaciones_push
        """).fetchone()["cantidad"]
        if existente is None and cantidad >= 10:
            return jsonify({
                "ok": False,
                "mensaje": (
                    "Se alcanzó el límite de 10 dispositivos. Desactiva uno "
                    "antes de agregar otro."
                )
            }), 409
        conexion.execute("""
            INSERT INTO notificaciones_push (
                endpoint,
                suscripcion_json,
                fecha_creada
            )
            VALUES (?, ?, ?)
            ON CONFLICT (endpoint) DO UPDATE SET
                suscripcion_json = excluded.suscripcion_json,
                fecha_creada = excluded.fecha_creada
        """, (
            suscripcion["endpoint"],
            json.dumps(suscripcion, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ))
        conexion.commit()
        nueva_cantidad = conexion.execute("""
            SELECT COUNT(*) AS cantidad
            FROM notificaciones_push
        """).fetchone()["cantidad"]
    finally:
        conexion.close()

    return jsonify({
        "ok": True,
        "mensaje": "Las notificaciones quedaron activadas en este teléfono.",
        "suscripciones_push": nueva_cantidad,
    })


@app.route("/notificaciones/push/suscripcion", methods=["DELETE"])
def borrar_suscripcion_push():
    error_autorizacion = _validar_token_notificaciones(
        "NOTIFICATIONS_ADMIN_TOKEN"
    )
    if error_autorizacion:
        return error_autorizacion
    datos = request.get_json(silent=True)
    endpoint = datos.get("endpoint") if isinstance(datos, dict) else None
    if not isinstance(endpoint, str) or len(endpoint) > 4096:
        return jsonify({
            "ok": False,
            "mensaje": "La suscripción push no es válida."
        }), 400
    _borrar_suscripcion_push(endpoint)
    return jsonify({
        "ok": True,
        "mensaje": "Se desactivaron las notificaciones en este teléfono.",
    })


@app.route("/notificaciones/prueba", methods=["POST"])
def enviar_notificacion_de_prueba():
    error_autorizacion = _validar_token_notificaciones(
        "NOTIFICATIONS_ADMIN_TOKEN"
    )
    if error_autorizacion:
        return error_autorizacion

    configuracion = _configuracion_notificaciones()
    destinatarios = (
        _suscripciones_push()
        if configuracion["canal"] == "push"
        else configuracion["numeros_telefono"]
    )
    if not destinatarios:
        return jsonify({
            "ok": False,
            "mensaje": (
                "Activa notificaciones en este teléfono o guarda un teléfono "
                "antes de probar."
            )
        }), 409
    alerta_prueba = {
        "id": "prueba",
        "tipo": "prueba",
        "arete": "PRUEBA",
        "fecha_aviso": _fecha_hoy_local().isoformat(),
        "mensaje": "Este es un mensaje de prueba de Control Ganado.",
    }
    resultado = _enviar_alerta_configurada(
        alerta_prueba,
        configuracion,
        registrar=False,
    )
    if resultado["errores"]:
        return jsonify({
            "ok": False,
            "mensaje": "No se pudo enviar por todos los canales elegidos.",
            **resultado,
        }), 502
    mensaje_exito = (
        "El servicio push aceptó el aviso; comprueba las notificaciones "
        "de este teléfono."
        if configuracion["canal"] == "push"
        else (
            "El proveedor aceptó y puso en cola el mensaje; comprueba que "
            "llegó al teléfono."
        )
    )
    return jsonify({
        "ok": True,
        "mensaje": mensaje_exito,
        **resultado,
    })


@app.route("/cron/notificaciones", methods=["GET"])
def enviar_alertas_externas_programadas():
    error_autorizacion = _validar_token_notificaciones("CRON_SECRET")
    if error_autorizacion:
        return error_autorizacion

    if os.environ.get("CONTROL_GANADO_SOLO_CONSULTA") == "1":
        return jsonify({
            "ok": True,
            "mensaje": "Los envíos externos están desactivados en consulta.",
            "enviadas": 0,
        })

    configuracion = _configuracion_notificaciones()
    if not configuracion["habilitadas"]:
        return jsonify({
            "ok": True,
            "mensaje": "Las notificaciones externas están desactivadas.",
            "enviadas": 0,
        })

    if configuracion["canal"] == "push" and not _suscripciones_push():
        return jsonify({
            "ok": False,
            "mensaje": (
                "Activa notificaciones push en un teléfono antes de habilitar "
                "los avisos automáticos."
            )
        }), 409

    alertas = _generar_alertas(None, incluir_descartadas=True)
    enviadas = 0
    errores = []
    avisos = []
    for alerta in alertas:
        resultado = _enviar_alerta_configurada(
            alerta,
            configuracion,
            registrar=True,
        )
        enviadas += resultado["mensajes_enviados"]
        if resultado["errores"]:
            errores.extend(
                f"{alerta['tipo']} {alerta['arete']}: {error}"
                for error in resultado["errores"]
            )
        if resultado["avisos"]:
            avisos.extend(
                f"{alerta['tipo']} {alerta['arete']}: {aviso}"
                for aviso in resultado["avisos"]
            )

    if errores:
        return jsonify({
            "ok": False,
            "mensaje": "Algunas alertas no pudieron enviarse.",
            "enviadas": enviadas,
            "errores": errores[:20],
            "errores_totales": len(errores),
            "avisos": avisos[:20],
        }), 502
    return jsonify({
        "ok": True,
        "enviadas": enviadas,
        "avisos": avisos[:20],
    })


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
    fecha_descartada = _fecha_hoy_local().isoformat()
    for alerta_id in ids:
        cursor.execute("""
            INSERT INTO alertas_descartadas (id, fecha_descartada)
            VALUES (?, ?)
            ON CONFLICT (id) DO UPDATE
            SET fecha_descartada = excluded.fecha_descartada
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