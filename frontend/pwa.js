if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("/sw.js").catch((error) => {
            console.error("No se pudo preparar Control Ganado para instalar.", error);
        });
    });
}
