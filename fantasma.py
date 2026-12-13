"""
jarvis.py - Fantasmita mago kawaii para escritorio (solo PyQt6 + QPainter).

Controles:
  - Clic izquierdo ........ reacciona (emite la señal `clicado`)
  - Clic rápido repetido .. se sorprende y luego se molesta tiernamente
  - Arrastrar ............. lo mueves por la pantalla; al soltar rebota
  - Mantener clic derecho . se cierra (aparece un anillo de progreso)
  - Teclas 1-4 (demo) ..... reposo / escuchando / pensando / hablando

API para tu IA:
    fantasma.set_estado("reposo" | "escuchando" | "pensando" | "hablando")
    fantasma.clicado.connect(tu_funcion)   # clic normal, sin arrastrar
"""

import sys
import math
import random
from time import perf_counter

from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QPainterPath,
    QRadialGradient, QLinearGradient, QPolygonF,
)

# ───────────────────────── Paleta ─────────────────────────
C_CONTORNO = QColor("#6E6A72")      # gris oscuro suave
C_CUERPO = QColor("#FFFFFF")
C_CUERPO_SOMBRA = QColor(241, 236, 240)
C_SOMBRERO = QColor("#7C7881")
C_SOMBRERO_LINEA = QColor("#625E67")
C_OJOS = QColor("#38343C")
C_ESTRELLA = QColor(255, 238, 150)
C_BRILLO = QColor(255, 226, 90)

ESTADOS = ("reposo", "escuchando", "pensando", "hablando")

# Tamaño de la ventana y de la escala del dibujo
ANCHO, ALTO = 300, 320
ORIGEN = QPointF(150, 172)
ESC = 1.35

