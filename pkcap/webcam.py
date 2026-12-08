"""Webcam picture-in-picture: a borderless always-on-top camera window that is recorded
together with the screen. Drag to move, mouse wheel (or drag the corner) to resize."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTransform
from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink
from PySide6.QtWidgets import QWidget

from . import theme

GRIP = 14


def camera_names():
    return [d.description() for d in QMediaDevices.videoInputs()]


class WebcamWindow(QWidget):
    geometry_changed = Signal(QRect)
    failed = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMinimumSize(120, 68)
        self.resize(320, 180)
        self.mirror = False
        self._image = None
        self._camera = None
        self._session = QMediaCaptureSession(self)
        self._sink = QVideoSink(self)
        self._session.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._drag = None
        self._device = ""
        self._hd = False
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("Webcam - drag to move, mouse wheel or corner to resize")

    # -- camera ---------------------------------------------------------------
    def configure(self, device: str, hd: bool, mirror: bool):
        self.mirror = mirror
        if device == self._device and hd == self._hd and self._camera:
            self.update()
            return
        self._device, self._hd = device, hd
        if self.isVisible():
            self._open()

    def _open(self):
        self._close_camera()
        dev = next(
            (d for d in QMediaDevices.videoInputs() if d.description() == self._device), None
        )
        if dev is None:
            inputs = QMediaDevices.videoInputs()
            dev = inputs[0] if inputs else None
        if dev is None:
            self.failed.emit("No webcam found.")
            return
        cam = QCamera(dev)
        target = QSize(1280, 720) if self._hd else QSize(640, 480)
        formats = [f for f in dev.videoFormats() if f.maxFrameRate() >= 24]
        if formats:
            best = min(
                formats,
                key=lambda f: (
                    abs(f.resolution().width() - target.width())
                    + abs(f.resolution().height() - target.height()),
                    -f.maxFrameRate(),
                ),
            )
            cam.setCameraFormat(best)
        cam.errorOccurred.connect(lambda _e, s: self.failed.emit(f"Webcam error: {s}"))
        self._session.setCamera(cam)
        self._camera = cam
        cam.start()

    def _close_camera(self):
        if self._camera:
            self._camera.stop()
            self._session.setCamera(None)
            self._camera.deleteLater()
            self._camera = None
        self._image = None

    def _on_frame(self, frame):
        if frame.isValid():
            self._image = frame.toImage()
            self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._open()

    def hideEvent(self, e):
        self._close_camera()
        super().hideEvent(e)

    # -- painting -------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect()
        p.fillRect(r, Qt.black)
        if self._image is not None and not self._image.isNull():
            img = self._image
            if self.mirror:
                img = img.transformed(QTransform().scale(-1, 1))
            # cover: fill the window, crop the overflow
            s = img.size().scaled(r.size(), Qt.KeepAspectRatioByExpanding)
            target = QRect(QPoint(0, 0), s)
            target.moveCenter(r.center())
            p.drawImage(target, img)
        else:
            p.setPen(QColor("#C0C0C0"))
            f = QFont(self.font())
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, "Starting webcam...")
        p.setPen(QPen(theme.DARK, 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        if self.underMouse():
            g = self._grip()
            p.setPen(QPen(QColor(255, 255, 255, 200), 1))
            for i in range(3, GRIP, 4):
                p.drawLine(g.right() - i, g.bottom(), g.right(), g.bottom() - i)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    # -- interaction ----------------------------------------------------------
    def _grip(self):
        return QRect(self.width() - GRIP, self.height() - GRIP, GRIP, GRIP)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            mode = "resize" if self._grip().contains(e.position().toPoint()) else "move"
            self._drag = (mode, e.globalPosition().toPoint(), self.geometry())

    def mouseMoveEvent(self, e):
        if self._drag is None:
            on_grip = self._grip().contains(e.position().toPoint())
            self.setCursor(Qt.SizeFDiagCursor if on_grip else Qt.SizeAllCursor)
            return
        mode, start, geo = self._drag
        d = e.globalPosition().toPoint() - start
        if mode == "move":
            self.move(geo.topLeft() + d)
        else:
            w = max(self.minimumWidth(), geo.width() + d.x())
            self.resize(w, round(w * 9 / 16))

    def mouseReleaseEvent(self, _):
        if self._drag:
            self._drag = None
            self.geometry_changed.emit(self.geometry())

    def wheelEvent(self, e):
        step = 1.1 if e.angleDelta().y() > 0 else 1 / 1.1
        c = self.geometry().center()
        w = max(self.minimumWidth(), min(1280, round(self.width() * step)))
        self.resize(w, round(w * 9 / 16))
        g = self.geometry()
        g.moveCenter(c)
        self.setGeometry(g)
        self.geometry_changed.emit(self.geometry())
