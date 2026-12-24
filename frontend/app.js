let animales = [];

let gestaciones = [];

let errorGestaciones = "";

let proximosPartos = [];

let partos = [];

let errorPartos = "";

let vacunas = [];

let palpaciones = [];

let alertas = [];

let errorAlertas = "";

let fincaActual = null;

let tokenNotificacionesAdmin = "";

const contenidoApp = document.getElementById("contenido");
if (contenidoApp) {
    const observadorAutocompletado = new MutationObserver(() => {
        contenidoApp.querySelectorAll("input, textarea").forEach(campo => {
            campo.setAttribute("autocomplete", "off");
        });
    });
    observadorAutocompletado.observe(contenidoApp, {
        childList: true,
        subtree: true
    });
}

const UBICACIONES_GANADO = [
    { id: 1, nombre: "Finca 1" },
    { id: 2, nombre: "Finca 2" },
    { id: 0, nombre: "Ganado suelto" }
];

function etapaAnimal(animal) {
    return animal.etapa || "Ganado";
}

function nombreUbicacion(fincaId) {
    const ubicacion = UBICACIONES_GANADO.find(
        item => item.id === Number(fincaId)
    );
    return ubicacion ? ubicacion.nombre : "Sin ubicación";
}

function botonesTraslado(animal) {
    return UBICACIONES_GANADO
        .filter(ubicacion => ubicacion.id !== Number(animal.finca_id))
        .map(ubicacion => `
            <button type="button"
                    class="boton-accion"
                    onclick="trasladarAnimal('${escaparHTML(animal.arete)}', ${ubicacion.id})">
                Pasar a ${ubicacion.nombre}
            </button>
        `).join("");
}

function animalesEnHato() {
    return animales.filter(animal => etapaAnimal(animal) === "Ganado");
}

function animalesEnFinca() {
    return animales.filter(animal => etapaAnimal(animal) !== "Vendido");
}

const API_BASE_URL = (
    window.CONTROL_GANADO_API_URL || "http://127.0.0.1:5000"
).replace(/\/+$/, "");

function urlApi(ruta) {
    const finca = fincaActual === null
        ? ""
        : `?finca_id=${fincaActual}`;
    return `${API_BASE_URL}/${ruta}${finca}`;
}

function actualizarNavegacionFinca() {
    const navegacion = document.getElementById("navFinca");
    const botonInicio = document.getElementById("navInicio");
    const nombreFinca = document.getElementById("nombreFincaActiva");
    if (navegacion) navegacion.hidden = fincaActual === null;
    if (nombreFinca) {
        nombreFinca.textContent = fincaActual === null
            ? ""
            : `Administrando ${nombreUbicacion(fincaActual)}`;
    }
    if (botonInicio) {
        botonInicio.textContent = fincaActual === null
            ? "Inicio"
            : "Volver al inicio";
    }
}

function escaparHTML(valor) {
    const caracteres = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    };
    return String(valor == null ? "" : valor).replace(
        /[&<>"']/g,
        caracter => caracteres[caracter]
    );
}

function mostrarAvisoOperacion(mensaje, esError) {
    const contenido = document.getElementById("contenido");
    if (!contenido) return;

    const avisoAnterior = document.getElementById("avisoOperacion");
    if (avisoAnterior) avisoAnterior.remove();

    const aviso = document.createElement("div");
    aviso.id = "avisoOperacion";
    aviso.className = esError
        ? "aviso-operacion aviso-error"
        : "aviso-operacion";
    aviso.setAttribute("role", esError ? "alert" : "status");
    aviso.textContent = mensaje;
    contenido.prepend(aviso);
}

function mostrarFormularioClaveNotificaciones(mensaje = "") {
    document.getElementById("contenido").innerHTML = `
        <section class="card formulario">
            <h1>Configuración de notificaciones</h1>
            <p>Esta sección está protegida por una clave administrativa.</p>
            <label for="claveAdminNotificaciones">Clave de notificaciones</label>
            <input id="claveAdminNotificaciones" type="password"
                   autocomplete="off" required>
            <button type="button" class="boton-accion"
                    onclick="abrirConfiguracionNotificaciones()">
                Continuar
            </button>
            <p id="estadoConfiguracionNotificaciones" role="status">
                ${escaparHTML(mensaje)}
            </p>
        </section>
    `;
}

function mostrarConfiguracionNotificaciones() {
    if (!tokenNotificacionesAdmin) {
        mostrarFormularioClaveNotificaciones();
        return;
    }
    cargarConfiguracionNotificaciones();
}

function obtenerRespuestaNotificaciones(respuesta) {
    return respuesta.json().then(datos => {
        if (!respuesta.ok) {
            const detalles = [
                datos && datos.mensaje,
                Array.isArray(datos && datos.canales_enviados)
                    && datos.canales_enviados.length
                    ? `Canales enviados: ${datos.canales_enviados.join(", ")}.`
                    : "",
                datos && datos.mensajes_enviados
                    ? `Mensajes enviados: ${datos.mensajes_enviados}.`
                    : "",
                Array.isArray(datos && datos.errores)
                    ? datos.errores.join(" ")
                    : ""
            ].filter(Boolean);
            throw new Error(
                detalles.join(" ") || `Error HTTP ${respuesta.status}`
            );
        }
        return datos;
    });
}

async function abrirConfiguracionNotificaciones() {
    const clave = document.getElementById(
        "claveAdminNotificaciones"
    ).value.trim();
    if (!clave) {
        mostrarFormularioClaveNotificaciones("Escribe la clave.");
        return;
    }
    tokenNotificacionesAdmin = clave;
    await cargarConfiguracionNotificaciones();
}

function actualizarFormularioDestinatariosNotificaciones() {
    const esPush = document.getElementById(
        "canalNotificaciones"
    ).value === "push";
    document.getElementById(
        "seccionTelefonosNotificaciones"
    ).hidden = esPush;
    document.getElementById(
        "seccionPushNotificaciones"
    ).hidden = !esPush;
}

async function cargarConfiguracionNotificaciones(mensaje = "") {
    try {
        const respuesta = await fetch(
            `${API_BASE_URL}/notificaciones/configuracion`,
            {
                headers: {
                    Authorization: `Bearer ${tokenNotificacionesAdmin}`
                }
            }
        );
        const configuracion = await obtenerRespuestaNotificaciones(respuesta);
        document.getElementById("contenido").innerHTML = `
            <section class="card formulario">
                <h1>Configuración de notificaciones</h1>
                <p>Las alertas internas de la app seguirán activas.</p>
            <div id="seccionTelefonosNotificaciones"
                 ${configuracion.canal === "push" ? "hidden" : ""}>
                <label for="telefonosNotificaciones">
                    Teléfonos destinatarios (uno por línea, formato internacional)
                </label>
                <textarea id="telefonosNotificaciones" rows="4"
                          placeholder="+50612345678">${escaparHTML(
                              (configuracion.numeros_telefono || []).join("\n")
                          )}</textarea>
            </div>
            <div id="seccionPushNotificaciones"
                 ${configuracion.canal !== "push" ? "hidden" : ""}>
                <p id="estadoSuscripcionPush">
                    Dispositivos con notificaciones activadas:
                    ${Number(configuracion.suscripciones_push) || 0}
                </p>
                <button type="button" class="boton-secundario"
                        ${configuracion.push_configurado ? "" : "disabled"}
                        onclick="activarNotificacionesPush()">
                    Activar notificaciones en este teléfono
                </button>
                <button type="button" class="boton-secundario"
                        onclick="desactivarNotificacionesPush()">
                    Desactivar en este teléfono
                </button>
                <p class="texto-ayuda">
                    Permite notificaciones para recibir avisos de Control
                    Ganado aunque la app esté cerrada.
                    ${configuracion.push_configurado
                        ? ""
                        : "El administrador debe configurar las claves VAPID en Vercel primero."}
                </p>
            </div>
            <label for="canalNotificaciones">Canal de envío</label>
                <select id="canalNotificaciones"
                        onchange="actualizarFormularioDestinatariosNotificaciones()">
                <option value="push"
                    ${configuracion.canal === "push" ? "selected" : ""}>
                    Notificación push (gratis)
                </option>
                    <option value="whatsapp"
                        ${configuracion.canal === "whatsapp" ? "selected" : ""}>
                        WhatsApp (SMS si Twilio rechaza WhatsApp)
                    </option>
                    <option value="sms"
                        ${configuracion.canal === "sms" ? "selected" : ""}>
                        SMS
                    </option>
                    <option value="ambos"
                        ${configuracion.canal === "ambos" ? "selected" : ""}>
                        WhatsApp y SMS
                    </option>
                </select>
                <label class="notificaciones-toggle">
                    <input id="notificacionesExternasActivas" type="checkbox"
                           ${configuracion.habilitadas ? "checked" : ""}>
                    Enviar alertas automáticamente
                </label>
                <button type="button" class="boton-accion"
                        onclick="guardarConfiguracionNotificaciones()">
                    Guardar configuración
                </button>
                <button type="button" class="boton-secundario"
                        onclick="probarNotificacionesExternas()">
                    Enviar mensaje de prueba
                </button>
                <button type="button" class="boton-secundario"
                        onclick="cerrarConfiguracionNotificaciones()">
                    Cerrar configuración
                </button>
                <p id="estadoConfiguracionNotificaciones" role="status">
                    ${escaparHTML(mensaje)}
                </p>
                <p class="texto-ayuda">
                    Los mensajes automáticos se revisan una vez al día en el
                    servidor. El equipo personal no necesita estar encendido.
                </p>
            </section>
        `;
    } catch (error) {
        tokenNotificacionesAdmin = "";
        mostrarFormularioClaveNotificaciones(error.message);
    }
}

