"""main.py - Orquestador de Mochi: conecta fantasma, voz, oídos, cerebro e interfaz."""

import os
import random
import sys
import tempfile
from pathlib import Path

from PyQt6.QtCore import QLockFile, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from cerebro import NOMBRE_ASISTENTE, Cerebro
from fantasma import ALTO, ANCHO, Fantasma
from herramientas import abrir_carpeta
from interfaz import CajaTexto, crear_bandeja, crear_menu
from oidos import Oidos
from voz import Voz

TIEMPO_WATCHDOG_MS = 25000        # máximo en "pensando" antes de destrabar
TIEMPO_MAX_DESPEDIDA_MS = 12000   # seguro por si la voz falla al despedirse

DESPEDIDAS = [
    "¡Hasta luego! Cuídate mucho y no olvides tomar agüita. ¡Aquí te espero!",
    "¡Nos vemos pronto! Me voy a dormir un ratito entre las estrellas.",
    "¡Adiós, adiós! Fue muy bonito ayudarte hoy. ¡Vuelve pronto!",
    "¡Chao chao! Voy a guardar mi varita y soñar bonito. ¡Te voy a extrañar!",
]

# Frases dichas por voz que cierran a Mochi
FRASES_DE_SALIDA = ["apágate", "duérmete", f"adiós {NOMBRE_ASISTENTE.lower()}", "hasta luego"]


