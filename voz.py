import os
import asyncio
import tempfile
import threading

import edge_tts
from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput

# Configuración kawaii por defecto
VOZ_DEFAULT = "es-PE-CamilaNeural"
TONO_DEFAULT = "+35Hz"
VELOCIDAD_DEFAULT = "+10%"


class Voz(QObject):
    empezo_a_hablar = pyqtSignal()
    termino_de_hablar = pyqtSignal()
    _audio_listo = pyqtSignal(str, int)   # (ruta del mp3, número de generación)

    def __init__(
        self,
        voz: str = VOZ_DEFAULT,
        tono: str = TONO_DEFAULT,
        velocidad: str = VELOCIDAD_DEFAULT,
    ):
        super().__init__()
        self.voz = voz
        self.tono = tono
        self.velocidad = velocidad
        self._hablando = False
        self._archivo_actual = None
        self._generacion = 0   # sirve para descartar audios de frases canceladas

        # Reproductor nativo de PyQt6 (sin pygame)
        self._player = QMediaPlayer(self)
        self._audio_out = QAudioOutput(self)
        self._audio_out.setVolume(1.0)
        self._player.setAudioOutput(self._audio_out)

        self._audio_listo.connect(self._reproducir)
        self._player.playbackStateChanged.connect(self._al_cambiar_estado)
        self._player.errorOccurred.connect(self._al_fallar)

    @property
    def esta_hablando(self) -> bool:
        return self._hablando

    def hablar(self, texto: str):
        """Genera el audio en segundo plano para no congelar al fantasmita."""
        if self._hablando or not texto.strip():
            return
        self._hablando = True
        self._generacion += 1
        threading.Thread(
            target=self._generar_en_hilo, args=(texto, self._generacion), daemon=True
        ).start()

    def detener(self):
        """Corta lo que esté diciendo (o generando) sin emitir termino_de_hablar."""
        self._generacion += 1
        self._hablando = False
        self._player.stop()
        self._player.setSource(QUrl())
        self._limpiar_archivo()

    def _generar_en_hilo(self, texto: str, gen: int):
        ruta = None
        try:
            fd, ruta = tempfile.mkstemp(suffix=".mp3", prefix="fantasma_")
            os.close(fd)
            asyncio.run(self._guardar_mp3(texto, ruta))
            self._audio_listo.emit(ruta, gen)
        except Exception as e:
            print(f"[Error al generar voz]: {e}")
            if ruta and os.path.exists(ruta):
                try:
                    os.remove(ruta)
                except OSError:
                    pass
            if gen == self._generacion:
                self._hablando = False
                self.termino_de_hablar.emit()

    async def _guardar_mp3(self, texto: str, ruta: str):
        comunicador = edge_tts.Communicate(
            texto,
            self.voz,
            pitch=self.tono,
            rate=self.velocidad,
        )
        await comunicador.save(ruta)

    def _reproducir(self, ruta: str, gen: int):
        if gen != self._generacion:        # frase cancelada: se descarta
            try:
                os.remove(ruta)
            except OSError:
                pass
            return
        self._archivo_actual = ruta
        self._player.setSource(QUrl.fromLocalFile(ruta))
        self.empezo_a_hablar.emit()
        self._player.play()

    def _al_cambiar_estado(self, estado):
        if estado == QMediaPlayer.PlaybackState.StoppedState and self._hablando:
            self._hablando = False
            self._player.setSource(QUrl())  # Libera el archivo en Windows
            self._limpiar_archivo()
            self.termino_de_hablar.emit()

    def _al_fallar(self, error, detalle):
        print(f"[Error al reproducir audio]: {detalle}")
        if self._hablando:
            self._hablando = False
            self._limpiar_archivo()
            self.termino_de_hablar.emit()

    def _limpiar_archivo(self):
        if self._archivo_actual and os.path.exists(self._archivo_actual):
            try:
                os.remove(self._archivo_actual)
            except OSError:
                pass
        self._archivo_actual = None
