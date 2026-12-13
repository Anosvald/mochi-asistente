import os
import re
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PyQt6.QtCore import QObject, pyqtSignal

from herramientas import DECLARACIONES_HERRAMIENTAS, ejecutar_herramienta


def _ruta_base_app() -> Path:
    """Funciona igual corriendo con Python o empaquetado como .exe."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


load_dotenv(_ruta_base_app() / ".env")

NOMBRE_ASISTENTE = "Mochi"
MODELO = "gemini-4-hydrogen"
TIMEOUT_MS = 20000  # 20 segundos máximo por petición

PERSONALIDAD = f"""
Eres {NOMBRE_ASISTENTE}, un pequeño fantasmita mago que vive flotando en el escritorio de la computadora.
Tu personalidad es tierna, alegre, curiosa y un poco juguetona, pero siempre útil e inteligente cuando te piden ayuda.
Tienes herramientas reales dentro de tu carpeta Mochi-Archivos para leer, crear y modificar archivos de texto/código, PDFs (incluso unirlos o agregar páginas), Word (.docx), Excel (.xlsx) y PowerPoint (.pptx), además de listar y abrir carpetas.
Reglas importantes porque tus respuestas se leerán en voz alta:
- Responde siempre en español natural de México.
- Sé breve y conversacional: máximo 2 o 3 oraciones cortas, salvo que te pidan leer o resumir un documento a detalle.
- Si te piden modificar un PDF existente cambiando texto interno, primero léelo con leer_documento y luego genera el PDF corregido (o agrega una página nueva si solo quieren añadir contenido).
- Cuando crees o edites archivos, solo confirma en voz alta qué hiciste y el nombre del archivo (NUNCA dictes código completo en voz alta).
- NO uses emojis, asteriscos, negritas, guiones de lista ni formato Markdown; escribe solo texto limpio para hablar.
""".strip()


def _limpiar_para_voz(texto: str) -> str:
    texto = re.sub(r"[*_`#]", "", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


class Cerebro(QObject):
    respuesta_lista = pyqtSignal(str)
    error = pyqtSignal(str)
    sin_intentos = pyqtSignal(str)

    def __init__(self, modelo: str = MODELO):
        super().__init__()
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError(
                "No encontré GEMINI_API_KEY. Revisa que exista el archivo .env junto a la app."
            )

        self.modelo = modelo

        # Desactiva reintentos automáticos para avisar de inmediato si ya no hay cuota
        if hasattr(types, "HttpRetryOptions"):
            http_opts = types.HttpOptions(
                timeout=TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=1),
            )
        else:
            http_opts = types.HttpOptions(timeout=TIMEOUT_MS)

        self._client = genai.Client(api_key=api_key, http_options=http_opts)
        self._ultimo_id = None
        self._pensando = False
        self._peticion_id = 0

    @property
    def esta_pensando(self) -> bool:
        return self._pensando

    def cancelar(self):
        """Destraba el estado si el seguro de tiempo se dispara."""
        self._peticion_id += 1
        self._pensando = False

    def reiniciar(self):
        """Olvida la conversación actual y cancela cualquier petición en curso."""
        self.cancelar()
        self._ultimo_id = None

    def pensar(self, mensaje: str):
        if self._pensando or not mensaje.strip():
            return
        self._pensando = True
        self._peticion_id += 1
        pid = self._peticion_id
        threading.Thread(
            target=self._consultar_en_hilo, args=(mensaje, pid), daemon=True
        ).start()

    def _consultar_en_hilo(self, mensaje: str, pid: int):
        try:
            print(f"[Cerebro]: Enviando a {self.modelo}...", flush=True)
            parametros = {
                "model": self.modelo,
                "system_instruction": PERSONALIDAD,
                "input": mensaje,
                "tools": DECLARACIONES_HERRAMIENTAS,
                "generation_config": {
                    "max_output_tokens": 4096,
                    "thinking_level": "low",
                },
            }
            if self._ultimo_id:
                parametros["previous_interaction_id"] = self._ultimo_id

            interaccion = self._client.interactions.create(**parametros)

            # Si Gemini pide usar herramientas (PDF, Word, Excel, PowerPoint, etc.)
            for _ in range(5):
                if pid != self._peticion_id:
                    return
                pasos = (
                    getattr(interaccion, "steps", None)
                    or getattr(interaccion, "outputs", None)
                    or []
                )
                llamadas = [p for p in pasos if getattr(p, "type", None) == "function_call"]
                if not llamadas:
                    break

                resultados = []
                for llamada in llamadas:
                    args = llamada.arguments or {}
                    print(f"[Herramienta]: {llamada.name}({list(args.keys())})", flush=True)
                    salida = ejecutar_herramienta(llamada.name, args)
                    resultados.append(
                        {
                            "type": "function_result",
                            "name": llamada.name,
                            "call_id": llamada.id,
                            "result": salida,
                        }
                    )

                interaccion = self._client.interactions.create(
                    model=self.modelo,
                    system_instruction=PERSONALIDAD,
                    previous_interaction_id=interaccion.id,
                    tools=DECLARACIONES_HERRAMIENTAS,
                    input=resultados,
                    generation_config={
                        "max_output_tokens": 4096,
                        "thinking_level": "low",
                    },
                )

            if pid != self._peticion_id:
                return

            estado = getattr(interaccion, "status", None)
            print(f"[Cerebro]: Respuesta recibida (status={estado})", flush=True)

            if estado == "completed":
                self._ultimo_id = interaccion.id

            texto = _limpiar_para_voz(interaccion.output_text or "")
            if not texto:
                texto = "Listo, ya quedó hecho."

            print(f"[{NOMBRE_ASISTENTE}]: {texto}", flush=True)
            self.respuesta_lista.emit(texto)

        except Exception as e:
            if pid != self._peticion_id:
                return
            detalle = str(e)
            detalle_low = detalle.lower()
            print(f"[Error de Cerebro]: {detalle}", flush=True)
            self._ultimo_id = None

            # 1. Sin intentos / límite de cuota o tokens (Error 429)
            if any(
                p in detalle_low
                for p in ["429", "resource_exhausted", "quota", "rate limit", "too many requests"]
            ):
                self.sin_intentos.emit(
                    "¡Ay no! Ya me quedé sin intentos mágicos por ahora. "
                    "Me voy a cerrar para descansar un ratito, ¡nos vemos luego!"
                )
            # 2. Llave inválida o bloqueada (Error 401 / 403)
            elif any(
                p in detalle_low
                for p in ["401", "403", "api_key", "api key", "permission_denied", "leaked", "unauthenticated"]
            ):
                self.sin_intentos.emit(
                    "¡Uy! Mi llave mágica dejó de funcionar, revísala antes de volver a abrirme. "
                    "Me voy a cerrar por ahora."
                )
            # 3. Se tardó demasiado (Timeout)
            elif any(p in detalle_low for p in ["timeout", "timed out", "deadline"]):
                self.error.emit(
                    "Me tardé demasiado pensando y casi me trabo. Intenta preguntarme otra vez."
                )
            # 4. Cualquier otro error
            else:
                self.error.emit(
                    "Ups, tuve un pequeño problema al hacer eso. Intenta de nuevo."
                )
        finally:
            if pid == self._peticion_id:
                self._pensando = False
