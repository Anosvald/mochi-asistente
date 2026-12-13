import array
import math
import time
import threading

import sounddevice as sd
import speech_recognition as sr
from PyQt6.QtCore import QObject, pyqtSignal

SAMPLE_RATE = 16000
BLOQUE_FRAMES = 1600  # 0.1 segundos por bloque


def _calcular_rms(bloque: bytes) -> float:
    """Calcula el volumen promedio de un bloque de audio PCM 16-bit."""
    muestras = array.array("h", bloque)
    if not muestras:
        return 0.0
    suma = sum(m * m for m in muestras)
    return math.sqrt(suma / len(muestras))


class Oidos(QObject):
    empezo_a_escuchar = pyqtSignal()
    empezo_a_procesar = pyqtSignal()
    texto_reconocido = pyqtSignal(str)
    sin_audio = pyqtSignal()
    no_entendido = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, idioma: str = "es-MX"):
        super().__init__()
        self.idioma = idioma
        self._escuchando = False
        self._reconocedor = sr.Recognizer()

    @property
    def esta_escuchando(self) -> bool:
        return self._escuchando

    def escuchar(self):
        """Escucha una frase en segundo plano y emite el texto reconocido."""
        if self._escuchando:
            return
        self._escuchando = True
        threading.Thread(target=self._ciclo_escucha, daemon=True).start()

    def _ciclo_escucha(self):
        try:
            self.empezo_a_escuchar.emit()
            audio_bytes = self._grabar_frase()

            if not audio_bytes:
                self.sin_audio.emit()
                return

            self.empezo_a_procesar.emit()
            audio_data = sr.AudioData(audio_bytes, SAMPLE_RATE, 2)
            texto = self._reconocedor.recognize_google(
                audio_data, language=self.idioma
            )
            print(f"[Tú dijiste]: {texto}")
            self.texto_reconocido.emit(texto)

        except sr.UnknownValueError:
            print("[Oídos]: No se entendió lo que dijiste.")
            self.no_entendido.emit()
        except sr.RequestError as e:
            print(f"[Oídos]: Error de conexión con el servicio de voz: {e}")
            self.error.emit("Sin conexión para reconocer tu voz.")
        except Exception as e:
            print(f"[Oídos]: Error con el micrófono: {e}")
            self.error.emit(str(e))
        finally:
            self._escuchando = False

    def _grabar_frase(
        self,
        espera_inicio: float = 5.0,
        silencio_fin: float = 1.1,
        duracion_max: float = 8.0,
    ) -> bytes:
        """Calibra el ruido ambiente, graba tu voz y corta al detectar silencio."""
        bloques = []
        pre_buffer = []
        hablando = False
        t_inicio = time.monotonic()
        t_habla = None
        t_ultimo_sonido = None

        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOQUE_FRAMES,
        ) as stream:
            # 1. Calibración rápida de ruido de fondo (~0.4s)
            niveles_base = []
            for _ in range(4):
                data, _ = stream.read(BLOQUE_FRAMES)
                niveles_base.append(_calcular_rms(bytes(data)))
            ruido_base = sum(niveles_base) / len(niveles_base)
            umbral = max(250.0, ruido_base * 1.8 + 80.0)
            print(f"[Oídos]: Escuchando... (umbral={umbral:.0f})")

            # 2. Espera voz y graba hasta detectar silencio
            while True:
                data, _ = stream.read(BLOQUE_FRAMES)
                bloque = bytes(data)
                rms = _calcular_rms(bloque)
                ahora = time.monotonic()

                if not hablando:
                    pre_buffer.append(bloque)
                    if len(pre_buffer) > 3:
                        pre_buffer.pop(0)

                    if rms > umbral:
                        hablando = True
                        t_habla = ahora
                        t_ultimo_sonido = ahora
                        bloques.extend(pre_buffer)
                    elif ahora - t_inicio >= espera_inicio:
                        return b""
                else:
                    bloques.append(bloque)
                    if rms > umbral:
                        t_ultimo_sonido = ahora

                    if ahora - t_ultimo_sonido >= silencio_fin:
                        break
                    if ahora - t_habla >= duracion_max:
                        break

        return b"".join(bloques)