def _configurar_registro():
    """Con --noconsole no hay terminal: guarda los mensajes en un archivo de registro."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    carpeta = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Mochi"
    carpeta.mkdir(parents=True, exist_ok=True)
    log = open(carpeta / "mochi.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


class Mochi:
    def __init__(self, app: QApplication, cerebro: Cerebro):
        self.app = app
        self.cerebro = cerebro
        self.fantasma = Fantasma()
        self.voz = Voz()
        self.oidos = Oidos(idioma="es-MX")
        self.cerrando = False

        # Seguro anti-traba: si pasa 25s en "pensando", se destraba solo
        self.watchdog = QTimer()
        self.watchdog.setSingleShot(True)
        self.watchdog.setInterval(TIEMPO_WATCHDOG_MS)
        self.watchdog.timeout.connect(self._al_trabarse)

        # Interfaz: caja de texto, menú de clic derecho y bandeja del sistema
        self.caja = CajaTexto(esta_ocupado=lambda: self.ocupado)
        self.caja.texto_enviado.connect(self.procesar_texto)
        self.menu = crear_menu(
            abrir_carpeta=self._abrir_mi_carpeta,
            escribir=self._abrir_caja,
            reiniciar=self.reiniciar_conversacion,
            salir=self.despedirse,
        )
        self.bandeja = crear_bandeja(self.menu, app)
        if self.bandeja:
            app.aboutToQuit.connect(self.bandeja.hide)

        self._conectar_senales()

    # ───────────────────────── Estado ─────────────────────────
    @property
    def ocupado(self) -> bool:
        return (
            self.voz.esta_hablando
            or self.oidos.esta_escuchando
            or self.cerebro.esta_pensando
        )

    def _estado(self, estado: str):
        """Durante la despedida solo se permite la animación de hablar."""
        if not self.cerrando or estado == "hablando":
            self.fantasma.set_estado(estado)

    def _conectar_senales(self):
        f, v, o, c = self.fantasma, self.voz, self.oidos, self.cerebro

        v.empezo_a_hablar.connect(self._al_empezar_a_hablar)
        v.termino_de_hablar.connect(self._al_terminar_de_hablar)

        o.empezo_a_escuchar.connect(lambda: self._estado("escuchando"))
        o.empezo_a_procesar.connect(self._iniciar_pensando)
        o.sin_audio.connect(self._volver_a_reposo)
        o.no_entendido.connect(self._no_entendido)
        o.error.connect(lambda _mensaje: self._volver_a_reposo())
        o.texto_reconocido.connect(self.procesar_texto)

        c.respuesta_lista.connect(v.hablar)
        c.error.connect(v.hablar)
        c.sin_intentos.connect(self._iniciar_cierre)

        f.clicado.connect(self._al_picar)
        f.menu_solicitado.connect(self.menu.popup)
        f.cierre_solicitado.connect(self.despedirse)

    def iniciar(self):
        area = self.app.primaryScreen().availableGeometry()
        self.fantasma.move(area.right() - ANCHO - 20, area.bottom() - ALTO - 10)
        self.fantasma.show()
        QTimer.singleShot(
            400,
            lambda: self.voz.hablar(f"¡Hola! Soy {NOMBRE_ASISTENTE}, ¿en qué te puedo ayudar?"),
        )

    # ───────────────────────── Voz y oídos ─────────────────────────
    def _iniciar_pensando(self):
        if self.cerrando:
            return
        self._estado("pensando")
        self.watchdog.start()

    def _volver_a_reposo(self):
        self.watchdog.stop()
        self._estado("reposo")

    def _no_entendido(self):
        self.watchdog.stop()
        if not self.cerrando:
            self.voz.hablar("Mmm, no te entendí bien, ¿me lo repites?")

    def _al_empezar_a_hablar(self):
        self.watchdog.stop()
        self._estado("hablando")

    def _al_terminar_de_hablar(self):
        self.watchdog.stop()
        if self.cerrando:
            self.salir_ya()
        else:
            self._estado("reposo")

    def _al_trabarse(self):
        print("[Watchdog]: Pasaron 25s sin respuesta, destrabando a Mochi...", flush=True)
        self.cerebro.cancelar()
        self._estado("reposo")
        self.voz.hablar(
            "¡Ay! Me tardé demasiado pensando y me destrabé solita. "
            "Intenta pedírmelo otra vez."
        )

    # ───────────────────────── Entradas del usuario ─────────────────────────
    def procesar_texto(self, texto: str):
        """Recibe lo que el usuario dijo (micrófono) o escribió (caja de texto)."""
        if self.cerrando or self.cerebro.esta_pensando:
            return
        if any(p in texto.lower() for p in FRASES_DE_SALIDA):
            self.despedirse()
            return
        self._iniciar_pensando()
        self.cerebro.pensar(texto)

    def _al_picar(self):
        if not self.cerrando and not self.ocupado:
            self.oidos.escuchar()

    # ───────────────────────── Menú ─────────────────────────
    def _abrir_mi_carpeta(self):
        print(f"[Menú]: {abrir_carpeta('')}", flush=True)

    def _abrir_caja(self):
        if self.cerrando:
            return
        # Un instante después, para que el menú ya se haya cerrado
        QTimer.singleShot(0, lambda: self.caja.mostrar_cerca(self.fantasma.frameGeometry()))

    def reiniciar_conversacion(self):
        if self.cerrando:
            return
        self.watchdog.stop()
        self.cerebro.reiniciar()
        self.voz.detener()
        self._estado("reposo")
        self.voz.hablar("¡Listo! Empecemos de cero, ya olvidé de lo que hablábamos.")

    # ───────────────────────── Cierre con despedida ─────────────────────────
    def despedirse(self):
        """Cierre manual (menú, bandeja, Alt+F4 o voz): se despide y luego se cierra."""
        if self.cerrando:          # segunda petición = "ya, ciérrate"
            self.salir_ya()
            return
        self._iniciar_cierre(random.choice(DESPEDIDAS))

    def _iniciar_cierre(self, frase: str):
        if self.cerrando:
            return
        self.cerrando = True
        self.watchdog.stop()
        self.caja.hide()
        self.cerebro.cancelar()    # ignora cualquier respuesta que venga en camino
        self.voz.detener()
        self.voz.hablar(frase)
        QTimer.singleShot(TIEMPO_MAX_DESPEDIDA_MS, self.salir_ya)

    def salir_ya(self):
        self.fantasma.permitir_cierre()
        self.app.quit()


def main():
    _configurar_registro()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)   # el cierre lo controla Mochi
    app.setApplicationName("Mochi")

    # Evita abrir dos Mochis a la vez
    candado = QLockFile(os.path.join(tempfile.gettempdir(), "mochi.lock"))
    if not candado.tryLock(100):
        QMessageBox.information(
            None, "Mochi", "¡Mochi ya está abierta! Búscala en tu escritorio o junto al reloj."
        )
        sys.exit(0)

    try:
        cerebro = Cerebro()
    except Exception as e:
        print(f"[Error de configuración]: {e}", flush=True)
        QMessageBox.critical(None, "Mochi no pudo abrir", str(e))
        sys.exit(1)

    mochi = Mochi(app, cerebro)
    mochi.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
