"""Classic desktop look: grey 3D chrome, navy gradient title bars, vector icons."""

from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyleFactory,
    QVBoxLayout,
    QWidget,
)

FACE = QColor("#D4D0C8")
LIGHT = QColor("#FFFFFF")
SHADOW = QColor("#808080")
DARK = QColor("#404040")
NAVY = QColor("#0A246A")
NAVY_LIGHT = QColor("#A6CAF0")
INACTIVE = QColor("#808080")
INACTIVE_LIGHT = QColor("#C0C0C0")
DESKTOP = QColor("#3A6EA5")
RED = QColor("#C0201C")

TITLE_H = 22
BORDER = 4


def apply_theme(app: QApplication) -> None:
    app.setStyle(QStyleFactory.create("Windows"))
    pal = QPalette()
    for group in (QPalette.Active, QPalette.Inactive):
        pal.setColor(group, QPalette.Window, FACE)
        pal.setColor(group, QPalette.Button, FACE)
        pal.setColor(group, QPalette.Base, LIGHT)
        pal.setColor(group, QPalette.AlternateBase, QColor("#F0EEE8"))
        pal.setColor(group, QPalette.WindowText, Qt.black)
        pal.setColor(group, QPalette.ButtonText, Qt.black)
        pal.setColor(group, QPalette.Text, Qt.black)
        pal.setColor(group, QPalette.Highlight, NAVY)
        pal.setColor(group, QPalette.HighlightedText, Qt.white)
        pal.setColor(group, QPalette.Light, LIGHT)
        pal.setColor(group, QPalette.Midlight, FACE)
        pal.setColor(group, QPalette.Mid, SHADOW)
        pal.setColor(group, QPalette.Dark, SHADOW)
        pal.setColor(group, QPalette.Shadow, DARK)
        pal.setColor(group, QPalette.ToolTipBase, QColor("#FFFFE1"))
        pal.setColor(group, QPalette.ToolTipText, Qt.black)
    pal.setColor(QPalette.Disabled, QPalette.WindowText, SHADOW)
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, SHADOW)
    pal.setColor(QPalette.Disabled, QPalette.Text, SHADOW)
    pal.setColor(QPalette.Disabled, QPalette.Light, LIGHT)
    pal.setColor(QPalette.Disabled, QPalette.Window, FACE)
    pal.setColor(QPalette.Disabled, QPalette.Button, FACE)
    pal.setColor(QPalette.Disabled, QPalette.Base, FACE)
    app.setPalette(pal)
    font = QFont("Tahoma", 9)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)
    app.setStyleSheet("""
        QGroupBox { font-weight: normal; }
        QToolTip { border: 1px solid black; padding: 2px; }
        QLabel#hint { color: #404040; }
        QLabel#heading { font-weight: bold; }
        QFrame#statusPanel { border: 1px solid; border-color: #808080 #FFFFFF #FFFFFF #808080; }
        """)


# ----------------------------------------------------------------------------- drawing helpers
def draw_bevel(p: QPainter, r: QRect, raised=True, outer_only=False):
    """Two-pixel classic 3D edge inside rect r."""
    tl_out, br_out = (FACE, DARK) if raised else (SHADOW, LIGHT)
    tl_in, br_in = (LIGHT, SHADOW) if raised else (DARK, FACE)
    x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
    p.setPen(tl_out)
    p.drawLine(x1, y1, x2 - 1, y1)
    p.drawLine(x1, y1, x1, y2 - 1)
    p.setPen(br_out)
    p.drawLine(x1, y2, x2, y2)
    p.drawLine(x2, y1, x2, y2)
    if outer_only:
        return
    p.setPen(tl_in)
    p.drawLine(x1 + 1, y1 + 1, x2 - 2, y1 + 1)
    p.drawLine(x1 + 1, y1 + 1, x1 + 1, y2 - 2)
    p.setPen(br_in)
    p.drawLine(x1 + 1, y2 - 1, x2 - 1, y2 - 1)
    p.drawLine(x2 - 1, y1 + 1, x2 - 1, y2 - 1)


def draw_title_bar(p: QPainter, r: QRect, active=True):
    grad = QLinearGradient(r.topLeft(), r.topRight())
    grad.setColorAt(0.0, NAVY if active else INACTIVE)
    grad.setColorAt(1.0, NAVY_LIGHT if active else INACTIVE_LIGHT)
    p.fillRect(r, grad)