async function guardarConfiguracionNotificaciones() {
    const estado = document.getElementById(
        "estadoConfiguracionNotificaciones"
    );
    const datos = {
        numeros_telefono: document.getElementById(
            "telefonosNotificaciones"
        ).value.split(/[\n,;]+/).map(numero => numero.trim()).filter(Boolean),
        canal: document.getElementById("canalNotificaciones").value,
        habilitadas: document.getElementById(
            "notificacionesExternasActivas"
        ).checked
    };
    try {
        const respuesta = await fetch(
            `${API_BASE_URL}/notificaciones/configuracion`,
            {
                method: "PUT",
                headers: {
                    Authorization: `Bearer ${tokenNotificacionesAdmin}`,
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(datos)
            }
        );
        const resultado = await obtenerRespuestaNotificaciones(respuesta);
        estado.textContent = resultado.mensaje;
        estado.classList.remove("aviso-operacion", "aviso-error");
        return true;
    } catch (error) {
        estado.textContent = error.message;
        estado.classList.add("aviso-operacion", "aviso-error");
        return false;
    }
}

function convertirClavePublicaPush(clave) {
    const relleno = "=".repeat((4 - clave.length % 4) % 4);
    const binario = window.atob(
        (clave + relleno).replace(/-/g, "+").replace(/_/g, "/")
    );
    const bytes = new Uint8Array(binario.length);
    for (let indice = 0; indice < binario.length; indice += 1) {
        bytes[indice] = binario.charCodeAt(indice);
    }
    return bytes;
}

async function activarNotificacionesPush() {
    const estado = document.getElementById(
        "estadoSuscripcionPush"
    );
    estado.textContent = "Preparando las notificaciones de este teléfono...";
    estado.classList.remove("aviso-operacion", "aviso-error");
    try {
        if (
            !("serviceWorker" in navigator)
            || !("PushManager" in window)
            || !("Notification" in window)
        ) {
            throw new Error(
                "Este navegador no permite notificaciones push."
            );
        }
        if (Notification.permission === "denied") {
            throw new Error(
                "Las notificaciones están bloqueadas en los ajustes del navegador."
            );
        }
        const permiso = Notification.permission === "granted"
            ? "granted"
            : await Notification.requestPermission();
        if (permiso !== "granted") {
            throw new Error(
                "Permite las notificaciones para activarlas."
            );
        }
        const respuestaClave = await fetch(
            `${API_BASE_URL}/notificaciones/push/clave-publica`
        );
        const datosClave = await obtenerRespuestaNotificaciones(
            respuestaClave
        );
        const registro = await navigator.serviceWorker.ready;
        let suscripcion = await registro.pushManager.getSubscription();
        if (!suscripcion) {
            suscripcion = await registro.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: convertirClavePublicaPush(
                    datosClave.clave_publica
                )
            });
        }
        const respuesta = await fetch(
            `${API_BASE_URL}/notificaciones/push/suscripcion`,
            {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${tokenNotificacionesAdmin}`,
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ suscripcion: suscripcion.toJSON() })
            }
        );
        const resultado = await obtenerRespuestaNotificaciones(respuesta);
        await cargarConfiguracionNotificaciones(resultado.mensaje);
    } catch (error) {
        estado.textContent = error.message;
        estado.classList.add("aviso-operacion", "aviso-error");
    }
}

async function desactivarNotificacionesPush() {
    const estado = document.getElementById("estadoSuscripcionPush");
    estado.textContent = "Desactivando notificaciones en este teléfono...";
    estado.classList.remove("aviso-operacion", "aviso-error");
    try {
        const registro = await navigator.serviceWorker.ready;
        const suscripcion = await registro.pushManager.getSubscription();
        if (!suscripcion) {
            throw new Error(
                "Este teléfono todavía no tiene notificaciones activadas."
            );
        }
        const respuesta = await fetch(
            `${API_BASE_URL}/notificaciones/push/suscripcion`,
            {
                method: "DELETE",
                headers: {
                    Authorization: `Bearer ${tokenNotificacionesAdmin}`,
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    endpoint: suscripcion.endpoint
                })
            }
        );
        const resultado = await obtenerRespuestaNotificaciones(respuesta);
        await suscripcion.unsubscribe();
        await cargarConfiguracionNotificaciones(resultado.mensaje);
    } catch (error) {
        estado.textContent = error.message;
        estado.classList.add("aviso-operacion", "aviso-error");
    }
}

async function probarNotificacionesExternas() {
    if (!await guardarConfiguracionNotificaciones()) return;

    const estado = document.getElementById(
        "estadoConfiguracionNotificaciones"
    );
    estado.textContent = "Enviando mensaje de prueba...";
    estado.classList.remove("aviso-operacion", "aviso-error");
    try {
        const respuesta = await fetch(
            `${API_BASE_URL}/notificaciones/prueba`,
            {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${tokenNotificacionesAdmin}`
                }
            }
        );
        const resultado = await obtenerRespuestaNotificaciones(respuesta);
        estado.textContent = [
            resultado.mensaje,
            resultado.canales_enviados.length
                ? `Canales: ${resultado.canales_enviados.join(", ")}.`
                : "",
            `Mensajes enviados: ${resultado.mensajes_enviados}; destinatarios: ${resultado.destinatarios_enviados}.`,
            ...(resultado.avisos || [])
        ].filter(Boolean).join(" ");
    } catch (error) {
        estado.textContent = error.message;
        estado.classList.add("aviso-operacion", "aviso-error");
    }
}

function cerrarConfiguracionNotificaciones() {
    tokenNotificacionesAdmin = "";
    mostrarFormularioClaveNotificaciones(
        "Se cerró la configuración protegida."
    );
}

async function cargarAnimales() {

    try {

        const respuesta =
            await fetch(
                urlApi("animales")
            );

        if (!respuesta.ok) {
            throw new Error(`Error HTTP ${respuesta.status}`);
        }

        const datos = await respuesta.json();
        if (!Array.isArray(datos)) {
            throw new Error("La respuesta de animales no es válida");
        }
        animales = datos;
        return true;

    } catch (error) {

        console.error(error);
        return false;

    }

}

async function cargarGestaciones() {
    try {
        const respuesta = await fetch(urlApi("gestaciones"));
        if (!respuesta.ok) {
            throw new Error(`Error HTTP ${respuesta.status}`);
        }
        const datos = await respuesta.json();
        if (!Array.isArray(datos)) {
            throw new Error("La respuesta de gestaciones no es válida");
        }
        gestaciones = datos;
        errorGestaciones = "";
    } catch (error) {
        gestaciones = [];
        errorGestaciones = "No se pudieron cargar las gestaciones.";
        console.error(error);
    }
}

async function cargarPartos() {
    try {
        const [proximosRespuesta, partosRespuesta] = await Promise.all([
            fetch(urlApi("partos/proximos")),
            fetch(urlApi("partos"))
        ]);
        if (!proximosRespuesta.ok || !partosRespuesta.ok) {
            throw new Error(
                `Error HTTP ${proximosRespuesta.status}/${partosRespuesta.status}`
            );
        }
        const [proximos, registrados] = await Promise.all([
            proximosRespuesta.json(),
            partosRespuesta.json()
        ]);
        if (!Array.isArray(proximos) || !Array.isArray(registrados)) {
            throw new Error("La respuesta de partos no es válida");
        }
        proximosPartos = proximos;
        partos = registrados;
        errorPartos = "";
    } catch (error) {
        proximosPartos = [];
        partos = [];
        errorPartos = "No se pudieron cargar los partos. Comprueba la conexión.";
        console.error(error);
    }
}

async function cargarVacunas() {
    try {
        const respuesta = await fetch(urlApi("vacunas"));
        vacunas = await respuesta.json();
    } catch (error) {
        console.error(error);
    }
}

async function cargarAlertas() {
    try {
        const respuesta = await fetch(urlApi("alertas"));
        if (!respuesta.ok) {
            throw new Error(`Error HTTP ${respuesta.status}`);
        }
        const datos = await respuesta.json();
        if (!Array.isArray(datos)) {
            throw new Error("La respuesta de alertas no es válida");
        }
        alertas = datos;
        errorAlertas = "";
    } catch (error) {
        alertas = [];
        console.error("No se pudieron cargar las alertas:", error);
        errorAlertas =
            "No se pudieron cargar las alertas. Compruebe que la aplicación esté iniciada y vuelva a intentarlo.";
    }
}

