"""Recording-area frame: a dashed, resizable border with handles, a size toolbar and a
full-screen drag-to-select overlay. All of these windows are kept out of the recording."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QRegion
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSpinBox, QToolButton, QWidget

from . import theme
from .winutil import exclude_from_capture, logical_to_physical, screen_scale_at

M = 6  # margin around the region inside the frame window (handles live here)
HANDLE = 7
CENTER_R = 20
MIN_SIZE = 48

_CURSORS = {
    "tl": Qt.SizeFDiagCursor,
    "br": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor,
    "bl": Qt.SizeBDiagCursor,
    "t": Qt.SizeVerCursor,
    "b": Qt.SizeVerCursor,
    "l": Qt.SizeHorCursor,
    "r": Qt.SizeHorCursor,
    "move": Qt.SizeAllCursor,
}


class RegionFrame(QWidget):
    region_changed = Signal(QRect)  # logical coordinates

    def __init__(self, region: QRect):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.region = QRect(region)
        self.recording = False
        self.snap = False
        self.lock_aspect = False
        self._aspect = region.width() / max(1, region.height())
        self._drag = None
        self._dash = 0
        self._ants = QTimer(self, interval=110, timeout=self._march)
        self._ants.start()
        self.toolbar = RegionToolbar(self)
        self._apply_geometry()

    # -- geometry --------------------------------------------------------------
    def set_region(self, r: QRect, emit=True):
        self.region = QRect(r).normalized()
        if not self.lock_aspect:
            self._aspect = self.region.width() / max(1, self.region.height())
        self._apply_geometry()
        if emit:
            self.region_changed.emit(QRect(self.region))

    def physical_rect(self) -> QRect:
        return logical_to_physical(self.region)

    def _apply_geometry(self):
        self.setGeometry(self.region.adjusted(-M, -M, M, M))
        self._update_mask()
        self.toolbar.sync()
        self.update()

    def _local_region(self):
        return QRect(M, M, self.region.width(), self.region.height())

    def _handles(self):
        r = self._local_region().adjusted(-1, -1, 0, 0)
        cx, cy = r.center().x(), r.center().y()
        pts = {
            "tl": QPoint(r.left(), r.top()),
            "t": QPoint(cx, r.top()),
            "tr": QPoint(r.right() + 1, r.top()),
            "r": QPoint(r.right() + 1, cy),
            "br": QPoint(r.right() + 1, r.bottom() + 1),
            "b": QPoint(cx, r.bottom() + 1),
            "bl": QPoint(r.left(), r.bottom() + 1),
            "l": QPoint(r.left(), cy),
        }
        h = HANDLE // 2
        return {k: QRect(p.x() - h, p.y() - h, HANDLE, HANDLE) for k, p in pts.items()}

    def _center_rect(self):
        c = self._local_region().center()
        return QRect(c.x() - CENTER_R, c.y() - CENTER_R, CENTER_R * 2, CENTER_R * 2)

    def _update_mask(self):
        full = QRegion(self.rect())
        inner = self._local_region().adjusted(4, 4, -4, -4)
        mask = full.subtracted(QRegion(inner)) if inner.isValid() else full
        if not self.recording and inner.width() > CENTER_R * 3 and inner.height() > CENTER_R * 3:
            mask = mask.united(QRegion(self._center_rect(), QRegion.Ellipse))
        self.setMask(mask)

    # -- state -----------------------------------------------------------------
    def set_recording(self, recording: bool):
        self.recording = recording
        self.toolbar.setVisible(not recording and self.isVisible())
        self._update_mask()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)
        if not self.recording:
            self.toolbar.show()

    def hideEvent(self, e):
        self.toolbar.hide()
        super().hideEvent(e)

    def _march(self):
        self._dash = (self._dash + 1) % 8
        self.update()

    # -- painting --------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        r = self._local_region().adjusted(-1, -1, 0, 0)  # line sits just outside the area
        p.setPen(QPen(QColor(255, 255, 255, 230), 1))
        p.drawRect(r)
        pen = QPen(theme.RED if self.recording else QColor(0, 0, 0), 1, Qt.CustomDashLine)
        pen.setDashPattern([4, 4])
        pen.setDashOffset(self._dash)
        p.setPen(pen)
        p.drawRect(r)
        if self.recording:
            return
        for hr in self._handles().values():
            p.fillRect(hr, theme.FACE)
            p.setPen(QColor(0, 0, 0))
            p.drawRect(hr.adjusted(0, 0, -1, -1))
        if self.mask().contains(self._center_rect().center()):
            p.setRenderHint(QPainter.Antialiasing)
            c = self._center_rect()
            p.setPen(QPen(QColor(0, 0, 0, 160), 1))
            p.setBrush(QColor(212, 208, 200, 200))
            p.drawEllipse(c.adjusted(1, 1, -1, -1))
            p.setPen(QPen(QColor(0, 0, 0), 1.6))
            cx, cy, a = c.center().x(), c.center().y(), 10
            p.drawLine(cx - a, cy, cx + a, cy)
            p.drawLine(cx, cy - a, cx, cy + a)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                tip = QPoint(cx + dx * a, cy + dy * a)
                p.drawLine(tip, tip - QPoint(dx * 3 + dy * 3, dy * 3 + dx * 3))
                p.drawLine(tip, tip - QPoint(dx * 3 - dy * 3, dy * 3 - dx * 3))

    # -- interaction -----------------------------------------------------------
    def _hit(self, pos):
        if self.recording:
            return None
        for k, hr in self._handles().items():
            if hr.adjusted(-2, -2, 2, 2).contains(pos):
                return k
        return "move"

    def mouseMoveEvent(self, e):
        if self._drag is None:
            hit = self._hit(e.position().toPoint())
            self.setCursor(_CURSORS.get(hit, Qt.ArrowCursor))
            return
        kind, start_global, start_rect = self._drag
        d = e.globalPosition().toPoint() - start_global
        r = QRect(start_rect)
        if kind == "move":
            r.translate(d)
            r = self._snap_move(r)
        else:
            if "l" in kind:
                r.setLeft(min(r.left() + d.x(), r.right() - MIN_SIZE))
            if "r" in kind:
                r.setRight(max(r.right() + d.x(), r.left() + MIN_SIZE))
            if "t" in kind:
                r.setTop(min(r.top() + d.y(), r.bottom() - MIN_SIZE))
            if "b" in kind:
                r.setBottom(max(r.bottom() + d.y(), r.top() + MIN_SIZE))
            r = self._snap_edges(r, kind)
            if self.lock_aspect:
                r = self._keep_aspect(r, kind)
        self.set_region(r)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.recording:
            self._drag = (
                self._hit(e.position().toPoint()),
                e.globalPosition().toPoint(),
                QRect(self.region),
            )

    def mouseReleaseEvent(self, _):
        self._drag = None

    def _keep_aspect(self, r, kind):
        if kind in ("t", "b"):
            r.setWidth(round(r.height() * self._aspect))
        else:
            h = round(r.width() / self._aspect)
            if "t" in kind:
                r.setTop(r.bottom() - h + 1)
            else:
                r.setHeight(h)
        return r

    def _screen_rect(self, r):
        s = QGuiApplication.screenAt(r.center()) or QGuiApplication.primaryScreen()
        return s.geometry()

    def _snap_move(self, r, tol=12):
        if not self.snap:
            return r
        g = self._screen_rect(r)
        if abs(r.left() - g.left()) < tol:
            r.moveLeft(g.left())
        if abs(r.right() - g.right()) < tol:
            r.moveRight(g.right())
        if abs(r.top() - g.top()) < tol:
            r.moveTop(g.top())
        if abs(r.bottom() - g.bottom()) < tol:
            r.moveBottom(g.bottom())
        return r

    def _snap_edges(self, r, kind, tol=12):
        if not self.snap:
            return r
        g = self._screen_rect(r)
        if "l" in kind and abs(r.left() - g.left()) < tol:
            r.setLeft(g.left())
        if "r" in kind and abs(r.right() - g.right()) < tol:
            r.setRight(g.right())
        if "t" in kind and abs(r.top() - g.top()) < tol:
            r.setTop(g.top())
        if "b" in kind and abs(r.bottom() - g.bottom()) < tol:
            r.setBottom(g.bottom())
        return r


class RegionToolbar(QWidget):
    """Width x height (physical pixels) and aspect lock, pinned to the frame's top-left."""

    def __init__(self, frame: RegionFrame):
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.frame = frame
        self._syncing = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 4, 5, 4)
        lay.setSpacing(4)
        self.w = QSpinBox()
        self.h = QSpinBox()
        for sb in (self.w, self.h):
            sb.setRange(MIN_SIZE, 16384)
            sb.setFixedWidth(64)
            sb.setAlignment(Qt.AlignRight)
            sb.setKeyboardTracking(False)
            sb.valueChanged.connect(self._edited)
        x = QLabel("x")
        lay.addWidget(self.w)
        lay.addWidget(x)
        lay.addWidget(self.h)
        self.lock = QToolButton()
        self.lock.setCheckable(True)
        self.lock.setAutoRaise(True)
        self.lock.setIconSize(QSize(16, 16))
        self.lock.setToolTip("Lock aspect ratio")
        self.lock.toggled.connect(self._lock_toggled)
        self._lock_toggled(False)
        lay.addWidget(self.lock)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.FACE)
        theme.draw_bevel(p, self.rect(), raised=True)

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)

    def _lock_toggled(self, on):
        self.lock.setIcon(theme.glyph_icon("lock" if on else "unlock", 32))
        self.frame.lock_aspect = on
        if on:
            r = self.frame.region
            self.frame._aspect = r.width() / max(1, r.height())

    def sync(self):
        self._syncing = True
        phys = self.frame.physical_rect()
        self.w.setValue(phys.width())
        self.h.setValue(phys.height())
        self._syncing = False
        self.adjustSize()
        r = self.frame.region
        self.move(r.left() + 6, r.top() + 6)

    def _edited(self):
        if self._syncing:
            return
        scale = screen_scale_at(self.frame.region.center())
        r = QRect(self.frame.region)
        w = round(self.w.value() / scale)
        h = round(self.h.value() / scale)
        if self.frame.lock_aspect:
            if self.sender() is self.w:
                h = round(w / self.frame._aspect)
            else:
                w = round(h * self.frame._aspect)
        r.setSize(QSize(w, h))
        self.frame.set_region(r)


