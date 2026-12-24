const API_BASE_URL = (
    window.CONTROL_GANADO_API_URL || window.location.origin
).replace(/\/+$/, "");

const UBICACIONES = [
    { id: 1, nombre: "Finca 1" },
    { id: 2, nombre: "Finca 2" },
    { id: 0, nombre: "Ganado suelto" }
];

function escaparHTML(valor) {
    return String(valor == null ? "" : valor).replace(
        /[&<>"']/g,
        caracter => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[caracter]
    );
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

function tabla(titulo, registros, columnas) {
    const filas = registros.length
        ? registros.map(registro => `
            <tr>${columnas.map(columna => {
                const valor = registro[columna.campo];
                return `
                    <td>${escaparHTML(
                        valor == null || valor === "" ? "-" : valor
                    )}</td>
                `;
            }).join("")}</tr>
        `).join("")
        : `<tr><td colspan="${columnas.length}">Sin registros</td></tr>`;

    return `
        <section class="seccion">
            <h3>${escaparHTML(titulo)}</h3>
            <div class="tabla-responsive">
                <table>
                    <thead><tr>${columnas.map(columna => `
                        <th>${escaparHTML(columna.titulo)}</th>
                    `).join("")}</tr></thead>
                    <tbody>${filas}</tbody>
                </table>
            </div>
        </section>
    `;
}

async function consultar(ruta, fincaId) {
    const respuesta = await fetch(
        `${API_BASE_URL}/${ruta}?finca_id=${fincaId}`
    );
    if (!respuesta.ok) {
        throw new Error(`No se pudo cargar ${ruta} (HTTP ${respuesta.status}).`);
    }
    const datos = await respuesta.json();
    if (!Array.isArray(datos)) {
        throw new Error(`La respuesta de ${ruta} no es válida.`);
    }
    return datos;
}

async function mostrarUbicacion(fincaId) {
    const ubicacion = UBICACIONES.find(item => item.id === fincaId);
    const informacion = document.getElementById("informacion");
    informacion.hidden = false;
    informacion.innerHTML = `<section class="panel"><h2>${escaparHTML(ubicacion.nombre)}</h2><p>Cargando información...</p></section>`;

    try {
        const [animales, gestaciones, proximosPartos, partos,
            palpaciones, vacunas] = await Promise.all([
            consultar("animales", fincaId),
            consultar("gestaciones", fincaId),
            consultar("partos/proximos", fincaId),
            consultar("partos", fincaId),
            consultar("palpaciones", fincaId),
            consultar("vacunas", fincaId)
        ]);
        informacion.innerHTML = `
            <section class="panel">
                <h2>${escaparHTML(ubicacion.nombre)}</h2>
                <p>Información registrada, en modo de solo consulta.</p>
            </section>
            ${tabla("Animales", animales, [
                { campo: "arete", titulo: "Arete" },
                { campo: "sexo", titulo: "Sexo" },
                { campo: "raza", titulo: "Raza" },
                { campo: "fecha_nacimiento", titulo: "Nacimiento" },
                { campo: "etapa", titulo: "Etapa" },
                { campo: "observaciones", titulo: "Observaciones" }
            ])}
            ${tabla("Gestaciones registradas", gestaciones, [
                { campo: "arete", titulo: "Arete" },
                { campo: "fecha_monta", titulo: "Monta estimada" },
                { campo: "fecha_probable_parto", titulo: "Parto probable" },
                { campo: "estado", titulo: "Estado" },
                { campo: "observaciones", titulo: "Observaciones" }
            ])}
            ${tabla("Próximos partos", proximosPartos, [
                { campo: "arete", titulo: "Arete" },
                { campo: "fecha_probable_parto", titulo: "Fecha probable" },
                { campo: "dias_restantes", titulo: "Días restantes" },
                { campo: "estado", titulo: "Estado" }
            ])}
            ${tabla("Partos registrados", partos, [
                { campo: "arete", titulo: "Madre" },
                { campo: "fecha_parto", titulo: "Fecha" },
                { campo: "arete_cria", titulo: "Cría" },
                { campo: "resultado_cria", titulo: "Resultado" }
            ])}
            ${tabla("Palpaciones registradas", palpaciones, [
                { campo: "arete", titulo: "Arete" },
                { campo: "fecha", titulo: "Fecha" },
                { campo: "resultado", titulo: "Resultado" },
                { campo: "observaciones", titulo: "Observaciones" }
            ])}
            ${tabla("Vacunas registradas", vacunas, [
                { campo: "arete", titulo: "Arete" },
                { campo: "vacuna", titulo: "Vacuna" },
                { campo: "fecha_aplicacion", titulo: "Aplicación" },
                { campo: "proxima_dosis", titulo: "Próxima dosis" },
                { campo: "dosis", titulo: "Dosis" },
                { campo: "observaciones", titulo: "Observaciones" }
            ])}
        `;
    } catch (error) {
        console.error("No se pudo cargar la información de consulta:", error);
        informacion.innerHTML = `
            <section class="panel error" role="alert">
                ${escaparHTML(error.message)}
            </section>
        `;
    }
}

async function cargarAlertas() {
    const contenedor = document.getElementById("alertas");
    try {
        const respuesta = await fetch(`${API_BASE_URL}/alertas`);
        if (!respuesta.ok) {
            throw new Error(`No se pudieron cargar las alertas (HTTP ${respuesta.status}).`);
        }
        const alertas = await respuesta.json();
        if (!Array.isArray(alertas)) {
            throw new Error("La respuesta de alertas no es válida.");
        }
        contenedor.innerHTML = alertas.length
            ? `<p>
                <strong>Fecha base:</strong> inicio del cálculo (último parto,
                nacimiento, fecha probable de parto o última palpación).
                <strong>Fecha de aviso:</strong> día calculado para actuar.
                Los días indican cuánto falta o desde cuándo está pendiente.
                El celo posparto se cuenta desde la fecha del último parto:
                el aviso inicia al día 22 y muestra los días transcurridos desde
                el parto mientras no haya gestación activa.
            </p>
              <div class="tabla-responsive"><table>
                <thead><tr>
                    <th>Ubicación</th>
                    <th>Tipo de aviso</th>
                    <th>Arete</th>
                    <th>Fecha base (referencia)</th>
                    <th>Fecha del aviso</th>
                    <th>Qué hacer</th>
                    <th>Estado / días</th>
                </tr></thead>
                <tbody>${alertas.map(alerta => {
                    const ubicacion = UBICACIONES.find(
                        item => item.id === Number(alerta.finca_id)
                    );
                    const tipos = {
                        celo_postparto: "Celo postparto",
                        primer_celo: "Celo de novilla",
                        parto: "Parto",
                        secado: "Secado",
                        regreso_lecheria: "Regreso a lechería",
                        palpacion: "Palpación"
                    };
                    return `
                        <tr>
                            <td>${escaparHTML(
                                ubicacion ? ubicacion.nombre : "Sin ubicación"
                            )}</td>
                            <td>${escaparHTML(
                                tipos[alerta.tipo] || alerta.tipo
                            )}</td>
                            <td>${escaparHTML(alerta.arete)}</td>
                            <td>${escaparHTML(
                                formatearFechaAlerta(alerta.fecha_referencia)
                            )}</td>
                            <td>${escaparHTML(
                                formatearFechaAlerta(
                                    alerta.fecha_aviso || alerta.fecha
                                )
                            )}</td>
                            <td>${escaparHTML(alerta.mensaje || "")}</td>
                            <td>${escaparHTML(estadoFechaAlerta(alerta))}</td>
                        </tr>
                    `;
                }).join("")}</tbody>
            </table></div>`
            : "<p>No hay alertas activas.</p>";
    } catch (error) {
        console.error("No se pudieron cargar las alertas:", error);
        contenedor.innerHTML = `<p class="error" role="alert">${escaparHTML(error.message)}</p>`;
    }
}

cargarAlertas();