function mostrarInicio() {
    actualizarNavegacionFinca();
    document.getElementById("contenido").innerHTML = `

    <div class="card">

        <h1>
            Control Ganado
        </h1>

        <br>

        <p>
            Administración y control de animales.
        </p>

        <div class="dashboard">

            <div class="dashboard-card">

                <h3>
                    Total Animales
                </h3>

                <span>
                    ${animalesEnFinca().length}
                </span>

            </div>

            <div class="dashboard-card">
                <h3>Alertas activas</h3>
                <span id="contadorAlertasInicio">${alertas.length}</span>
            </div>

        </div>

        <br>

        <div class="selector-fincas" aria-label="Seleccionar finca">
            <button type="button" class="boton-finca" onclick="seleccionarFinca(1)">
                Finca 1
            </button>
            <button type="button" class="boton-finca" onclick="seleccionarFinca(2)">
                Finca 2
            </button>
            <button type="button" class="boton-finca" onclick="seleccionarFinca(0)">
                Ganado suelto
            </button>
        </div>

        <br>

        <div class="card">
            <h2>Alertas reproductivas y palpaciones</h2>
            <div id="listaAlertasInicio"></div>
        </div>

    </div>

    `;
    cargarAlertasInicio();

}

async function seleccionarFinca(fincaId) {
    fincaActual = fincaId;
    actualizarNavegacionFinca();
    await Promise.all([
        cargarAnimales(),
        cargarGestaciones(),
        cargarPartos(),
        cargarVacunas(),
        cargarPalpaciones(),
        cargarAlertas()
    ]);
    mostrarPanelFinca();
}

async function volverInicio() {
    fincaActual = null;
    actualizarNavegacionFinca();
    await Promise.all([
        cargarAnimales(),
        cargarGestaciones(),
        cargarPartos(),
        cargarVacunas(),
        cargarPalpaciones(),
        cargarAlertas()
    ]);
    mostrarInicio();
}

function mostrarPanelFinca() {
    const nombreFinca = nombreUbicacion(fincaActual);
    document.getElementById("contenido").innerHTML = `
        <div class="card">
            <h1>Administración ${nombreFinca}</h1>
            <p class="texto-ayuda">
                Los animales y sus registros se guardan en esta finca.
            </p>
        </div>
    `;
}

function formatearFechaAlerta(fecha) {
    const coincidencia = /^(\d{4})-(\d{2})-(\d{2})$/.exec(fecha || "");
    return coincidencia
        ? `${coincidencia[3]}/${coincidencia[2]}/${coincidencia[1]}`
        : "Sin registro";
}

function estadoFechaAlerta(alerta) {
    if (alerta.tipo === "celo_postparto") {
        const diasDesdeParto = alerta.dias_desde_parto;
        const diasDesdeAviso = diasDesdeParto - 22;
        return diasDesdeAviso === 0
            ? `${diasDesdeParto} días desde el parto; aviso desde hoy`
            : `${diasDesdeParto} días desde el parto; aviso activo hace ${diasDesdeAviso} días`;
    }
    if (alerta.tipo === "palpacion" && !alerta.fecha_referencia) {
        return "Sin historial de palpación";
    }
    if (alerta.dias === 0) return "Aviso para hoy";
    const dias = Math.abs(alerta.dias);
    const unidad = dias === 1 ? "día" : "días";
    return alerta.dias > 0
        ? `Programado en ${dias} ${unidad}`
        : `Pendiente desde hace ${dias} ${unidad}`;
}

async function cargarAlertasInicio() {
    await cargarAlertas();
    const contador = document.getElementById("contadorAlertasInicio");
    if (contador) contador.textContent = alertas.length;
    const contenedor = document.getElementById("listaAlertasInicio");
    if (!contenedor) return;
    if (errorAlertas) {
        contenedor.innerHTML = `
            <p class="aviso-operacion aviso-error" role="alert">
                ${escaparHTML(errorAlertas)}
            </p>`;
        return;
    }
    contenedor.innerHTML = alertas.length
        ? `<button type="button" class="boton-accion" onclick="limpiarAlertas()">
                Limpiar notificaciones
            </button>
            <p class="texto-ayuda">
                <strong>Fecha base:</strong> inicio del cálculo (último parto,
                nacimiento, fecha probable de parto o última palpación).
                <strong>Fecha de aviso:</strong> día calculado para actuar.
                Los días indican cuánto falta o desde cuándo está pendiente.
                El celo posparto se cuenta desde la fecha del último parto:
                el aviso inicia al día 22 y muestra los días transcurridos desde
                el parto mientras no haya gestación activa. Al limpiar una
                alerta, reaparece en 15 días si todavía sigue activa.
            </p>
            <div class="tabla-responsive"><table class="tabla">
            <thead><tr>
                <th>Finca</th>
                <th>Tipo de aviso</th>
                <th>Arete</th>
                <th>Fecha base (referencia)</th>
                <th>Fecha del aviso</th>
                <th>Qué hacer</th>
                <th>Estado / días</th>
            </tr></thead>
            <tbody>${alertas.map(a => `
                <tr>
                    <td>${escaparHTML(nombreUbicacion(a.finca_id))}</td>
                    <td>${a.tipo === "celo_postparto"
                        ? "Celo postparto"
                        : a.tipo === "primer_celo"
                            ? "Celo de novilla"
                            : a.tipo === "parto"
                                ? "Parto"
                                : a.tipo === "secado"
                                    ? "Secado"
                                    : a.tipo === "regreso_lecheria"
                                        ? "Regreso a lechería"
                                        : "Palpación"}</td>
                    <td>${escaparHTML(a.arete)}</td>
                    <td>${formatearFechaAlerta(a.fecha_referencia)}</td>
                    <td>${formatearFechaAlerta(a.fecha_aviso || a.fecha)}</td>
                    <td>${escaparHTML(a.mensaje || "")}</td>
                    <td>${estadoFechaAlerta(a)}</td>
                </tr>`).join("")}</tbody>
        </table></div>`
        : `<p>No hay alertas reproductivas ni de palpación.</p>`;
}

async function limpiarAlertas() {
    if (!alertas.length) return;

    const contenedor = document.getElementById("listaAlertasInicio");
    try {
        const respuesta = await fetch(urlApi("alertas/descartar"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ids: alertas.map(alerta => alerta.id) })
        });
        const resultado = await respuesta.json();
        if (!respuesta.ok) {
            throw new Error(
                resultado.mensaje || "No se pudieron limpiar las notificaciones."
            );
        }
        await cargarAlertasInicio();
    } catch (error) {
        console.error("No se pudieron limpiar las notificaciones:", error);
        contenedor.innerHTML = `
            <p class="aviso-operacion aviso-error" role="alert">
                ${escaparHTML(error.message)}
            </p>`;
    }
}

function mostrarCrear() {

    document.getElementById(
        "contenido"
    ).innerHTML = `

    <div class="card formulario">

        <h1>
            Nuevo Animal
        </h1>

        <br>

        <label>
            Número de Arete
        </label>

        <input
            id="numeroArete"
            placeholder="Número de arete">

        <label>
            Raza
        </label>

        <input
            id="raza"
            placeholder="Raza">

        <label>
            Sexo
        </label>

        <select id="sexo">

            <option value="">
                Seleccione sexo
            </option>

            <option value="Hembra">
                Hembra
            </option>

            <option value="Macho">
                Macho
            </option>

        </select>

        <label>
            Fecha de Nacimiento
        </label>

        <input
            id="fechaNacimiento"
            type="date">

        <div id="campoPartosAnteriores" hidden>
            <label for="partosAnteriores">Partos anteriores (opcional)</label>
            <input id="partosAnteriores"
                   type="number"
                   min="0"
                   step="1"
                   inputmode="numeric"
                   placeholder="Ej. 2">
            <label for="ultimaFechaParto">Fecha del último parto que tuvo (opcional)</label>
            <input id="ultimaFechaParto"
                   type="date">
        </div>

        <label>Arete de la madre (opcional)</label>
        <input id="areteMadre" placeholder="Arete de la madre">

        <label>Arete del padre (opcional)</label>
        <input id="aretePadre" placeholder="Arete del padre">

        <label>
            Descripción
        </label>

        <textarea
            id="observaciones"
            placeholder="Observaciones">
        </textarea>

        <button
            id="guardarAnimal"
            type="button"
            onclick="guardarAnimal()">

            Guardar Animal

        </button>

    </div>

    `;

    document.getElementById("sexo").addEventListener("change", () => {
        const esHembra = document.getElementById("sexo").value === "Hembra";
        document.getElementById("campoPartosAnteriores").hidden = !esHembra;
        if (!esHembra) {
            document.getElementById("partosAnteriores").value = "";
            document.getElementById("ultimaFechaParto").value = "";
        }
    });

}

