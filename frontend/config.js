window.CONTROL_GANADO_API_URL = window.location.port === "8080"
    ? "http://127.0.0.1:5000"
    : window.location.origin;
window.CONTROL_GANADO_AUTH_URL =
    "https://ep-super-bar-bb022cpt.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth";
window.CONTROL_GANADO_AUTH_REQUIRED = ![
    "localhost",
    "127.0.0.1"
].includes(window.location.hostname);
