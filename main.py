import sys
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer

from fantasma import Fantasma, ANCHO, ALTO
from voz import Voz
from oidos import Oidos
from cerebro import Cerebro, NOMBRE_ASISTENTE


def main():
    app = QApplication(sys.argv)

    try:
        cerebro = Cerebro()
    except ValueError as e:
        print(f"[Error de configuración]: {e}", flush=True)
        sys.exit(1)

    fantasma = Fantasma()
    voz = Voz()
    oidos = Oidos(idioma="es-MX")

    cerrar_al_terminar = False

    # Seguro anti-traba: si pasa 25s en "pensando", se destraba solo
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.setInterval(25000)

    def iniciar_pensando():
        fantasma.set_estado("pensando")
        watchdog.start()

    def al_trabarse():
        print("[Watchdog]: Pasaron 25s sin respuesta, destrabando a Mochi...", flush=True)
        cerebro.cancelar()
        fantasma.set_estado("reposo")
        voz.hablar(
            "¡Ay! Me tardé demasiado pensando y me destrabé solito. "
            "Revisa la terminal para ver qué pasó."
        )

    watchdog.timeout.connect(al_trabarse)

    area = app.primaryScreen().availableGeometry()
    fantasma.move(area.right() - ANCHO - 20, area.bottom() - ALTO - 10)
    fantasma.show()

    def al_empezar_a_hablar():
        watchdog.stop()
        fantasma.set_estado("hablando")

    voz.empezo_a_hablar.connect(al_empezar_a_hablar)

    def al_terminar_de_hablar():
        watchdog.stop()
        if cerrar_al_terminar:
            app.quit()
        else:
            fantasma.set_estado("reposo")

    voz.termino_de_hablar.connect(al_terminar_de_hablar)

    oidos.empezo_a_escuchar.connect(lambda: fantasma.set_estado("escuchando"))
    oidos.empezo_a_procesar.connect(iniciar_pensando)
    oidos.sin_audio.connect(lambda: (watchdog.stop(), fantasma.set_estado("reposo")))
    oidos.no_entendido.connect(
        lambda: (watchdog.stop(), voz.hablar("Mmm, no te entendí bien, ¿me lo repites?"))
    )
    oidos.error.connect(lambda _: (watchdog.stop(), fantasma.set_estado("reposo")))

    cerebro.respuesta_lista.connect(voz.hablar)
    cerebro.error.connect(voz.hablar)

    def al_quedarse_sin_intentos(mensaje: str):
        nonlocal cerrar_al_terminar
        watchdog.stop()
        cerrar_al_terminar = True
        voz.hablar(mensaje)
        QTimer.singleShot(12000, app.quit)

    cerebro.sin_intentos.connect(al_quedarse_sin_intentos)

    def procesar_texto(texto: str):
        nonlocal cerrar_al_terminar
        t = texto.lower()

        if any(
            p in t
            for p in ["apágate", "duérmete", "adiós " + NOMBRE_ASISTENTE.lower(), "hasta luego"]
        ):
            watchdog.stop()
            cerrar_al_terminar = True
            voz.hablar("¡Hasta luego! Me voy a dormir un ratito.")
            return

        iniciar_pensando()
        cerebro.pensar(texto)

    oidos.texto_reconocido.connect(procesar_texto)

    def al_picar():
        if (
            not voz.esta_hablando
            and not oidos.esta_escuchando
            and not cerebro.esta_pensando
        ):
            oidos.escuchar()

    fantasma.clicado.connect(al_picar)

    QTimer.singleShot(
        400,
        lambda: voz.hablar(f"¡Hola! Soy {NOMBRE_ASISTENTE}, ¿en qué te puedo ayudar?"),
    )

    sys.exit(app.exec())


if __name__ == "__main__":
    main()