async function guardarAnimal() {

    const boton = document.getElementById("guardarAnimal");
    const numero =
        document.getElementById(
            "numeroArete"
        ).value.trim();

    if (numero === "") {

        alert(
            "Ingrese el número de arete"
        );

        return;
    }

    const animal = {

        arete: numero,

        raza:
            document.getElementById(
                "raza"
            ).value,

        sexo:
            document.getElementById(
                "sexo"
            ).value,

        fecha_nacimiento:
            document.getElementById(
                "fechaNacimiento"
            ).value,

        partos_anteriores:
            document.getElementById("partosAnteriores").value === ""
                ? 0
                : Number(document.getElementById("partosAnteriores").value),

        ultima_fecha_parto:
            document.getElementById("ultimaFechaParto").value,

        observaciones:
            document.getElementById(
                "observaciones"
            ).value,

        estado: "Activo",

        arete_madre:
            document.getElementById("areteMadre").value.trim(),

        arete_padre:
            document.getElementById("aretePadre").value.trim(),

        etapa: (
            document.getElementById("areteMadre").value.trim() ||
            document.getElementById("aretePadre").value.trim()
        ) ? "Cría" : "Ganado",

        finca_id: fincaActual,

        color: "amarillo"

    };

    boton.disabled = true;
    boton.textContent = "Guardando...";

    try {
        const respuesta = await fetch(urlApi("animales"), {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(animal)
        });
        const datos = await respuesta.json().catch(() => null);

        if (!respuesta.ok || !datos || !datos.ok) {
            throw new Error(
                datos && datos.mensaje
                    ? datos.mensaje
                    : `No se pudo guardar el animal (HTTP ${respuesta.status}).`
            );
        }

        const animalesCargados = await cargarAnimales();
        mostrarAnimales();
        mostrarAvisoOperacion(
            animalesCargados
                ? "Animal guardado correctamente."
                : "El animal se guardó, pero no se pudo actualizar la lista. Recarga la página para verificarlo.",
            !animalesCargados
        );
    } catch (error) {
        console.error("No se pudo guardar el animal.", error);
        mostrarAvisoOperacion(
            error instanceof TypeError
                ? "No se pudo conectar con el servidor. Verifica tu conexión e inténtalo de nuevo."
                : error.message || "No se pudo guardar el animal.",
            true
        );
    } finally {
        boton.disabled = false;
        boton.textContent = "Guardar Animal";
    }

}

function crearTarjetaAnimal(animal) {

    return `

    <div
        class="arete-card"
        onclick="verAnimal('${animal.arete}')">

        <div
            class="arete-shape amarillo">

            <div
                class="arete-numero">

                ${animal.arete}

            </div>

        </div>

    </div>

    `;

}

function mostrarAnimales() {

    let html = `

    <div class="section-header animal-list-header">
        <h1>Mis Animales</h1>
        <button type="button" class="boton-accion" onclick="mostrarCrias()">
            Terneros y crías
        </button>
    </div>

    <br>

    <input
        id="buscadorArete"
        placeholder="Buscar arete..."
        onkeyup="filtrarAnimales()">

    <br><br>

    <div
        id="contenedorAretes"
        class="aretes">

    `;

    const ganado = animalesEnHato();
    ganado.forEach(animal => {

        html += crearTarjetaAnimal(
            animal
        );

    });

    if (ganado.length === 0) {
        html += "<p>No hay animales incorporados al ganado todavía.</p>";
    }

    html += `</div>`;

    document.getElementById(
        "contenido"
    ).innerHTML = html;

}

function mostrarCrias() {
    const crias = animales
        .filter(animal => etapaAnimal(animal) === "Cría")
        .sort((a, b) => (b.fecha_nacimiento || "").localeCompare(a.fecha_nacimiento || ""));

    document.getElementById("contenido").innerHTML = `
        <div class="section-header">
            <h1>Terneros y crías</h1>
            <button type="button" class="boton-secundario" onclick="mostrarAnimales()">
                Volver a Mis Animales
            </button>
        </div>
        <p class="texto-ayuda">
            Aquí aparecen las crías que todavía no se han incorporado al ganado.
            Abre su ficha para incorporarlas o marcarlas como vendidas.
        </p>
        <input id="buscadorCrias"
               placeholder="Buscar arete de la cría..."
               oninput="filtrarCrias()">
        <div id="contenedorCrias" class="aretes">
            ${crias.map(crearTarjetaCria).join("") ||
                `<p>No hay crías registradas todavía.</p>`}
        </div>
    `;
}

async function mostrarRegistroNacimiento() {
    await Promise.all([cargarAnimales(), cargarPartos()]);
    const partosPendientes = partos.filter(parto =>
        !parto.arete_cria &&
        (parto.resultado_cria || "Pendiente") === "Pendiente"
    );

    document.getElementById("contenido").innerHTML = `
        <div class="card formulario">
            <h1>Registro de Nacimientos</h1>
            <p class="texto-ayuda">
                Selecciona el parto y confirma la fecha y el sexo. Si nació
                vivo, ingresa su arete para crear el animal; si no sobrevivió,
                registra el resultado sin crear un animal.
            </p>
            ${errorPartos
                ? `<p class="aviso-operacion aviso-error" role="alert">${escaparHTML(errorPartos)}</p>`
                : ""}
            <label for="partoTernero">Parto registrado</label>
            <select id="partoTernero">
                <option value="">Seleccione un parto</option>
                ${partosPendientes.map(parto => `
                    <option value="${parto.id}">
                        ${escaparHTML(parto.arete)} — ${escaparHTML(parto.fecha_parto)}
                    </option>
                `).join("")}
            </select>

            <label for="fechaNacimientoTernero">Fecha de nacimiento</label>
            <input id="fechaNacimientoTernero" type="date">

            <label for="sexoNacimientoTernero">Sexo del ternero</label>
            <select id="sexoNacimientoTernero">
                <option value="">Seleccione el sexo</option>
                <option value="Hembra">Hembra</option>
                <option value="Macho">Macho</option>
            </select>

            <label for="resultadoNacimiento">Resultado del parto</label>
            <select id="resultadoNacimiento">
                <option value="Vivo">Nació vivo</option>
                <option value="No sobrevivió">No sobrevivió al parto</option>
            </select>

            <div id="campoAreteNacimiento">
                <label for="areteNuevoTernero">Número de arete del ternero</label>
                <input id="areteNuevoTernero"
                       placeholder="Número de arete"
                       autocomplete="off">
            </div>

            <button id="guardarNacimiento" type="button" onclick="registrarTerneroDesdeParto()">
                Guardar Resultado
            </button>
            ${!errorPartos && partosPendientes.length === 0
                ? `<p>No hay nacimientos pendientes de registrar.</p>`
                : ""}
        </div>
    `;

    document.getElementById("partoTernero").addEventListener("change", event => {
        const parto = partosPendientes.find(
            item => String(item.id) === event.target.value
        );
        document.getElementById("fechaNacimientoTernero").value =
            parto ? parto.fecha_parto : "";
        document.getElementById("sexoNacimientoTernero").value =
            parto ? parto.sexo_cria : "";
    });
    document.getElementById("resultadoNacimiento").addEventListener(
        "change",
        actualizarCampoAreteNacimiento
    );
    actualizarCampoAreteNacimiento();
}

function actualizarCampoAreteNacimiento() {
    const esVivo =
        document.getElementById("resultadoNacimiento").value === "Vivo";
    const campoArete = document.getElementById("campoAreteNacimiento");
    const arete = document.getElementById("areteNuevoTernero");
    campoArete.hidden = !esVivo;
    arete.required = esVivo;
    if (!esVivo) arete.value = "";
}

async function registrarTerneroDesdeParto() {
    const boton = document.getElementById("guardarNacimiento");
    const partoId = document.getElementById("partoTernero").value;
    const arete = document.getElementById("areteNuevoTernero").value.trim();
    const resultadoCria = document.getElementById("resultadoNacimiento").value;
    const fechaNacimiento = document.getElementById(
        "fechaNacimientoTernero"
    ).value;
    const sexoCria = document.getElementById(
        "sexoNacimientoTernero"
    ).value;
    if (
        !partoId ||
        !fechaNacimiento ||
        !sexoCria ||
        (resultadoCria === "Vivo" && !arete)
    ) {
        mostrarAvisoOperacion(
            "Seleccione el parto, la fecha y el sexo; si nació vivo, ingrese su arete.",
            true
        );
        return;
    }

    if (boton.disabled) return;
    boton.disabled = true;
    boton.textContent = "Guardando...";

    try {
        const respuesta = await fetch(
            urlApi(`partos/${partoId}/resultado`),
            {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    arete: resultadoCria === "Vivo" ? arete : "",
                    fecha_nacimiento: fechaNacimiento,
                    sexo_cria: sexoCria,
                    resultado_cria: resultadoCria
                })
            }
        );
        const resultado = await respuesta.json().catch(() => null);
        if (!respuesta.ok || !resultado || !resultado.ok) {
            throw new Error(
                resultado && resultado.mensaje
                    ? resultado.mensaje
                    : `No se pudo registrar el ternero (HTTP ${respuesta.status}).`
            );
        }

        if (resultadoCria === "Vivo" && !await cargarAnimales()) {
            throw new Error("El ternero se registró, pero no se pudo actualizar la lista de animales.");
        }
        await cargarPartos();
        if (resultadoCria === "Vivo") {
            mostrarCrias();
        } else {
            await mostrarRegistroNacimiento();
        }
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error(error);
        mostrarAvisoOperacion(error.message, true);
    } finally {
        if (boton.isConnected) {
            boton.disabled = false;
            boton.textContent = "Guardar Resultado";
        }
    }
}