# ----------------------------------------------------------------------------- icons
def _pix(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 32.0, size / 32.0)
    return pm, p


def draw_cap(p: QPainter, show_text=True):
    """The pkcap mark: a navy cap with a small 'PK' on the front panel (32x32 units)."""
    brim = QPainterPath()
    brim.moveTo(15, 22.5)
    brim.cubicTo(20, 19.5, 28.5, 19.5, 31, 23.5)
    brim.cubicTo(28, 26.5, 20, 26.5, 15, 25.5)
    brim.closeSubpath()
    crown = QPainterPath()
    crown.moveTo(1.5, 24)
    crown.cubicTo(1.5, 12, 7, 6.5, 13.5, 6.5)
    crown.cubicTo(20, 6.5, 24.5, 12, 24.5, 23)
    crown.cubicTo(17, 21.5, 9, 22, 1.5, 24)
    crown.closeSubpath()
    p.setPen(QPen(QColor("#000820"), 1.0))
    p.setBrush(QColor("#061848"))
    p.drawPath(brim)
    grad = QLinearGradient(0, 6, 0, 24)
    grad.setColorAt(0, QColor("#2A4A9A"))
    grad.setColorAt(1, NAVY)
    p.setBrush(grad)
    p.drawPath(crown)
    p.setPen(QPen(QColor(255, 255, 255, 70), 0.8))
    p.drawLine(QPointF(13.5, 6.8), QPointF(13.5, 13.2))
    p.setPen(QPen(QColor("#000820"), 0.8))
    p.setBrush(QColor("#2A4A9A"))
    p.drawEllipse(QPointF(13.5, 6.3), 1.6, 1.0)
    if show_text:
        f = QFont("Tahoma", 7)
        f.setBold(True)
        f.setPixelSize(6)
        p.setFont(f)
        p.setPen(Qt.white)
        p.drawText(QRectF(4, 14, 19, 7), Qt.AlignCenter, "PK")


_ICON_PNG = Path(__file__).resolve().parent / "icon.png"