class SelectOverlay(QWidget):
    """Dimmed screen overlay: drag a rectangle, or click to take the whole screen. Esc cancels."""

    selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self, screen):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self._start = None
        self._cur = None

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)
        self.activateWindow()
        self.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._start = self._cur = e.position().toPoint()
        elif e.button() == Qt.RightButton:
            self.cancelled.emit()

    def mouseMoveEvent(self, e):
        self._cur = e.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._start is None:
            return
        r = QRect(self._start, e.position().toPoint()).normalized()
        if r.width() < 8 or r.height() < 8:
            r = self.rect()  # a plain click selects the whole screen
        self.selected.emit(r.translated(self.geometry().topLeft()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        f = QFont(self.font())
        f.setPointSize(11)
        p.setFont(f)
        if self._start is not None and self._cur is not None:
            r = QRect(self._start, self._cur).normalized()
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(r, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.fillRect(r, QColor(255, 255, 255, 1))  # keep the hole clickable
            pen = QPen(Qt.black, 1, Qt.DashLine)
            p.setPen(QPen(Qt.white, 1))
            p.drawRect(r)
            p.setPen(pen)
            p.drawRect(r)
            phys = logical_to_physical(r.translated(self.geometry().topLeft()))
            text = f" {phys.width()} x {phys.height()} "
            tr = p.fontMetrics().boundingRect(text).adjusted(-4, -3, 4, 3)
            tr.moveTopLeft(r.bottomRight() + QPoint(-tr.width(), 6))
            p.fillRect(tr, theme.FACE)
            p.setPen(Qt.black)
            p.drawRect(tr.adjusted(0, 0, -1, -1))
            p.drawText(tr, Qt.AlignCenter, text)
        else:
            text = "Drag to select the recording area  -  click for full screen  -  Esc to cancel"
            tr = p.fontMetrics().boundingRect(text).adjusted(-12, -8, 12, 8)
            tr.moveCenter(QPoint(self.width() // 2, 60))
            p.fillRect(tr, theme.FACE)
            theme.draw_bevel(p, tr, raised=True)
            p.setPen(Qt.black)
            p.drawText(tr, Qt.AlignCenter, text)


class AreaPicker:
    """Shows a SelectOverlay on every screen; calls back with the chosen logical rect or None."""

    def __init__(self, callback):
        self.callback = callback
        self.overlays = []
        for screen in QGuiApplication.screens():
            o = SelectOverlay(screen)
            o.selected.connect(self._done)
            o.cancelled.connect(lambda: self._done(None))
            self.overlays.append(o)
        for o in self.overlays:
            o.show()
        under = QGuiApplication.screenAt(QCursor.pos())
        for o in self.overlays:
            if under and o.geometry() == under.geometry():
                o.activateWindow()

    def _done(self, rect):
        for o in self.overlays:
            o.close()
            o.deleteLater()
        self.overlays = []
        self.callback(rect)