function crearTarjetaCria(animal) {
    return `
        <button type="button"
                class="arete-card tarjeta-cria"
                onclick="verDetalleCria('${animal.arete}')">
            <span class="arete-shape amarillo">
                <span class="arete-numero">${animal.arete}</span>
            </span>
            <span class="arete-dato">${animal.sexo || "Sexo sin registrar"}</span>
        </button>
    `;
}

function filtrarCrias() {
    const texto = document.getElementById("buscadorCrias").value.trim().toLowerCase();
    const crias = animales.filter(animal =>
        etapaAnimal(animal) === "Cría" &&
        animal.arete.toLowerCase().includes(texto)
    );
    document.getElementById("contenedorCrias").innerHTML = crias.length
        ? crias.map(crearTarjetaCria).join("")
        : `<p>No se encontraron crías con ese arete.</p>`;
}

function verDetalleCria(arete) {
    const cria = animales.find(animal => animal.arete === arete);
    if (!cria) return;

    document.getElementById("contenido").innerHTML = `
        <div class="card">
            <div class="section-header">
                <h1>Ficha de la cría ${escaparHTML(cria.arete)}</h1>
                <button type="button" class="boton-secundario" onclick="mostrarCrias()">
                    Volver a Terneros y crías
                </button>
            </div>
            <div class="ficha-animal">
                <section>
                    <h2>Información del ternero</h2>
                    <p><strong>Número de arete:</strong> ${escaparHTML(cria.arete)}</p>
                    <p><strong>Sexo:</strong> ${escaparHTML(cria.sexo || "Sin registrar")}</p>
                    <p><strong>Fecha de nacimiento:</strong> ${escaparHTML(cria.fecha_nacimiento || "Sin registrar")}</p>
                    <p><strong>Raza:</strong> ${escaparHTML(cria.raza || "Sin registrar")}</p>
                    <p><strong>Etapa:</strong> ${escaparHTML(etapaAnimal(cria))}</p>
                    <p><strong>Estado:</strong> ${escaparHTML(cria.estado || "Sin registrar")}</p>
                    <p><strong>Color del arete:</strong> Amarillo</p>
                    <p><strong>Observaciones:</strong> ${escaparHTML(cria.observaciones || "Sin observaciones")}</p>
                </section>
                <section>
                    <h2>Información de la madre</h2>
                    <p><strong>Número de arete:</strong> ${escaparHTML(cria.arete_madre || "Sin registrar")}</p>
                    <p><strong>Nombre / identificación:</strong> ${escaparHTML(cria.identificacion_madre || cria.arete_madre || "Sin registrar")}</p>
                    <p><strong>Raza:</strong> ${escaparHTML(cria.raza_madre || "Sin registrar")}</p>
                </section>
                <section>
                    <h2>Información del padre</h2>
                    <p><strong>Número de arete:</strong> ${escaparHTML(cria.arete_padre || "Sin registrar")}</p>
                    <p><strong>Nombre / identificación:</strong> ${escaparHTML(cria.identificacion_padre || cria.arete_padre || "Sin registrar")}</p>
                    <p><strong>Raza:</strong> ${escaparHTML(cria.raza_padre || "Sin registrar")}</p>
                </section>
            </div>
            ${etapaAnimal(cria) === "Cría" ? `
                <div class="acciones-cria">
                    ${botonesTraslado(cria)}
                    <button type="button" class="boton-accion"
                            onclick="cambiarEtapaAnimal('${escaparHTML(cria.arete)}', 'Ganado')">
                        Incorporar a Mis Animales
                    </button>
                    <button type="button" class="boton-eliminar"
                            onclick="cambiarEtapaAnimal('${escaparHTML(cria.arete)}', 'Vendido')">
                        Registrar venta
                    </button>
                    <button type="button" class="boton-eliminar"
                            onclick="eliminarCria('${escaparHTML(cria.arete)}')">
                        Eliminar cría fallecida
                    </button>
                </div>
                <p class="texto-ayuda">
                    Se quitará de la lista de crías; se conservará el historial del parto y de vacunas.
                </p>
            ` : ""}
        </div>
    `;
}

async function eliminarCria(arete) {
    const respuesta = await fetch(
        urlApi(`animales/${encodeURIComponent(arete)}/cria`),
        { method: "DELETE" }
    );
    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }

    await cargarAnimales();
    mostrarCrias();
}

async function cambiarEtapaAnimal(arete, etapa) {
    const respuesta = await fetch(
        urlApi(`animales/${encodeURIComponent(arete)}/etapa`),
        {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ etapa })
        }
    );
    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }

    await cargarAnimales();
    if (etapa === "Ganado") {
        mostrarAnimales();
    } else {
        mostrarCrias();
    }
}

function filtrarAnimales() {

    const texto =
        document.getElementById(
            "buscadorArete"
        )
        .value
        .toLowerCase();

    const filtrados =
        animalesEnHato().filter(
            animal =>
                animal.arete
                .toLowerCase()
                .includes(texto)
        );

    let html = "";

    filtrados.forEach(animal => {

        html += crearTarjetaAnimal(
            animal
        );

    });

    document.getElementById(
        "contenedorAretes"
    ).innerHTML = html;

}

async function verAnimal(arete) {

    const animal =
        animales.find(
            a => a.arete === arete
        );

    if (!animal) return;

    let genealogia = null;
    try {
        const respuesta = await fetch(
            urlApi(`animales/${encodeURIComponent(arete)}/genealogia`)
        );
        genealogia = await respuesta.json();
    } catch (error) {
        console.error(error);
    }

    const madre = genealogia && genealogia.arete_madre
        ? genealogia.arete_madre
        : "-";
    const crias = genealogia && genealogia.criaturas
        ? genealogia.criaturas.map(c => c.arete).join(", ")
        : "-";

    document.getElementById(
        "contenido"
    ).innerHTML = `

    <div class="card">

        <h1>
            Animal ${escaparHTML(animal.arete)}
        </h1>

        <br>

        <p><strong>Raza:</strong> ${escaparHTML(animal.raza || "Sin registrar")}</p>

        <p><strong>Sexo:</strong> ${escaparHTML(animal.sexo || "Sin registrar")}</p>

        <p><strong>Nacimiento:</strong> ${escaparHTML(animal.fecha_nacimiento || "Sin registrar")}</p>

        ${animal.sexo === "Hembra"
            ? `<p><strong>Última fecha de parto:</strong> ${escaparHTML(animal.ultima_fecha_parto || "Sin registrar")}</p>`
            : ""}

        <p><strong>Estado:</strong> ${escaparHTML(animal.estado || "Sin registrar")}</p>
        <p><strong>Arete de la madre:</strong> ${escaparHTML(madre)}</p>
        <p><strong>Crías registradas:</strong> ${escaparHTML(crias || "-")}</p>
        ${animal.sexo === "Hembra"
            ? `<p><strong>Partos registrados:</strong> ${escaparHTML(
                String(animal.partos || 0)
            )}</p>`
            : ""}

        <br>

        <p>${escaparHTML(animal.observaciones || "")}</p>

        <br><br>

        <button
            onclick="mostrarAnimales()">

            Volver

        </button>

        <button type="button" class="boton-accion"
                onclick="mostrarEditarAnimal('${escaparHTML(animal.arete)}')">
            Editar información
        </button>

        ${botonesTraslado(animal)}

        <button
            onclick="eliminarAnimal('${animal.arete}')"
            style="background:#d32f2f;color:white;margin-left:10px;">

            Eliminar Animal

        </button>

    </div>

    `;

}