def app_icon() -> QIcon:
    """The PK cap artwork (pkcap/icon.png, made by tools_make_icon.py).

    Falls back to the vector cap drawn by draw_cap() if the file is missing.
    """
    icon = QIcon()
    src = QPixmap(str(_ICON_PNG))
    if not src.isNull():
        for size in (16, 20, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(src.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        return icon
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        pm, p = _pix(size)
        draw_cap(p, show_text=size >= 20)
        p.end()
        icon.addPixmap(pm)
    return icon


def glyph_icon(kind: str, size=32, color=Qt.black) -> QIcon:
    pm, p = _pix(size)
    pen = QPen(QColor(color), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind == "region":
        p.drawLine(9, 3, 9, 23)
        p.drawLine(9, 23, 29, 23)
        p.drawLine(3, 9, 23, 9)
        p.drawLine(23, 9, 23, 29)
    elif kind == "webcam":
        p.drawRoundedRect(QRectF(3, 9, 18, 14), 2, 2)
        p.drawPolygon(
            QPolygonF([QPointF(21, 14), QPointF(29, 10), QPointF(29, 22), QPointF(21, 18)])
        )
    elif kind == "mic":
        p.drawRoundedRect(QRectF(12, 3, 8, 15), 4, 4)
        path = QPainterPath()
        path.moveTo(7, 14)
        path.cubicTo(7, 26, 25, 26, 25, 14)
        p.drawPath(path)
        p.drawLine(16, 23, 16, 29)
        p.drawLine(11, 29, 21, 29)
    elif kind == "speaker":
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(4, 12),
                    QPointF(10, 12),
                    QPointF(17, 5),
                    QPointF(17, 27),
                    QPointF(10, 20),
                    QPointF(4, 20),
                ]
            )
        )
        p.drawArc(QRectF(15, 10, 8, 12), -60 * 16, 120 * 16)
        p.drawArc(QRectF(15, 5, 14, 22), -60 * 16, 120 * 16)
    elif kind == "videos":
        p.drawRect(QRectF(3, 7, 26, 19))
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(13, 11), QPointF(21, 16.5), QPointF(13, 22)]))
    elif kind == "schedule":
        p.drawEllipse(QRectF(4, 4, 24, 24))
        p.drawLine(16, 9, 16, 16)
        p.drawLine(16, 16, 21, 19)
    elif kind == "cursor":
        p.setBrush(Qt.white)
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(8, 3),
                    QPointF(8, 25),
                    QPointF(13, 20),
                    QPointF(17, 29),
                    QPointF(20, 27.5),
                    QPointF(16.5, 19),
                    QPointF(23, 19),
                ]
            )
        )
    elif kind == "record":
        p.setPen(QPen(QColor("#600000"), 1.2))
        p.setBrush(RED)
        p.drawEllipse(QRectF(7, 7, 18, 18))
    elif kind == "stop":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRect(QRectF(8, 8, 16, 16))
    elif kind == "pause":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRect(QRectF(8, 7, 6, 18))
        p.drawRect(QRectF(18, 7, 6, 18))
    elif kind == "play":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(9, 6), QPointF(25, 16), QPointF(9, 26)]))
    elif kind == "restart":
        p.drawArc(QRectF(6, 6, 20, 20), 60 * 16, 280 * 16)
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(19, 2.5), QPointF(25, 8), QPointF(18, 10)]))
    elif kind == "cancel":
        p.drawLine(9, 9, 23, 23)
        p.drawLine(23, 9, 9, 23)
    elif kind == "folder":
        p.setBrush(QColor("#F0D070"))
        p.setPen(QPen(QColor("#806020"), 1.4))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(3, 8),
                    QPointF(12, 8),
                    QPointF(14, 11),
                    QPointF(29, 11),
                    QPointF(29, 26),
                    QPointF(3, 26),
                ]
            )
        )
    elif kind == "lock":
        p.drawRect(QRectF(8, 15, 16, 12))
        p.drawArc(QRectF(11, 5, 10, 14), 0, 180 * 16)
        p.drawLine(11, 12, 11, 15)
        p.drawLine(21, 12, 21, 15)
    elif kind == "unlock":
        p.drawRect(QRectF(8, 15, 16, 12))
        p.drawArc(QRectF(15, 3, 10, 14), 0, 180 * 16)
        p.drawLine(25, 10, 25, 12)
        p.drawLine(15, 10, 15, 15)
    p.end()
    return QIcon(pm)


