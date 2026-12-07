import ctypes


def main():
    try:
        from desktop_runtime import iniciar_ventana

        iniciar_ventana()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(
            0,
            f"No se pudo iniciar Control Ganado.\n\n{error}",
            "Control Ganado",
            0x10
        )
        raise


if __name__ == "__main__":
    main()