function mostrarEditarAnimal(arete) {
    const animal = animales.find(item => item.arete === arete);
    if (!animal) return;

    document.getElementById("contenido").innerHTML = `
        <div class="card formulario">
            <div class="section-header">
                <h1>Editar información de ${escaparHTML(animal.arete)}</h1>
                <button type="button" class="boton-secundario"
                        onclick="verAnimal('${escaparHTML(animal.arete)}')">
                    Cancelar
                </button>
            </div>

            <label for="editarArete">Número de arete</label>
            <input id="editarArete" value="${escaparHTML(animal.arete)}" readonly>

            <label for="editarRaza">Raza</label>
            <input id="editarRaza" value="${escaparHTML(animal.raza || "")}">

            <label for="editarSexo">Sexo</label>
            <select id="editarSexo">
                <option value="" ${!animal.sexo ? "selected" : ""}>Sin registrar</option>
                <option value="Hembra" ${animal.sexo === "Hembra" ? "selected" : ""}>Hembra</option>
                <option value="Macho" ${animal.sexo === "Macho" ? "selected" : ""}>Macho</option>
            </select>

            <label for="editarFechaNacimiento">Fecha de nacimiento</label>
            <input id="editarFechaNacimiento" type="date"
                   value="${escaparHTML(animal.fecha_nacimiento || "")}">

            <div id="editarCamposPartos" ${animal.sexo === "Hembra" ? "" : "hidden"}>
                <label for="editarPartosAnteriores">Partos anteriores</label>
                <input id="editarPartosAnteriores" type="number" min="0" step="1"
                       value="${Number(animal.partos_anteriores) || 0}">
                <p class="texto-ayuda">
                    Total de partos registrados: ${Number(animal.partos) || 0}
                </p>
                <label for="editarUltimaFechaParto">Última fecha de parto</label>
                <input id="editarUltimaFechaParto" type="date"
                       value="${escaparHTML(animal.ultima_fecha_parto || "")}">
            </div>

            <label for="editarAreteMadre">Arete de la madre</label>
            <input id="editarAreteMadre" value="${escaparHTML(animal.arete_madre || "")}">

            <label for="editarAretePadre">Arete del padre</label>
            <input id="editarAretePadre" value="${escaparHTML(animal.arete_padre || "")}">

            <label for="editarEstado">Estado</label>
            <input id="editarEstado" value="${escaparHTML(animal.estado || "")}">

            <p><strong>Color del arete:</strong> Amarillo</p>

            <label for="editarObservaciones">Observaciones</label>
            <textarea id="editarObservaciones">${escaparHTML(animal.observaciones || "")}</textarea>

            <button id="guardarCambiosAnimal" type="button"
                    onclick="guardarCambiosAnimal('${escaparHTML(animal.arete)}')">
                Guardar cambios
            </button>
        </div>
    `;

    document.getElementById("editarSexo").addEventListener("change", event => {
        document.getElementById("editarCamposPartos").hidden =
            event.target.value !== "Hembra";
    });
}

async function guardarCambiosAnimal(arete) {
    const boton = document.getElementById("guardarCambiosAnimal");
    const datos = {
        raza: document.getElementById("editarRaza").value.trim(),
        sexo: document.getElementById("editarSexo").value,
        fecha_nacimiento: document.getElementById("editarFechaNacimiento").value,
        partos_anteriores: Number(
            document.getElementById("editarPartosAnteriores").value || 0
        ),
        ultima_fecha_parto: document.getElementById("editarUltimaFechaParto").value,
        arete_madre: document.getElementById("editarAreteMadre").value.trim(),
        arete_padre: document.getElementById("editarAretePadre").value.trim(),
        estado: document.getElementById("editarEstado").value.trim(),
        observaciones: document.getElementById("editarObservaciones").value.trim()
    };

    boton.disabled = true;
    boton.textContent = "Guardando...";
    try {
        const respuesta = await fetch(
            urlApi(`animales/${encodeURIComponent(arete)}`),
            {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(datos)
            }
        );
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            throw new Error(resultado.mensaje || "No se pudo actualizar el animal.");
        }
        if (!await cargarAnimales()) {
            throw new Error("Los cambios se guardaron, pero no se pudo actualizar la lista.");
        }
        await verAnimal(arete);
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error("No se pudo actualizar el animal.", error);
        mostrarAvisoOperacion(error.message, true);
    } finally {
        if (boton.isConnected) {
            boton.disabled = false;
            boton.textContent = "Guardar cambios";
        }
    }
}

async function trasladarAnimal(arete, fincaDestino) {
    const esCria = animales.some(
        animal => animal.arete === arete && etapaAnimal(animal) === "Cría"
    );
    try {
        const respuesta = await fetch(
            urlApi(`animales/${encodeURIComponent(arete)}/finca`),
            {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ finca_id: fincaDestino })
            }
        );
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            throw new Error(resultado.mensaje || "No se pudo trasladar el animal.");
        }

        await cargarAnimales();
        if (esCria) {
            mostrarCrias();
        } else {
            mostrarAnimales();
        }
    } catch (error) {
        console.error("No se pudo trasladar el animal.", error);
        mostrarAvisoOperacion(
            error.message || "No se pudo trasladar el animal.",
            true
        );
    }
}

async function eliminarAnimal(arete) {
    const respuesta = await fetch(
        urlApi(`animales/${encodeURIComponent(arete)}`),
        {
            method: "DELETE"
        }
    );
    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }

    await cargarAnimales();

    mostrarAnimales();

}

function mostrarGestacion() {
    const opciones = animalesEnHato()
        .filter(animal => animal.sexo === "Hembra")
        .map(animal => `
        <option value="${animal.arete}">
            ${animal.arete}
        </option>
    `).join("");

    document.getElementById("contenido").innerHTML = `
        <div class="card formulario">
            <h1>Registrar Gestación</h1>
            <br>

            <label>Animal</label>
            <select id="areteGestacion">
                <option value="">Seleccione un animal</option>
                ${opciones}
            </select>

            <label>Fecha de monta</label>
            <input id="fechaMonta" type="date" onchange="calcularPartoAproximado()">

            <label>Fecha probable de parto</label>
            <input id="fechaProbableParto" type="date">
            <button type="button" onclick="calcularPartoAproximado()">
                Calcular fecha aproximada
            </button>

            <label>Estado</label>
            <select id="estadoGestacion">
                <option value="Activa">Activa</option>
                <option value="Confirmada">Confirmada</option>
                <option value="Finalizada">Finalizada</option>
            </select>

            <label>Observaciones</label>
            <textarea id="observacionesGestacion"
                      placeholder="Observaciones"></textarea>

            <button id="guardarGestacion" type="button" onclick="guardarGestacion()">
                Guardar Gestación
            </button>
        </div>

        <br>

        <div class="card">
            <h2>Gestaciones registradas</h2>
            <div class="tabla-responsive">
                <table class="tabla">
                    <thead>
                        <tr>
                            <th>Arete</th>
                            <th>Monta estimada</th>
                            <th>Tiempo de gestación</th>
                            <th>Parto probable</th>
                            <th>Estado</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody id="listaGestaciones"></tbody>
                </table>
            </div>
        </div>
    `;

    cargarListaGestaciones();
}

function calcularPartoAproximado() {
    const fechaMonta = document.getElementById("fechaMonta").value;
    if (!fechaMonta) return;
    const fecha = new Date(`${fechaMonta}T00:00:00`);
    fecha.setDate(fecha.getDate() + 283);
    document.getElementById("fechaProbableParto").value =
        fecha.toISOString().slice(0, 10);
}

function formatearTiempoGestacion(gestacion) {
    if (gestacion.meses_gestacion == null || gestacion.dias_gestacion == null) {
        return escaparHTML(
            gestacion.tiempo_gestacion_estado || "Fecha por revisar"
        );
    }

    const partes = [];
    if (gestacion.meses_gestacion > 0) {
        partes.push(
            `${gestacion.meses_gestacion} ${
                gestacion.meses_gestacion === 1 ? "mes" : "meses"
            }`
        );
    }
    if (gestacion.dias_gestacion > 0) {
        partes.push(
            `${gestacion.dias_gestacion} ${
                gestacion.dias_gestacion === 1 ? "día" : "días"
            }`
        );
    }
    return partes.length ? partes.join(" y ") : "0 días";
}

async function guardarGestacion() {
    const boton = document.getElementById("guardarGestacion");
    if (boton.disabled) return;
    const datos = {
        arete: document.getElementById("areteGestacion").value,
        fecha_monta: document.getElementById("fechaMonta").value,
        fecha_probable_parto: document.getElementById("fechaProbableParto").value,
        estado: document.getElementById("estadoGestacion").value,
        observaciones: document.getElementById("observacionesGestacion").value.trim()
    };

    boton.disabled = true;
    boton.textContent = "Guardando...";
    try {
        const respuesta = await fetch(
            urlApi("gestaciones"),
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(datos)
            }
        );
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            throw new Error(resultado.mensaje || "No se pudo registrar la gestación.");
        }

        await cargarGestaciones();
        mostrarGestacion();
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error("No se pudo registrar la gestación:", error);
        mostrarAvisoOperacion(error.message, true);
    } finally {
        if (boton.isConnected) {
            boton.disabled = false;
            boton.textContent = "Guardar Gestación";
        }
    }
}

async function cargarListaGestaciones() {
    await cargarGestaciones();

    const tbody = document.getElementById("listaGestaciones");
    if (!tbody) return;

    if (gestaciones.length === 0) {
        tbody.innerHTML = `
            <tr><td colspan="6">${errorGestaciones
                ? escaparHTML(errorGestaciones)
                : "No hay gestaciones registradas"}</td></tr>
        `;
        return;
    }

    tbody.innerHTML = gestaciones.map(gestacion => `
        <tr>
            <td>${gestacion.arete}</td>
            <td>${gestacion.fecha_monta}</td>
            <td>${formatearTiempoGestacion(gestacion)}</td>
            <td>${gestacion.fecha_probable_parto}</td>
            <td>${gestacion.estado}</td>
            <td>
                <button type="button"
                        class="boton-eliminar"
                        onclick="eliminarGestacion(${gestacion.id})">
                    Eliminar
                </button>
            </td>
        </tr>
    `).join("");
}