# Reacciones temporales: nombre -> (ojos, boca, rubor, duración, siguiente)
REACCIONES = {
    "click":       ("ring",  "w",    1.6, 0.70, None),        # °w°
    "sorpresa":    ("big",   "o",    1.2, 1.10, None),        # 0.0 / °o°
    "molesto":     ("arrow", "w",    1.8, 1.40, "puchero"),   # >w<
    "puchero":     ("line",  "nose", 1.7, 1.80, None),        # -.-
    "soltado":     ("big",   "w",    1.5, 0.90, None),        # 0w0
    "feliz":       ("happy", "w",    1.5, 1.20, None),        # ^w^
    "arrastrando": ("ring",  "o",    1.0, 0.0,  None),        # °o°
    "cerrando":    ("arrow", "o",    0.8, 0.0,  None),        # >o<
}


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def lapiz(color, ancho):
    return QPen(color, ancho, Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


class Resorte:
    """Resorte amortiguado: da movimiento elástico y natural."""

    def __init__(self, k, c, x=0.0):
        self.k, self.c = k, c
        self.x = x
        self.v = 0.0
        self.objetivo = x

    def paso(self, dt):
        n = int(dt / 0.008) + 1
        h = dt / n
        for _ in range(n):
            a = self.k * (self.objetivo - self.x) - self.c * self.v
            self.v += a * h
            self.x += self.v * h
        return self.x


class Fantasma(QWidget):
    clicado = pyqtSignal()   # clic normal (sin arrastrar)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize(ANCHO, ALTO)

        # Estado lógico
        self._estado = "reposo"
        self._estado_t0 = 0.0

        # Tiempo
        self.t = 0.0
        self._ult = perf_counter()

        # Resortes (movimiento secundario)
        self.sq = Resorte(260, 12)     # squash & stretch
        self.tilt = Resorte(170, 14)   # inclinación del cuerpo
        self.varita = Resorte(120, 7)  # ángulo de la varita
        self.sombrero = Resorte(150, 9)
        self.hop = Resorte(220, 10)    # saltito vertical

        # Animación
        self.brillo = 0.0              # brillo de la estrella
        self.rot_estrella = 0.0
        self.look = [0.0, 0.0]         # hacia dónde miran los ojos
        self._parp_t0 = None
        self._parp_prox = 2.0
        self._abierto = 1.0
        self._prox_feliz = random.uniform(8, 14)

        # Interacción
        self._offset = None
        self._press_pos = None
        self._dragging = False
        self._clicks = []
        self._reac = None
        self._reac_fin = 0.0
        self._cierre_ini = None
        self._cierre_prog = 0.0
        self._ult_x = 0
        self._vx = 0.0

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    # ─────────────────────── API pública ───────────────────────
    @property
    def estado(self) -> str:
        return self._estado

    def set_estado(self, estado: str):
        """Cambia el estado: 'reposo', 'escuchando', 'pensando' o 'hablando'."""
        estado = str(estado).strip().lower()
        if estado not in ESTADOS:
            raise ValueError(f"Estado inválido: {estado!r}. Usa uno de {ESTADOS}")
        if estado != self._estado:
            self._estado = estado
            self._estado_t0 = self.t

    # ─────────────────────── Lógica / animación ───────────────────────
    def _reaccionar(self, nombre):
        _, _, _, dur, _ = REACCIONES[nombre]
        self._reac = nombre
        self._reac_fin = self.t + dur if dur > 0 else float("inf")
        if nombre == "click":
            self.sq.x = 0.13
        elif nombre == "sorpresa":
            self.sq.x = -0.16
            self.hop.v = -150
        elif nombre == "soltado":
            self.sq.x = -0.10
            self.hop.v = -170
        elif nombre == "molesto":
            self.sq.x = 0.10

    def _tick(self):
        ahora = perf_counter()
        dt = clamp(ahora - self._ult, 0.001, 0.05)
        self._ult = ahora
        self.t += dt
        t = self.t

        # Fin de reacciones temporales
        if self._reac and t >= self._reac_fin and not self._dragging \
                and self._cierre_ini is None:
            sig = REACCIONES[self._reac][4]
            self._reac = None
            if sig:
                self._reaccionar(sig)

        # Felicidad espontánea en reposo
        if (self._estado == "reposo" and not self._reac and not self._dragging
                and t >= self._prox_feliz):
            self._reaccionar("feliz")
            self._prox_feliz = t + random.uniform(9, 16)

        # Parpadeo
        if self._parp_t0 is None and t >= self._parp_prox:
            self._parp_t0 = t
        if self._parp_t0 is not None:
            d = (t - self._parp_t0) / 0.16
            if d >= 1:
                self._parp_t0 = None
                doble = random.random() < 0.2
                self._parp_prox = t + (0.25 if doble else random.uniform(2.5, 5.5))
                self._abierto = 1.0
            else:
                self._abierto = abs(2 * d - 1)

        # Velocidad de la ventana (para inclinación al arrastrar)
        x = self.x()
        vx = (x - self._ult_x) / dt
        self._ult_x = x
        self._vx = lerp(self._vx, vx, 0.35)
        arrastre = clamp(self._vx * 0.012, -14, 14) if self._dragging else 0.0

        # Objetivos de los resortes
        inclina = math.sin(t * 1.1) * 1.6 + arrastre
        if self._estado == "escuchando":
            inclina += 6 + math.sin(t * 2.4) * 1.5
        self.tilt.objetivo = inclina

        self.brillo += ((1.0 if self._estado == "pensando"
                         else 0.2 if self._estado == "hablando" else 0.0)
                        - self.brillo) * min(1.0, dt * 6)
        self.rot_estrella += dt * 160 * self.brillo

        self.varita.objetivo = (-4 + math.sin(t * 2.3) * 5 - arrastre * 1.3
                                + self.brillo * math.sin(t * 7) * 6)
        self.sombrero.objetivo = -arrastre * 0.7 + math.sin(t * 1.4 + 1) * 1.3
        if not self._dragging:
            self.sq.objetivo = 0.0

        # Hacia dónde miran
        objetivo_look = (-3.0, -3.5) if self._estado == "pensando" else (0.0, 0.0)
        for i in range(2):
            self.look[i] = lerp(self.look[i], objetivo_look[i], min(1.0, dt * 8))

        for r in (self.sq, self.tilt, self.varita, self.sombrero, self.hop):
            r.paso(dt)

        # Cierre con clic derecho sostenido
        if self._cierre_ini is not None:
            self._cierre_prog = clamp((t - self._cierre_ini) / 0.8, 0, 1)
            if self._cierre_prog >= 1:
                QApplication.quit()
                return
        else:
            self._cierre_prog = 0.0

        self.update()

    def _cara(self):
        """Devuelve (ojos, boca, rubor, mirada) según el contexto actual."""
        if self._cierre_ini is not None:
            o, b, r, _, _ = REACCIONES["cerrando"]
            return o, b, r
        if self._dragging:
            o, b, r, _, _ = REACCIONES["arrastrando"]
            return o, b, r
        if self._reac:
            o, b, r, _, _ = REACCIONES[self._reac]
            return o, b, r
        if self._estado == "escuchando":
            return "bigdot", "nose", 1.2
        if self._estado == "pensando":
            return "dot", "nose", 1.0
        if self._estado == "hablando":
            return "dot", "open", 1.2
        return "dot", "nose", 1.0       # reposo: • . •

    # ─────────────────────── Dibujo ───────────────────────
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t = self.t

        # Anillo de progreso al mantener clic derecho
        if self._cierre_prog > 0:
            p.setPen(lapiz(QColor(235, 150, 160, 200), 5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(12, 22, 276, 276), 90 * 16,
                      int(-self._cierre_prog * 360 * 16))
            p.setOpacity(1 - 0.45 * self._cierre_prog)

        p.translate(ORIGEN)
        p.scale(ESC, ESC)

        bob = math.sin(t * 1.8) * 4.5 + math.sin(t * 0.7) * 1.2
        hop = self.hop.x
        shake = 0.0
        if self._reac == "molesto":
            resto = clamp((self._reac_fin - t) / 1.4, 0, 1)
            shake = math.sin(t * 55) * 2.5 * resto

        self._dibujar_sombra(p, bob + hop)

        p.save()
        p.translate(shake, bob + hop)
        # Inclinación y squash/stretch desde los "pies"
        p.translate(0, 62)
        p.rotate(self.tilt.x)
        p.scale(1 + self.sq.x + math.sin(t * 1.8) * 0.01,
                1 - self.sq.x - math.sin(t * 1.8) * 0.01)
        p.translate(0, -62)

        self._brazo_derecho(p)
        self._varita_dibujar(p)
        self._cuerpo(p)
        self._mano_izquierda(p)
        self._cara_dibujar(p)
        self._sombrero_dibujar(p)
        self._extras(p)
        p.restore()
        p.end()

    def _dibujar_sombra(self, p, altura):
        s = 1 + altura * 0.025
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(90, 70, 90, 38))
        p.drawEllipse(QPointF(0, 90), 40 * s, 7 * s)

    # --- Cuerpo ---
    def _path_cuerpo(self):
        t = self.t
        p = QPainterPath()
        p.moveTo(-58, 30)
        p.cubicTo(-64, -20, -40, -58, 0, -58)
        p.cubicTo(40, -58, 64, -20, 58, 30)
        p.quadTo(64, 46, 58, 60)
        n = 6
        ancho = 116 / n
        for i in range(n):
            xf = 58 - ancho * (i + 1)
            xm = 58 - ancho * (i + 0.5)
            cy = 62 + (16 if i % 2 == 0 else -12) + math.sin(t * 2.6 + i * 1.3) * 3.5
            yf = 62 + math.sin(t * 2.2 + i) * 1.5
            p.quadTo(xm, cy, xf, yf)
        p.quadTo(-64, 46, -58, 30)
        p.closeSubpath()
        return p

    def _cuerpo(self, p):
        g = QLinearGradient(0, -50, 0, 75)
        g.setColorAt(0.0, C_CUERPO)
        g.setColorAt(0.7, C_CUERPO)
        g.setColorAt(1.0, C_CUERPO_SOMBRA)
        p.setPen(lapiz(C_CONTORNO, 3.4))
        p.setBrush(QBrush(g))
        p.drawPath(self._path_cuerpo())

    # --- Bracitos ---
    def _brazo_derecho(self, p):
        t = self.t
        ola = math.sin(t * 3.0) * 10
        if self._estado == "escuchando":
            ola = math.sin(t * 5.0) * 6 - 8
        p.save()
        p.translate(54, 4)
        p.rotate(ola)
        p.setPen(lapiz(C_CONTORNO, 3.2))
        p.setBrush(C_CUERPO)
        p.drawEllipse(QPointF(12, -12), 10, 9)
        p.restore()

    def _mano_izquierda(self, p):
        p.setPen(lapiz(C_CONTORNO, 3.2))
        p.setBrush(C_CUERPO)
        p.drawEllipse(QPointF(-64, -4), 10, 9.5)

    # --- Varita + estrella ---
    def _varita_dibujar(self, p):
        p.save()
        p.translate(-62, -4)
        p.rotate(self.varita.x)
        p.setPen(lapiz(C_CONTORNO, 3.4))
        p.drawLine(QPointF(0, 8), QPointF(0, -76))

        centro = QPointF(0, -85)
        b = self.brillo
        pulso = 1 + 0.12 * b * math.sin(self.t * 8) + 0.04 * math.sin(self.t * 3)

        if b > 0.02:
            r = (30 + 8 * math.sin(self.t * 6)) * (0.6 + b * 0.6)
            g = QRadialGradient(centro, r)
            g.setColorAt(0.0, QColor(255, 235, 110, int(190 * b)))
            g.setColorAt(1.0, QColor(255, 226, 90, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(centro, r, r)

        p.save()
        p.translate(centro)
        p.rotate(self.rot_estrella)
        p.scale(pulso, pulso)
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rad = 13 if i % 2 == 0 else 5.8
            pts.append(QPointF(math.cos(ang) * rad, math.sin(ang) * rad))
        p.setPen(lapiz(C_CONTORNO, 2.6))
        p.setBrush(C_BRILLO if b > 0.5 else C_ESTRELLA)
        p.drawPolygon(QPolygonF(pts))
        p.restore()

        # Destellos orbitando
        if b > 0.05:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 230, 120, int(230 * min(1, b * 1.5))))
            for i in range(4):
                ang = self.t * 2.2 + i * math.pi / 2
                rr = 25 + 4 * math.sin(self.t * 5 + i)
                sx = centro.x() + math.cos(ang) * rr
                sy = centro.y() + math.sin(ang) * rr
                s = 3.6 * (0.5 + 0.5 * math.sin(self.t * 7 + i * 1.7)) * b
                brillito = QPainterPath()
                brillito.moveTo(sx, sy - s)
                brillito.quadTo(sx, sy, sx + s, sy)
                brillito.quadTo(sx, sy, sx, sy + s)
                brillito.quadTo(sx, sy, sx - s, sy)
                brillito.quadTo(sx, sy, sx, sy - s)
                p.drawPath(brillito)
        p.restore()

    # --- Cara (kaomoji) ---
    def _cara_dibujar(self, p):
        ojos, boca, rubor = self._cara()

        # Mejillas
        for lado in (-1, 1):
            c = QPointF(lado * 37, 3)
            g = QRadialGradient(c, 13)
            g.setColorAt(0.0, QColor(255, 150, 150, int(clamp(105 * rubor, 0, 255))))
            g.setColorAt(1.0, QColor(255, 150, 150, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, 13, 11)

        self._ojos(p, ojos)
        self._boca(p, boca)

    def _ojos(self, p, tipo):
        ab = self._abierto
        lx, ly = self.look
        for lado in (-1, 1):
            cx = lado * 22 + lx
            cy = -12 + ly
            if tipo == "dot":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(C_OJOS)
                p.drawEllipse(QPointF(cx, cy), 4.8, max(1.2, 5.4 * ab))
            elif tipo == "ring":
                p.setPen(lapiz(C_OJOS, 2.4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), 5.6, max(1.0, 5.6 * ab))
            elif tipo in ("big", "bigdot"):
                p.setPen(lapiz(C_OJOS, 2.4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), 7.2, max(1.0, 7.2 * ab))
                if tipo == "bigdot":
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(C_OJOS)
                    p.drawEllipse(QPointF(cx, cy), 3.0, max(0.8, 3.0 * ab))
            elif tipo == "arrow":
                s = -lado
                p.setPen(lapiz(C_OJOS, 2.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolyline(QPolygonF([
                    QPointF(cx - s * 5, cy - 5),
                    QPointF(cx + s * 4, cy),
                    QPointF(cx - s * 5, cy + 5),
                ]))
            elif tipo == "line":
                p.setPen(lapiz(C_OJOS, 2.8))
                p.drawLine(QPointF(cx - 5.5, cy), QPointF(cx + 5.5, cy))
            elif tipo == "happy":
                p.setPen(lapiz(C_OJOS, 2.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                arco = QPainterPath()
                arco.moveTo(cx - 5.5, cy + 2.5)
                arco.quadTo(cx, cy - 7, cx + 5.5, cy + 2.5)
                p.drawPath(arco)

    def _boca(self, p, tipo):
        if tipo == "nose":          # puntito como en la ilustración
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(C_OJOS)
            p.drawEllipse(QPointF(0, -1), 1.5, 1.5)
        elif tipo == "w":
            p.setPen(lapiz(C_OJOS, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            w = QPainterPath()
            w.moveTo(-5.5, -1)
            w.quadTo(-2.75, 5, 0, -1)
            w.quadTo(2.75, 5, 5.5, -1)
            p.drawPath(w)
        elif tipo == "o":
            p.setPen(lapiz(C_OJOS, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 2), 3.2, 3.6)
        elif tipo == "line":
            p.setPen(lapiz(C_OJOS, 2.2))
            p.drawLine(QPointF(-3, 2), QPointF(3, 2))
        elif tipo == "open":        # hablando
            t = self.t
            m = 0.55 * abs(math.sin(t * 9)) + 0.45 * abs(math.sin(t * 13 + 1.0))
            ry = 1.5 + 4.2 * m
            rx = 3.4 + 1.6 * m
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(C_OJOS)
            p.drawEllipse(QPointF(0, 1.5 + ry * 0.5), rx, ry)
            p.setBrush(QColor(255, 150, 160))
            p.drawEllipse(QPointF(0, 1.5 + ry * 0.5 + ry * 0.45), rx * 0.55, ry * 0.4)

    # --- Sombrero ---
    def _sombrero_dibujar(self, p):
        p.save()
        p.translate(0, -44)
        p.rotate(self.sombrero.x)
        p.translate(0, 44)

        cono = QPainterPath()
        cono.moveTo(-36, -42)
        cono.cubicTo(-24, -58, -12, -82, -4, -104)
        cono.cubicTo(4, -112, 18, -110, 24, -98)
        cono.cubicTo(22, -92, 18, -90, 18, -88)
        cono.cubicTo(28, -76, 36, -58, 44, -38)
        cono.closeSubpath()

        ala = QPainterPath()
        ala.moveTo(-64, -38)
        ala.cubicTo(-36, -56, 34, -52, 70, -26)
        ala.cubicTo(34, -34, -34, -28, -64, -38)
        ala.closeSubpath()

        p.setPen(lapiz(C_SOMBRERO_LINEA, 3.0))
        p.setBrush(C_SOMBRERO)
        p.drawPath(cono)
        p.drawPath(ala)
        p.restore()

    # --- Extras por estado (ondas al escuchar, puntitos al pensar) ---
    def _extras(self, p):
        t = self.t
        if self._estado == "escuchando" and not self._reac and not self._dragging:
            p.setBrush(Qt.BrushStyle.NoBrush)
            for k in range(3):
                a = 0.5 + 0.5 * math.sin(t * 6 - k * 1.2)
                p.setPen(lapiz(QColor(142, 138, 147, int(60 + 180 * a)), 2.5))
                r = 20 + k * 9
                p.drawArc(QRectF(66 - r, -10 - r, 2 * r, 2 * r),
                          -35 * 16, 70 * 16)
        elif self._estado == "pensando" and not self._reac and not self._dragging:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(3):
                salto = max(0.0, math.sin(t * 5 - i * 0.9))
                p.setBrush(QColor(142, 138, 147, 230))
                p.drawEllipse(QPointF(48 + i * 13, -78 - salto * 6), 3.2, 3.2)

    # ─────────────────────── Ratón ───────────────────────
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self._cierre_ini = self.t
        elif e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.globalPosition().toPoint()
            self._offset = self._press_pos - self.frameGeometry().topLeft()
            self._dragging = False

    def mouseMoveEvent(self, e):
        if not (e.buttons() & Qt.MouseButton.LeftButton) or self._offset is None:
            return
        pos = e.globalPosition().toPoint()
        if not self._dragging:
            if (pos - self._press_pos).manhattanLength() < 6:
                return
            self._dragging = True
            self._reac = None
            self.sq.objetivo = -0.05     # se estira al levantarlo
        self.move(pos - self._offset)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self._cierre_ini = None
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._dragging:
            self._dragging = False
            self.sq.objetivo = 0.0
            self._reaccionar("soltado")
        elif self._offset is not None:
            self._clic_normal()
        self._offset = None
        self._press_pos = None

    def _clic_normal(self):
        self._clicks = [c for c in self._clicks if self.t - c < 1.6]
        self._clicks.append(self.t)
        n = len(self._clicks)
        if n >= 5:
            self._reaccionar("molesto")
            self._clicks.clear()
        elif n >= 3:
            self._reaccionar("sorpresa")
        else:
            self._reaccionar("click")
        self.clicado.emit()

    # Demo: cambiar de estado con el teclado (puedes borrarlo)
    def keyPressEvent(self, e):
        teclas = {Qt.Key.Key_1: "reposo", Qt.Key.Key_2: "escuchando",
                  Qt.Key.Key_3: "pensando", Qt.Key.Key_4: "hablando"}
        if e.key() in teclas:
            self.set_estado(teclas[e.key()])


if __name__ == "__main__":
    app = QApplication(sys.argv)
    fantasma = Fantasma()

    # Colócalo abajo a la derecha de la pantalla
    area = app.primaryScreen().availableGeometry()
    fantasma.move(area.right() - ANCHO - 20, area.bottom() - ALTO - 10)
    fantasma.show()

    # Ejemplo de conexión para tu IA:
    # fantasma.clicado.connect(lambda: fantasma.set_estado("escuchando"))
    fantasma.clicado.connect(lambda: print("clic normal"))

    sys.exit(app.exec())