# ----------------------------------------------------------------------------- window chrome
class CaptionButton(QAbstractButton):
    """Small raised caption button (minimise / close / options)."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(16, 14)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.ArrowCursor)

    def sizeHint(self):
        return QSize(16, 14)

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r, FACE)
        down = self.isDown() or self.isChecked()
        if down:
            p.setPen(DARK)
            p.drawRect(r.adjusted(0, 0, -1, -1))
            p.setPen(SHADOW)
            p.drawLine(1, 1, r.width() - 2, 1)
            p.drawLine(1, 1, 1, r.height() - 2)
        else:
            draw_bevel(p, r, raised=True)
        o = 1 if down else 0
        p.translate(o, o)
        p.setPen(QPen(Qt.black, 1))
        p.setBrush(Qt.black)
        if self.kind == "close":
            p.setPen(QPen(Qt.black, 1.6))
            p.setRenderHint(QPainter.Antialiasing)
            p.drawLine(QPointF(4.5, 3.5), QPointF(10.5, 9.5))
            p.drawLine(QPointF(10.5, 3.5), QPointF(4.5, 9.5))
        elif self.kind == "min":
            p.fillRect(QRect(4, 9, 6, 2), Qt.black)
        elif self.kind == "more":
            for x in (4, 7, 10):
                p.fillRect(QRect(x, 7, 2, 2), Qt.black)


class TitleBar(QWidget):
    def __init__(self, title: str, window, buttons=("min", "close")):
        super().__init__(window)
        self.window_ = window
        self.title = title
        self.active = True
        self.setFixedHeight(TITLE_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 3, 3, 3)
        lay.setSpacing(2)
        lay.addStretch(1)
        self.buttons = {}
        for kind in buttons:
            b = CaptionButton(kind, self)
            if kind == "close":
                lay.addSpacing(2)
            lay.addWidget(b)
            self.buttons[kind] = b
        if "min" in self.buttons:
            self.buttons["min"].clicked.connect(window.showMinimized)
            self.buttons["min"].setToolTip("Minimize")
        if "close" in self.buttons:
            self.buttons["close"].clicked.connect(window.close)
            self.buttons["close"].setToolTip("Close")
        self._icon = app_icon().pixmap(16, 16)

    def set_title(self, title):
        self.title = title
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        draw_title_bar(p, self.rect(), self.active)
        p.drawPixmap(4, (self.height() - 16) // 2, self._icon)
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(Qt.white if self.active else FACE)
        p.drawText(self.rect().adjusted(24, 0, -70, 0), Qt.AlignVCenter | Qt.AlignLeft, self.title)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            handle = self.window_.windowHandle()
            if handle:
                handle.startSystemMove()

    def mouseDoubleClickEvent(self, e):
        e.ignore()


class _ClassicChrome:
    """Shared frameless chrome: raised 3D border plus a gradient title bar."""

    def _init_chrome(self, title, buttons):
        self.setWindowTitle(title)
        self.setWindowIcon(app_icon())
        self.title_bar = TitleBar(title, self, buttons)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(BORDER, BORDER, BORDER, BORDER)
        outer.setSpacing(0)
        outer.addWidget(self.title_bar)
        self.body = QWidget(self)
        outer.addWidget(self.body, 1)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(6, 8, 6, 6)
        self.body_layout.setSpacing(6)

    def _paint_chrome(self):
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r, FACE)
        draw_bevel(p, r, raised=True)

    def _activation(self):
        self.title_bar.active = self.isActiveWindow()
        self.title_bar.update()


class ClassicWindow(QWidget, _ClassicChrome):
    def __init__(self, title="pkcap", buttons=("min", "close"), parent=None, flags=Qt.Window):
        super().__init__(parent, flags | Qt.FramelessWindowHint)
        self._init_chrome(title, buttons)

    def paintEvent(self, _):
        self._paint_chrome()

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange:
            self._activation()
        super().changeEvent(e)


class ClassicDialog(QDialog, _ClassicChrome):
    def __init__(self, title="pkcap", parent=None):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self._init_chrome(title, ("close",))
        self.title_bar.buttons["close"].clicked.disconnect()
        self.title_bar.buttons["close"].clicked.connect(self.reject)

    def paintEvent(self, _):
        self._paint_chrome()

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange:
            self._activation()
        super().changeEvent(e)


class _MessageDialog(ClassicDialog):
    def __init__(self, title, text, kind, buttons, parent):
        super().__init__(title, parent)
        self.choice = None
        row = QHBoxLayout()
        row.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(_message_icon(kind))
        icon.setAlignment(Qt.AlignTop)
        row.addWidget(icon)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setMinimumWidth(300)
        label.setMaximumWidth(520)
        row.addWidget(label, 1)
        self.body_layout.setContentsMargins(14, 14, 14, 10)
        self.body_layout.addLayout(row)
        self.body_layout.addSpacing(8)
        brow = QHBoxLayout()
        brow.addStretch(1)
        for i, name in enumerate(buttons):
            b = QPushButton(name)
            b.setMinimumWidth(75)
            b.clicked.connect(lambda _=False, n=name: self._pick(n))
            if i == 0:
                b.setDefault(True)
            brow.addWidget(b)
        brow.addStretch(1)
        self.body_layout.addLayout(brow)

    def _pick(self, name):
        self.choice = name
        self.accept()


def _message_icon(kind):
    pm, p = _pix(32)
    if kind == "error":
        p.setPen(QPen(QColor("#600000"), 1))
        p.setBrush(QColor("#E02018"))
        p.drawEllipse(QRectF(2, 2, 28, 28))
        p.setPen(QPen(Qt.white, 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(11, 11, 21, 21)
        p.drawLine(21, 11, 11, 21)
    else:
        p.setPen(QPen(QColor("#000060"), 1))
        p.setBrush(QColor("#2050D0"))
        p.drawEllipse(QRectF(2, 2, 28, 28))
        p.setPen(Qt.white)
        f = QFont("Times New Roman")
        f.setBold(True)
        f.setPixelSize(20)
        p.setFont(f)
        p.drawText(QRectF(2, 2, 28, 28), Qt.AlignCenter, "i")
    p.end()
    return pm


def message(parent, title, text, kind="info", buttons=("OK",)):
    dlg = _MessageDialog(title, text, kind, buttons, parent)
    dlg.exec()
    return dlg.choice