async function eliminarGestacion(gestacionId, desdePartos = false) {
    const respuesta = await fetch(
        urlApi(`gestaciones/${gestacionId}`),
        { method: "DELETE" }
    );

    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }

    if (desdePartos) {
        mostrarPartos();
    } else {
        mostrarGestacion();
    }
}

function mostrarPartos() {
    document.getElementById("contenido").innerHTML = `
        <div class="dashboard">
            <div class="dashboard-card">
                <h3>Próximos 30 días</h3>
                <span id="contadorPartos30">0</span>
            </div>
        </div>

        <br>

        <div class="card">
            <h1>Próximos Partos</h1>
            <div class="tabla-responsive">
                <table class="tabla">
                    <thead>
                        <tr>
                            <th>Arete</th>
                            <th>Fecha probable</th>
                            <th>Días restantes</th>
                            <th>Estado</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody id="listaProximosPartos"></tbody>
                </table>
            </div>
        </div>

        <br>

        <div class="card formulario">
            <h2>Registrar Parto</h2>
            <br>

            <label>Gestación</label>
            <select id="gestacionParto">
                <option value="">Sin gestación registrada</option>
            </select>

            <label>Animal</label>
            <select id="areteParto">
                <option value="">Seleccione un animal</option>
            </select>

            <label>Fecha del parto (probable)</label>
            <input id="fechaParto" type="date">
            <p class="texto-ayuda">
                Se completa con la fecha probable de la gestación seleccionada.
                Puedes cambiarla si el parto ocurrió o se espera en otra fecha.
            </p>

            <button id="guardarParto" type="button" onclick="guardarParto()">
                Guardar Parto
            </button>
        </div>

        <br>

        <div class="card">
            <h2>Partos registrados</h2>
            <div class="tabla-responsive">
                <table class="tabla">
                    <thead>
                        <tr>
                            <th>Arete madre</th>
                            <th>Fecha</th>
                            <th>Cría</th>
                            <th>Resultado</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody id="listaPartosRegistrados"></tbody>
                </table>
            </div>
        </div>
    `;

    cargarVistaPartos();
}

async function cargarVistaPartos() {
    await Promise.all([cargarGestaciones(), cargarPartos()]);

    const gestacionSelect = document.getElementById("gestacionParto");
    gestacionSelect.innerHTML = `
        <option value="">${errorGestaciones
            ? escaparHTML(errorGestaciones)
            : "Sin gestación registrada"}</option>
        ${gestaciones
            .filter(g => g.estado !== "Finalizada" &&
                animalesEnHato().some(a => a.arete === g.arete && a.sexo === "Hembra"))
            .map(g => `
                <option value="${g.id}" data-arete="${g.arete}">
                    ${g.arete} - ${g.fecha_probable_parto}
                </option>
            `)
            .join("")}
    `;

    const animalSelect = document.getElementById("areteParto");
    animalSelect.innerHTML = `
        <option value="">Seleccione un animal</option>
        ${animalesEnHato()
            .filter(a => a.sexo === "Hembra")
            .map(a => `<option value="${a.arete}">${a.arete}</option>`)
            .join("")}
    `;

    gestacionSelect.addEventListener("change", event => {
        const opcion = event.target.selectedOptions[0];
        animalSelect.value = opcion.dataset.arete || "";
        document.getElementById("fechaParto").value =
            opcion.value ? gestaciones.find(
                g => String(g.id) === opcion.value
            ).fecha_probable_parto : "";
    });

    const tbodyProximos = document.getElementById("listaProximosPartos");
    const contador = document.getElementById("contadorPartos30");
    const proximos30 = proximosPartos.filter(
        p => p.dias_restantes >= 0 && p.dias_restantes <= 30
    );
    contador.textContent = proximos30.length;

    tbodyProximos.innerHTML = errorPartos
        ? `<tr><td colspan="5">${escaparHTML(errorPartos)}</td></tr>`
        : proximosPartos.length
        ? proximosPartos.map(p => `
            <tr>
                <td>${p.arete}</td>
                <td>${p.fecha_probable_parto}</td>
                <td>${p.dias_restantes < 0
                    ? `Atrasado hace ${Math.abs(p.dias_restantes)} días`
                    : p.dias_restantes === 0
                        ? "Hoy"
                        : `${p.dias_restantes} días`}</td>
                <td>${p.estado}${p.dias_restantes < 0 ? " - Atrasado" : ""}</td>
                <td>
                    <button type="button"
                            class="boton-accion"
                            onclick="seleccionarParto('${p.arete}', ${p.id})">
                        Preparar registro
                    </button>
                    <button type="button"
                            class="boton-eliminar"
                            onclick="eliminarGestacion(${p.id}, true)">
                        Eliminar
                    </button>
                </td>
            </tr>
        `).join("")
        : `<tr><td colspan="5">No hay gestaciones pendientes de parto</td></tr>`;

    const tbodyPartos = document.getElementById("listaPartosRegistrados");
    tbodyPartos.innerHTML = errorPartos
        ? `<tr><td colspan="5">${escaparHTML(errorPartos)}</td></tr>`
        : partos.length
        ? partos.map(p => `
            <tr>
                <td>${escaparHTML(p.arete)}</td>
                <td>${escaparHTML(p.fecha_parto)}</td>
                <td>${escaparHTML(p.arete_cria || "-")}</td>
                <td>${escaparHTML(p.resultado_cria || "Pendiente")}</td>
                <td>
                    <button type="button"
                            class="boton-eliminar"
                            onclick="eliminarParto(${p.id})">
                        Eliminar
                    </button>
                </td>
            </tr>
        `).join("")
        : `<tr><td colspan="5">No hay partos registrados</td></tr>`;
}

function seleccionarParto(arete, gestacionId) {
    document.getElementById("areteParto").value = arete;
    document.getElementById("gestacionParto").value = String(gestacionId);
    document.getElementById("gestacionParto").dispatchEvent(new Event("change"));
    document.getElementById("areteParto").scrollIntoView({
        behavior: "smooth",
        block: "center"
    });
}

async function eliminarParto(partoId) {
    const respuesta = await fetch(
        urlApi(`partos/${partoId}`),
        { method: "DELETE" }
    );
    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }
    mostrarPartos();
}

async function guardarParto() {
    const boton = document.getElementById("guardarParto");
    if (boton.disabled) return;
    const datos = {
        gestacion_id: document.getElementById("gestacionParto").value
            ? Number(document.getElementById("gestacionParto").value)
            : null,
        arete: document.getElementById("areteParto").value,
        fecha_parto: document.getElementById("fechaParto").value
    };

    boton.disabled = true;
    boton.textContent = "Guardando...";
    try {
        const respuesta = await fetch(
            urlApi("partos"),
            {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(datos)
            }
        );
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            throw new Error(resultado.mensaje || "No se pudo registrar el parto.");
        }

        await cargarAnimales();
        mostrarPartos();
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error("No se pudo registrar el parto:", error);
        mostrarAvisoOperacion(error.message, true);
    } finally {
        if (boton.isConnected) {
            boton.disabled = false;
            boton.textContent = "Guardar Parto";
        }
    }
}

function mostrarPalpaciones() {
    const hoy = new Date();
    const fechaHoy = [
        hoy.getFullYear(),
        String(hoy.getMonth() + 1).padStart(2, "0"),
        String(hoy.getDate()).padStart(2, "0")
    ].join("-");
    const opciones = animalesEnHato()
        .filter(animal => animal.sexo === "Hembra")
        .map(animal => `
            <option value="${escaparHTML(animal.arete)}">
                ${escaparHTML(animal.arete)}
            </option>
        `).join("");

    document.getElementById("contenido").innerHTML = `
        <div class="card formulario">
            <h1>Registrar Palpación</h1>
            <p class="texto-ayuda">
                El aviso de seguimiento aparece a los 3 meses sin registro.
                Confirme con su veterinario cuándo corresponde realizar el examen.
            </p>
            <label>Vaca</label>
            <select id="aretePalpacion">
                <option value="">Seleccione una vaca</option>
                ${opciones}
            </select>
            <label>Fecha de palpación</label>
            <input id="fechaPalpacion" type="date" max="${fechaHoy}">
            <label>Resultado informado</label>
            <select id="resultadoPalpacion"
                    onchange="actualizarCamposPalpacion()">
                <option value="">Seleccione un resultado</option>
                <option value="Preñada">Preñada</option>
                <option value="Vacía">Vacía</option>
                <option value="No concluyente">No concluyente</option>
            </select>
            <div id="edadGestacionPalpacion" hidden>
                <label for="mesesGestacionPalpacion">
                    Meses de gestación aproximados
                </label>
                <input id="mesesGestacionPalpacion"
                       type="number"
                       min="1"
                       max="9"
                       step="1"
                       disabled>
            </div>
            <label>Observaciones</label>
            <textarea id="observacionesPalpacion"
                      placeholder="Notas de la revisión"></textarea>
            <button id="guardarPalpacion" type="button" onclick="guardarPalpacion()">
                Guardar Palpación
            </button>
        </div>
        <br>
        <div class="card">
            <h2>Historial de palpaciones</h2>
            <div class="tabla-responsive">
                <table class="tabla">
                    <thead>
                        <tr>
                            <th>Arete</th>
                            <th>Fecha</th>
                            <th>Resultado</th>
                            <th>Observaciones</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody id="listaPalpaciones"></tbody>
                </table>
            </div>
        </div>
    `;
    cargarListaPalpaciones();
}

