"""
interfaz.py - Piezas de interfaz de Mochi (solo PyQt6, sin imágenes externas):
  - MenuMochi / crear_menu ... menú contextual bonito (clic derecho y bandeja)
  - CajaTexto ................ cajita para escribirle cuando no hay micrófono
  - crear_bandeja ............ icono junto al reloj (botón de salida seguro)
"""

from PyQt6.QtCore import Qt, QRect, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
    QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget,
)

ESTILO_MENU = """
QMenu {
    background-color: #FFF5F3;
    border: 2px solid #E9B8B8;
    border-radius: 14px;
    padding: 6px;
    font-family: 'Segoe UI';
    font-size: 10.5pt;
    color: #5A4E5C;
}
QMenu::item {
    padding: 8px 24px 8px 14px;
    border-radius: 9px;
    margin: 1px 2px;
}
QMenu::item:selected { background-color: #FFD9DE; color: #4A3A4E; }
QMenu::separator { height: 1px; background: #F0CFCF; margin: 5px 10px; }
"""

ESTILO_CAJA = """
QFrame#caja {
    background-color: #FFF5F3;
    border: 2px solid #E9B8B8;
    border-radius: 18px;
}
QLineEdit {
    background: #FFFFFF;
    border: 1.5px solid #F0CFCF;
    border-radius: 12px;
    padding: 7px 12px;
    font-family: 'Segoe UI';
    font-size: 11pt;
    color: #4A3A4E;
    selection-background-color: #FFD9DE;
}
QLineEdit:focus { border-color: #E9A0AA; }
QPushButton {
    background: #FFC9D1;
    border: none;
    border-radius: 12px;
    padding: 7px 14px;
    font-size: 12pt;
    color: #6B4A55;
}
QPushButton:hover { background: #FFB3C0; }
"""


# ───────────────────────── Menú contextual ─────────────────────────
class MenuMochi(QMenu):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(ESTILO_MENU)

    def opcion(self, texto, accion):
        a = self.addAction(texto)
        a.triggered.connect(lambda _checked=False: accion())
        return a


def crear_menu(abrir_carpeta, escribir, reiniciar, salir) -> MenuMochi:
    menu = MenuMochi()
    menu.opcion("📂  Abrir mi carpeta", abrir_carpeta)
    menu.opcion("💬  Escribirle a Mochi", escribir)
    menu.opcion("🔄  Reiniciar conversación", reiniciar)
    menu.addSeparator()
    menu.opcion("👋  Salir (con despedida)", salir)
    return menu


# ───────────────────────── Caja de texto ─────────────────────────
class CajaTexto(QWidget):
    texto_enviado = pyqtSignal(str)

    def __init__(self, esta_ocupado=lambda: False):
        super().__init__(
            None,
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._esta_ocupado = esta_ocupado

        marco = QFrame(self)
        marco.setObjectName("caja")
        sombra = QGraphicsDropShadowEffect(marco)
        sombra.setBlurRadius(18)
        sombra.setOffset(0, 3)
        sombra.setColor(QColor(120, 80, 100, 70))
        marco.setGraphicsEffect(sombra)

        self.entrada = QLineEdit()
        self.entrada.setPlaceholderText("Escríbele a Mochi…")
        self.entrada.setMinimumWidth(260)
        self.entrada.returnPressed.connect(self._enviar)
        boton = QPushButton("➤")
        boton.setCursor(Qt.CursorShape.PointingHandCursor)
        boton.clicked.connect(self._enviar)

        fila = QHBoxLayout(marco)
        fila.setContentsMargins(10, 10, 10, 10)
        fila.setSpacing(8)
        fila.addWidget(self.entrada)
        fila.addWidget(boton)

        externo = QVBoxLayout(self)
        externo.setContentsMargins(12, 10, 12, 14)   # espacio para la sombra
        externo.addWidget(marco)
        self.setStyleSheet(ESTILO_CAJA)

    def _enviar(self):
        texto = self.entrada.text().strip()
        if not texto:
            return
        if self._esta_ocupado():
            self.entrada.setPlaceholderText("Dame un segundito, sigo ocupadita…")
            return
        self.entrada.clear()
        self.entrada.setPlaceholderText("Escríbele a Mochi…")
        self.hide()
        self.texto_enviado.emit(texto)

    def mostrar_cerca(self, ancla: QRect):
        """Se coloca bajo (o sobre) el fantasmita sin salirse de la pantalla."""
        self.adjustSize()
        pantalla = QApplication.screenAt(ancla.center()) or QApplication.primaryScreen()
        area = pantalla.availableGeometry()
        x = ancla.center().x() - self.width() // 2
        y = ancla.bottom() - 40
        if y + self.height() > area.bottom():
            y = ancla.top() + 10 - self.height()
        x = max(area.left(), min(x, area.right() - self.width()))
        y = max(area.top(), min(y, area.bottom() - self.height()))
        self.move(x, y)
        self.show()
        self.activateWindow()
        self.entrada.setFocus()


# ───────────────────────── Icono y bandeja ─────────────────────────
def crear_icono_mochi() -> QIcon:
    """Dibuja un mini fantasmita para el icono de la bandeja."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    contorno = QColor("#6E6A72")
    oscuro = QColor("#7C7881")

    cuerpo = QPainterPath()
    cuerpo.moveTo(12, 52)
    cuerpo.cubicTo(8, 26, 18, 14, 32, 14)
    cuerpo.cubicTo(46, 14, 56, 26, 52, 52)
    cuerpo.quadTo(47, 60, 42, 52)
    cuerpo.quadTo(37, 46, 32, 52)
    cuerpo.quadTo(27, 60, 22, 52)
    cuerpo.quadTo(17, 46, 12, 52)
    cuerpo.closeSubpath()
    p.setPen(QPen(contorno, 3))
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(cuerpo)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 160, 160, 150))
    p.drawEllipse(QRectF(14, 38, 9, 7))
    p.drawEllipse(QRectF(41, 38, 9, 7))
    p.setBrush(QColor("#38343C"))
    p.drawEllipse(QRectF(22, 34, 6, 7))
    p.drawEllipse(QRectF(36, 34, 6, 7))

    sombrero = QPainterPath()
    sombrero.moveTo(21, 27)
    sombrero.lineTo(33, 3)
    sombrero.lineTo(44, 27)
    sombrero.closeSubpath()
    p.setPen(QPen(contorno, 2.5, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(oscuro)
    p.drawPath(sombrero)
    p.drawEllipse(QRectF(10, 22, 44, 10))
    p.end()
    return QIcon(pm)


def crear_bandeja(menu: QMenu, parent=None):
    """Icono junto al reloj de Windows. Devuelve None si no hay bandeja."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    bandeja = QSystemTrayIcon(crear_icono_mochi(), parent)
    bandeja.setToolTip("Mochi")
    bandeja.setContextMenu(menu)
    bandeja.show()
    return bandeja
