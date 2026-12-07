(function () {
    const AUTH_SDK_URL =
        "https://esm.sh/@neondatabase/neon-js@0.9.0-beta/auth?bundle";
    const gate = document.getElementById("auth-gate");
    const layout = document.querySelector(".layout");
    const state = {
        client: null,
        user: null,
        ready: null,
        mostrarPantalla: mostrarPantallaAuth,
    };
    const apiOrigin = new URL(
        window.CONTROL_GANADO_API_URL,
        window.location.origin
    ).origin;
    const apiPaths = [
        "/api/session",
        "/animales",
        "/gestaciones",
        "/partos",
        "/celos",
        "/palpaciones",
        "/alertas",
        "/vacunas",
    ];

    function esRutaApi(pathname) {
        return apiPaths.some(path =>
            pathname === path || pathname.startsWith(`${path}/`)
        );
    }

    function mostrarPantallaAuth(mensaje) {
        layout.hidden = true;
        gate.hidden = false;
        gate.innerHTML = `
            <section class="auth-card">
                <h1>Control Ganado</h1>
                <p id="auth-mensaje" role="status">
                    ${mensaje || "Inicia sesión para acceder a tu ganado."}
                </p>
                <form id="auth-form">
                    <label for="auth-nombre">Nombre</label>
                    <input id="auth-nombre" name="name" autocomplete="name"
                           maxlength="100" hidden>
                    <label for="auth-correo">Correo</label>
                    <input id="auth-correo" name="email" type="email"
                           autocomplete="username" required>
                    <label for="auth-contrasena">Contraseña</label>
                    <input id="auth-contrasena" name="password"
                           type="password" autocomplete="current-password"
                           minlength="8" required>
                    <button id="auth-submit" type="submit">Iniciar sesión</button>
                </form>
                <button id="auth-cambiar-modo" class="auth-link" type="button">
                    Crear cuenta
                </button>
            </section>
        `;

        const form = document.getElementById("auth-form");
        const name = document.getElementById("auth-nombre");
        const password = document.getElementById("auth-contrasena");
        const submit = document.getElementById("auth-submit");
        const toggle = document.getElementById("auth-cambiar-modo");
        let crearCuenta = false;

        toggle.addEventListener("click", () => {
            crearCuenta = !crearCuenta;
            name.hidden = !crearCuenta;
            name.required = crearCuenta;
            password.autocomplete = crearCuenta
                ? "new-password"
                : "current-password";
            submit.textContent = crearCuenta
                ? "Crear cuenta"
                : "Iniciar sesión";
            toggle.textContent = crearCuenta
                ? "Ya tengo una cuenta"
                : "Crear cuenta";
        });

        form.addEventListener("submit", async event => {
            event.preventDefault();
            submit.disabled = true;
            const mensaje = document.getElementById("auth-mensaje");
            mensaje.textContent = "Conectando...";

            try {
                const email = document.getElementById("auth-correo").value.trim();
                const passwordValue = password.value;
                if (crearCuenta) {
                    await state.client.signUp.email({
                        name: name.value.trim(),
                        email,
                        password: passwordValue,
                    });
                } else {
                    await state.client.signIn.email({
                        email,
                        password: passwordValue,
                    });
                }

                const session = await state.client.getSession();
                state.user = session.data?.user || null;
                if (!state.user) {
                    throw new Error(
                        "No se pudo iniciar la sesión. Intenta iniciar sesión."
                    );
                }
                layout.hidden = false;
                gate.hidden = true;
                await window.iniciarControlGanado();
            } catch (error) {
                mensaje.textContent = error.message ||
                    "No se pudo iniciar sesión. Revisa los datos e inténtalo.";
            } finally {
                submit.disabled = false;
            }
        });
    }

    function configurarAccionesSesion() {
        state.mostrarPantalla = mostrarPantallaAuth;
        state.cerrarSesion = async () => {
            await state.client.signOut();
            state.user = null;
            mostrarPantallaAuth("Sesión cerrada.");
        };
        window.cerrarSesionControlGanado = state.cerrarSesion;
    }

    function instalarTokenEnApi() {
        const fetchOriginal = window.fetch.bind(window);
        window.fetch = async (input, init = {}) => {
            const inputUrl = input instanceof Request ? input.url : input;
            const url = new URL(inputUrl, window.location.href);
            if (url.origin !== apiOrigin || !esRutaApi(url.pathname)) {
                return fetchOriginal(input, init);
            }

            const sesion = await state.client.getSession();
            const token = sesion.data?.session?.token;
            if (!token) {
                state.user = null;
                mostrarPantallaAuth("Tu sesión terminó. Inicia sesión de nuevo.");
                throw new Error("Se requiere iniciar sesión.");
            }

            const headers = new Headers(
                input instanceof Request ? input.headers : undefined
            );
            new Headers(init.headers).forEach((value, key) => {
                headers.set(key, value);
            });
            headers.set("Authorization", `Bearer ${token}`);

            return fetchOriginal(input, { ...init, headers });
        };
    }

    if (!window.CONTROL_GANADO_AUTH_REQUIRED) {
        state.ready = Promise.resolve(state);
        window.CONTROL_GANADO_AUTH = state;
        gate.hidden = true;
        return;
    }

    state.ready = (async () => {
        try {
            if (!window.CONTROL_GANADO_AUTH_URL) {
                throw new Error("Falta configurar Neon Auth para esta aplicación.");
            }
            const { createAuthClient } = await import(AUTH_SDK_URL);
            state.client = createAuthClient(window.CONTROL_GANADO_AUTH_URL);
            configurarAccionesSesion();
            instalarTokenEnApi();
            const session = await state.client.getSession();
            state.user = session.data?.user || null;
            if (state.user) {
                gate.hidden = true;
            } else {
                mostrarPantallaAuth();
            }
        } catch (error) {
            mostrarPantallaAuth(
                error.message || "No se pudo conectar con Neon Auth."
            );
            throw error;
        }
        return state;
    })();

    window.CONTROL_GANADO_AUTH = state;
})();
