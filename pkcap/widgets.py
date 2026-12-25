"""Small UI pieces: hotkey field, level meter, recording toolbar, countdown, schedule dialog."""

from PySide6.QtCore import QDateTime, QPoint, QSize, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QDateTimeEdit,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTimeEdit,
    QToolButton,
    QWidget,
)

from . import theme
from .winutil import exclude_from_capture


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class HotkeyEdit(QLineEdit):
    """Click, then press a key combination. Backspace/Delete clears it."""

    changed = Signal(str)

    def __init__(self, text=""):
        super().__init__(text)
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setFixedWidth(150)
        self.setPlaceholderText("None")
        self.setToolTip("Click, then press the new key combination.\nBackspace clears it.")

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._prev = self.text()
        self.setText("")
        self.setPlaceholderText("Press keys...")

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.setPlaceholderText("None")
        if not self.text() and getattr(self, "_prev", None) is not None:
            self.setText(self._prev)
        self._prev = None

    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Backspace, Qt.Key_Delete) and not e.modifiers():
            self._prev = None
            self.setText("")
            self.changed.emit("")
            self.clearFocus()
            return
        if key == Qt.Key_Escape:
            self.clearFocus()
            return
        if key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta, Qt.Key_AltGr):
            return
        mods = e.modifiers()
        parts = []
        if mods & Qt.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.AltModifier:
            parts.append("Alt")
        if mods & Qt.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.MetaModifier:
            parts.append("Win")
        name = QKeySequence(key).toString()
        if not name:
            return
        is_fkey = Qt.Key_F1 <= key <= Qt.Key_F24
        if not parts and not is_fkey:
            return  # plain letters would hijack typing everywhere
        text = "+".join(parts + [name])
        self._prev = None
        self.setText(text)
        self.changed.emit(text)
        self.clearFocus()


class LevelMeter(QWidget):
    """Sunken row of blocks showing the microphone peak, -60 to 0 dBFS."""

    FLOOR = -60.0
    BLOCKS = 30

    def __init__(self):
        super().__init__()
        self.setFixedHeight(14)
        self._db = self.FLOOR

    def set_level(self, db):
        """Jump up at once, fall back gradually."""
        db = max(self.FLOOR, min(0.0, max(db, self._db - 3)))
        if db != self._db:
            self._db = db
            self.update()

    def reset(self):
        self._db = self.FLOOR
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.DARK)
        theme.draw_bevel(p, self.rect(), raised=False)
        inner = self.rect().adjusted(3, 3, -3, -3)
        lit = round((self._db - self.FLOOR) / -self.FLOOR * self.BLOCKS)
        for i in range(lit):
            top_db = self.FLOOR * (1 - (i + 1) / self.BLOCKS)
            color = "#E03020" if top_db > -3 else "#E0C020" if top_db > -10 else "#30B040"
            x0 = inner.left() + i * inner.width() // self.BLOCKS
            x1 = inner.left() + (i + 1) * inner.width() // self.BLOCKS
            p.fillRect(x0, inner.top(), x1 - x0 - 1, inner.height(), QColor(color))