function actualizarCamposPalpacion() {
    const mostrarEdad =
        document.getElementById("resultadoPalpacion").value === "Preñada";
    const contenedor = document.getElementById("edadGestacionPalpacion");
    const campoMeses = document.getElementById("mesesGestacionPalpacion");
    contenedor.hidden = !mostrarEdad;
    campoMeses.disabled = !mostrarEdad;
    campoMeses.required = mostrarEdad;
    if (!mostrarEdad) campoMeses.value = "";
}

async function guardarPalpacion() {
    const boton = document.getElementById("guardarPalpacion");
    if (boton.disabled) return;
    boton.disabled = true;
    boton.textContent = "Guardando...";
    try {
        const datos = {
            arete: document.getElementById("aretePalpacion").value,
            fecha: document.getElementById("fechaPalpacion").value,
            resultado: document.getElementById("resultadoPalpacion").value,
            observaciones: document.getElementById("observacionesPalpacion").value.trim()
        };
        if (datos.resultado === "Preñada") {
            datos.meses_gestacion = Number(
                document.getElementById("mesesGestacionPalpacion").value
            );
        }
        const respuesta = await fetch(urlApi("palpaciones"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(datos)
        });
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            mostrarAvisoOperacion(resultado.mensaje, true);
            return;
        }
        await cargarPalpaciones();
        await cargarAlertas();
        mostrarPalpaciones();
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error("No se pudo guardar la palpación:", error);
        mostrarAvisoOperacion(
            "No se pudo guardar la palpación. Compruebe la conexión e inténtelo de nuevo.",
            true
        );
    } finally {
        if (boton.isConnected) {
            boton.disabled = false;
            boton.textContent = "Guardar Palpación";
        }
    }
}

async function cargarPalpaciones() {
    const respuesta = await fetch(urlApi("palpaciones"));
    if (!respuesta.ok) {
        throw new Error(`Error HTTP ${respuesta.status}`);
    }
    const datos = await respuesta.json();
    if (!Array.isArray(datos)) {
        throw new Error("La respuesta de palpaciones no es válida");
    }
    palpaciones = datos;
}

async function cargarListaPalpaciones() {
    try {
        await cargarPalpaciones();
        const tbody = document.getElementById("listaPalpaciones");
        if (!tbody) return;
        tbody.innerHTML = palpaciones.length
            ? palpaciones.map(palpacion => `
                <tr>
                    <td>${escaparHTML(palpacion.arete)}</td>
                    <td>${escaparHTML(palpacion.fecha)}</td>
                    <td>${escaparHTML(palpacion.resultado)}</td>
                    <td>${escaparHTML(palpacion.observaciones || "")}</td>
                    <td>
                        <button type="button"
                                class="boton-eliminar"
                                onclick="eliminarPalpacion(${palpacion.id})">
                            Eliminar
                        </button>
                    </td>
                </tr>
            `).join("")
            : `<tr><td colspan="5">No hay palpaciones registradas</td></tr>`;
    } catch (error) {
        console.error("No se pudo cargar el historial de palpaciones:", error);
        mostrarAvisoOperacion(
            "No se pudo cargar el historial de palpaciones.",
            true
        );
    }
}

async function eliminarPalpacion(palpacionId) {
    try {
        const respuesta = await fetch(
            urlApi(`palpaciones/${palpacionId}`),
            { method: "DELETE" }
        );
        const resultado = await respuesta.json();
        if (!respuesta.ok || !resultado.ok) {
            throw new Error(
                resultado.mensaje || "No se pudo eliminar la palpación."
            );
        }
        await cargarPalpaciones();
        await cargarAlertas();
        mostrarPalpaciones();
        mostrarAvisoOperacion(resultado.mensaje, false);
    } catch (error) {
        console.error("No se pudo eliminar la palpación:", error);
        mostrarAvisoOperacion(
            error.message || "No se pudo eliminar la palpación.",
            true
        );
    }
}

function mostrarVacunas() {
    document.getElementById("contenido").innerHTML = `
        <div class="card formulario">
            <h1>Registrar Vacuna</h1>
            <br>
            <label>Animal</label>
            <select id="areteVacuna">
                ${animalesEnFinca()
                    .map(a => `<option value="${a.arete}">${a.arete}</option>`)
                    .join("")}
            </select>
            <label>Vacuna</label>
            <input id="nombreVacuna" placeholder="Nombre de la vacuna">
            <label>Fecha de aplicación</label>
            <input id="fechaVacuna" type="date">
            <label>Próxima dosis</label>
            <input id="proximaVacuna" type="date">
            <label>Dosis</label>
            <input id="dosisVacuna" placeholder="Ej. 2 ml">
            <label>Observaciones</label>
            <textarea id="observacionesVacuna"></textarea>
            <button id="guardarVacuna" type="button" onclick="guardarVacuna()">
                Guardar Vacuna
            </button>
        </div>
        <br>
        <div class="card">
            <h2>Vacunas registradas</h2>
            <div class="tabla-responsive">
                <table class="tabla">
                    <thead>
                        <tr>
                            <th>Arete</th>
                            <th>Vacuna</th>
                            <th>Aplicación</th>
                            <th>Próxima dosis</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody id="listaVacunas"></tbody>
                </table>
            </div>
        </div>
    `;
    cargarListaVacunas();
}

async function guardarVacuna() {
    const boton = document.getElementById("guardarVacuna");
    const datos = {
        arete: document.getElementById("areteVacuna").value,
        vacuna: document.getElementById("nombreVacuna").value.trim(),
        fecha_aplicacion: document.getElementById("fechaVacuna").value,
        proxima_dosis: document.getElementById("proximaVacuna").value,
        dosis: document.getElementById("dosisVacuna").value.trim(),
        observaciones: document.getElementById("observacionesVacuna").value.trim()
    };

    boton.disabled = true;
    boton.textContent = "Guardando...";

    try {
        const respuesta = await fetch(urlApi("vacunas"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(datos)
        });
        const resultado = await respuesta.json().catch(() => null);

        if (!respuesta.ok || !resultado || !resultado.ok) {
            throw new Error(
                resultado && resultado.mensaje
                    ? resultado.mensaje
                    : `No se pudo registrar la vacuna (HTTP ${respuesta.status}).`
            );
        }

        mostrarVacunas();
        mostrarAvisoOperacion(
            resultado.mensaje || "Vacuna registrada correctamente.",
            false
        );
    } catch (error) {
        console.error("No se pudo registrar la vacuna.", error);
        mostrarAvisoOperacion(
            error instanceof TypeError
                ? "No se pudo conectar con el servidor. Verifica tu conexión e inténtalo de nuevo."
                : error.message || "No se pudo registrar la vacuna.",
            true
        );
    } finally {
        boton.disabled = false;
        boton.textContent = "Guardar Vacuna";
    }
}

async function cargarListaVacunas() {
    await cargarVacunas();
    const tbody = document.getElementById("listaVacunas");
    if (!tbody) return;
    tbody.innerHTML = vacunas.length
        ? vacunas.map(v => `
            <tr>
                <td>${v.arete}</td>
                <td>${v.vacuna}</td>
                <td>${v.fecha_aplicacion}</td>
                <td>${v.proxima_dosis || "-"}</td>
                <td>
                    <button type="button"
                            class="boton-eliminar"
                            onclick="eliminarVacuna(${v.id})">
                        Eliminar
                    </button>
                </td>
            </tr>
        `).join("")
        : `<tr><td colspan="5">No hay vacunas registradas</td></tr>`;
}

async function eliminarVacuna(vacunaId) {
    const respuesta = await fetch(
        urlApi(`vacunas/${vacunaId}`),
        { method: "DELETE" }
    );
    const resultado = await respuesta.json();
    if (!resultado.ok) {
        mostrarAvisoOperacion(resultado.mensaje, true);
        return;
    }
    mostrarVacunas();
}

async function iniciar() {
    await cargarAnimales();

    await cargarGestaciones();

    await cargarPartos();

    await cargarVacunas();

    await cargarAlertas();

    mostrarInicio();

}

iniciar();