class RecordingToolbar(theme.ClassicWindow):
    """Floating controls shown while recording."""

    pause_clicked = Signal()
    stop_clicked = Signal()
    cancel_clicked = Signal()
    restart_clicked = Signal()

    def __init__(self):
        super().__init__("pkcap", buttons=(), flags=Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.body_layout.setContentsMargins(4, 4, 4, 4)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.dot = QLabel()
        self.dot.setFixedSize(18, 18)
        self.dot.setPixmap(theme.glyph_icon("record").pixmap(16, 16))
        row.addWidget(self.dot)
        self.clock = QLabel("00:00:00")
        f = QFont("Courier New", 11)
        f.setBold(True)
        self.clock.setFont(f)
        self.clock.setObjectName("statusPanel")
        clock_wrap = QWidget()
        cl = QHBoxLayout(clock_wrap)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.clock)
        row.addWidget(clock_wrap)
        row.addSpacing(4)
        self.btn_pause = self._button("pause", "Pause", self.pause_clicked)
        self.btn_stop = self._button("stop", "Stop and save", self.stop_clicked)
        self.btn_restart = self._button("restart", "Restart", self.restart_clicked)
        self.btn_cancel = self._button("cancel", "Discard", self.cancel_clicked)
        for b in (self.btn_pause, self.btn_stop, self.btn_restart, self.btn_cancel):
            row.addWidget(b)
        self.body_layout.addLayout(row)
        self._blink = QTimer(self, interval=600, timeout=self._toggle_dot)
        self._dot_on = True
        self._paused = False

    def _button(self, icon, tip, signal):
        b = QToolButton()
        b.setIcon(theme.glyph_icon(icon, 32, theme.RED if icon == "stop" else Qt.black))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setAutoRaise(False)
        b.setFixedSize(28, 26)
        b.clicked.connect(signal.emit)
        return b

    def _toggle_dot(self):
        self._dot_on = not self._dot_on or self._paused
        self.dot.setVisible(self._dot_on)

    def set_hotkey_tips(self, hk: dict):
        def tip(base, key):
            return f"{base} ({hk[key]})" if hk.get(key) else base

        self.btn_pause.setToolTip(tip("Pause / continue", "pause_resume"))
        self.btn_stop.setToolTip(tip("Stop and save", "start_stop"))
        self.btn_restart.setToolTip(tip("Discard and start over", "restart"))
        self.btn_cancel.setToolTip(tip("Discard", "cancel"))

    def set_state(self, state, elapsed=0.0):
        self._paused = state == "paused"
        self.btn_pause.setIcon(theme.glyph_icon("play" if self._paused else "pause"))
        self.title_bar.set_title("pkcap - Paused" if self._paused else "pkcap - Recording")
        enabled = state in ("recording", "paused")
        for b in (self.btn_pause, self.btn_stop, self.btn_restart, self.btn_cancel):
            b.setEnabled(enabled)
        if state == "saving":
            self.title_bar.set_title("pkcap - Saving...")
        self.clock.setText(fmt_time(elapsed))
        if enabled:
            self._blink.start()
        else:
            self._blink.stop()
        self.dot.setVisible(True)

    def tick(self, elapsed):
        self.clock.setText(fmt_time(elapsed))

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)

    def place_near(self, region):
        """Park just outside the recording area (above, else below, else inside top-right)."""
        self.adjustSize()
        screen = QGuiApplication.screenAt(region.center()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        x = min(max(region.right() - self.width(), avail.left()), avail.right() - self.width())
        y = region.top() - self.height() - 10
        if y < avail.top():
            y = region.bottom() + 10
        if y + self.height() > avail.bottom():
            y = region.top() + 10
        self.move(x, y)


class Countdown(QWidget):
    """3-2-1 before recording starts. Click or Esc to abort."""

    finished = Signal()
    aborted = Signal()

    def __init__(self, seconds=3):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.remaining = seconds
        self.setFixedSize(150, 150)
        self._timer = QTimer(self, interval=1000, timeout=self._step)

    def start(self, region):
        self.move(region.center() - QPoint(75, 75))
        self.show()
        exclude_from_capture(self)
        self.activateWindow()
        self.setFocus()
        self._timer.start()

    def _step(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self._timer.stop()
            self.close()
            self.finished.emit()
        else:
            self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._abort()

    def mousePressEvent(self, _):
        self._abort()

    def _abort(self):
        self._timer.stop()
        self.close()
        self.aborted.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r, theme.FACE)
        theme.draw_bevel(p, r, raised=True)
        title = r.adjusted(3, 3, -3, 0)
        title.setHeight(20)
        theme.draw_title_bar(p, title)
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(Qt.white)
        p.drawText(title.adjusted(6, 0, 0, 0), Qt.AlignVCenter, "Starting in")
        f.setPixelSize(72)
        p.setFont(f)
        p.setPen(QColor("#0A246A"))
        p.drawText(r.adjusted(0, 22, 0, -10), Qt.AlignCenter, str(self.remaining))
        f.setPixelSize(10)
        f.setBold(False)
        p.setFont(f)
        p.setPen(theme.DARK)
        p.drawText(r.adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, "Esc to cancel")


class ScheduleDialog(theme.ClassicDialog):
    def __init__(self, parent, start_at=None, stop_after=0):
        super().__init__("Recording timer", parent)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        self.use_start = QCheckBox("Begin at")
        self.start = QDateTimeEdit()
        self.start.setDisplayFormat("yyyy-MM-dd  HH:mm:ss")
        self.start.setCalendarPopup(True)
        self.start.setDateTime(start_at or QDateTime.currentDateTime().addSecs(300))
        self.use_start.setChecked(start_at is not None)
        self.use_stop = QCheckBox("Record for")
        self.stop = QTimeEdit()
        self.stop.setDisplayFormat("HH:mm:ss")
        secs = stop_after or 600
        self.stop.setTime(QTime(0, 0).addSecs(secs))
        self.use_stop.setChecked(bool(stop_after))
        g.addWidget(self.use_start, 0, 0)
        g.addWidget(self.start, 0, 1)
        g.addWidget(self.use_stop, 1, 0)
        g.addWidget(self.stop, 1, 1)
        hint = QLabel("The current capture settings are used. Leave pkcap running.")
        hint.setObjectName("hint")
        g.addWidget(hint, 2, 0, 1, 2)
        self.body_layout.setContentsMargins(12, 12, 12, 10)
        self.body_layout.addLayout(g)
        row = QHBoxLayout()
        row.addStretch(1)
        self.clear_btn = QPushButton("Clear")
        ok = QPushButton("OK")
        cancel = QPushButton("Cancel")
        for b in (ok, cancel, self.clear_btn):
            b.setMinimumWidth(75)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.clear_btn.clicked.connect(self._clear)
        row.addWidget(ok)
        row.addWidget(cancel)
        row.addWidget(self.clear_btn)
        self.body_layout.addLayout(row)

    def _clear(self):
        self.use_start.setChecked(False)
        self.use_stop.setChecked(False)
        self.accept()

    def result_values(self):
        start = self.start.dateTime() if self.use_start.isChecked() else None
        stop = QTime(0, 0).secsTo(self.stop.time()) if self.use_stop.isChecked() else 0
        return start, stop
