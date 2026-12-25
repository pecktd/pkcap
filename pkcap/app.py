"""pkcap main window and controller."""

import math
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QDateTime, QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSystemTrayIcon,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__, theme
from .audio import MicMeter
from .devices import ffmpeg_path, list_dshow_devices, system_audio_available
from .recorder import Recorder, RecordingConfig
from .region import AreaPicker, RegionFrame
from .settings import (
    FRAMERATES,
    HOTKEY_LABELS,
    QUALITY_CRF,
    TRIM_MINUTES,
    DEFAULT_HOTKEYS,
    Settings,
)
from .webcam import WebcamWindow, camera_names
from .widgets import Countdown, HotkeyEdit, LevelMeter, RecordingToolbar, ScheduleDialog, fmt_time
from .winutil import (
    HotkeyManager,
    exclude_from_capture,
    logical_to_physical,
    monitors,
    physical_to_logical,
)


def _hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setFrameShadow(QFrame.Sunken)
    return f


def _row(label, widget, stretch=True):
    h = QHBoxLayout()
    h.addWidget(QLabel(label))
    if stretch:
        h.addStretch(1)
    h.addWidget(widget)
    return h


class MainWindow(theme.ClassicWindow):
    def __init__(self):
        super().__init__("pkcap", buttons=("more", "min", "close"))
        self.s = Settings.load()
        self.recorder = Recorder(self)
        self.recorder.state_changed.connect(self._on_state)
        self.recorder.error.connect(self._on_error)
        self.recorder.saved.connect(self._on_saved)
        self.video_devices, self.audio_devices = [], []
        self.sys_audio_ok = system_audio_available()
        self._countdown = None
        self._picker = None
        self._quitting = False
        self.schedule_start = None
        self.schedule_stop = 0
        self._auto_stop_at = None
        self._mic_meter = None

        self.frame = RegionFrame(QRect(*self.s.region))
        self.frame.snap = self.s.snap_to_edges
        self.frame.region_changed.connect(self._region_moved)
        self.toolbar = RecordingToolbar()
        self.toolbar.pause_clicked.connect(self.recorder.toggle_pause)
        self.toolbar.stop_clicked.connect(self.recorder.stop)
        self.toolbar.cancel_clicked.connect(self.recorder.cancel)
        self.toolbar.restart_clicked.connect(self.recorder.restart)

        self.webcam = WebcamWindow()
        self.webcam.geometry_changed.connect(self._webcam_moved)
        self.webcam.failed.connect(lambda msg: self.status.setText(msg))

        self._build_ui()
        self._build_tray()
        self._load_devices()
        self._sync_from_settings()

        self.hotkeys = HotkeyManager(self)
        QApplication.instance().installNativeEventFilter(self.hotkeys)
        self.hotkeys.triggered.connect(self._on_hotkey)
        self._register_hotkeys(warn=True)

        self._clock = QTimer(self, interval=250, timeout=self._tick)
        self._clock.start()
        self._meter_clock = QTimer(self, interval=50, timeout=self._meter_tick)
        self._meter_clock.start()

        self.setFixedWidth(372)
        self._restore_pos()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        title = self.title_bar
        title.buttons["more"].setCheckable(True)
        title.buttons["more"].setToolTip("Show or hide options")
        title.buttons["more"].toggled.connect(self._toggle_options)
        title.buttons["close"].clicked.disconnect()
        title.buttons["close"].clicked.connect(self.close)

        lay = self.body_layout

        cap = QGroupBox("Capture")
        g = QGridLayout(cap)
        g.setContentsMargins(8, 10, 8, 8)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(6)
        g.setColumnStretch(2, 1)

        def icon_label(kind):
            l = QLabel()
            l.setPixmap(theme.glyph_icon(kind).pixmap(18, 18))
            l.setFixedWidth(22)
            return l

        self.cb_region = QCheckBox("Area")
        self.btn_pick = QPushButton("Select area...")
        self.btn_pick.setToolTip("Drag a rectangle on screen, or click to take a whole monitor")
        self.btn_pick.clicked.connect(self._pick_area)
        self.cmb_monitor = QComboBox()
        self.cmb_monitor.setToolTip("Monitor to record when Area is off")
        g.addWidget(icon_label("region"), 0, 0)
        g.addWidget(self.cb_region, 0, 1)
        self._region_stack = QWidget()
        rs = QHBoxLayout(self._region_stack)
        rs.setContentsMargins(0, 0, 0, 0)
        rs.addWidget(self.btn_pick)
        rs.addWidget(self.cmb_monitor, 1)
        g.addWidget(self._region_stack, 0, 2)

        self.cb_webcam = QCheckBox("Webcam")
        self.cmb_webcam = QComboBox()
        g.addWidget(icon_label("webcam"), 1, 0)
        g.addWidget(self.cb_webcam, 1, 1)
        g.addWidget(self.cmb_webcam, 1, 2)

        self.cb_mic = QCheckBox("Microphone")
        self.cmb_mic = QComboBox()
        g.addWidget(icon_label("mic"), 2, 0)
        g.addWidget(self.cb_mic, 2, 1)
        g.addWidget(self.cmb_mic, 2, 2)
        self.meter = LevelMeter()
        self.meter.setToolTip(
            "Live microphone level. Speak normally: green is fine, red is too loud.\n"
            "If it barely moves, move closer or raise the microphone's level in Windows."
        )
        g.addWidget(self.meter, 3, 2)

        self.cb_sys = QCheckBox("System audio")
        g.addWidget(icon_label("speaker"), 4, 0)
        g.addWidget(self.cb_sys, 4, 1, 1, 2)
        for cmb in (self.cmb_webcam, self.cmb_mic, self.cmb_monitor):
            cmb.setMinimumWidth(150)
            cmb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cmb.setMinimumContentsLength(14)
        lay.addWidget(cap)

        self.btn_record = QPushButton("  Record")
        self.btn_record.setIcon(theme.glyph_icon("record"))
        self.btn_record.setIconSize(QSize(18, 18))
        self.btn_record.setMinimumHeight(38)
        f = self.btn_record.font()
        f.setBold(True)
        f.setPointSize(10)
        self.btn_record.setFont(f)
        self.btn_record.clicked.connect(self.start_or_stop)
        lay.addWidget(self.btn_record)

        tools = QHBoxLayout()
        tools.setSpacing(2)
        self.btn_videos = self._tool("videos", "Library", "Open the folder with your recordings")
        self.btn_videos.clicked.connect(self._open_videos)
        self.btn_schedule = self._tool(
            "schedule", "Timer", "Record at a set time or for a set length"
        )
        self.btn_schedule.clicked.connect(self._schedule)
        self.btn_cursor = self._tool("cursor", "Pointer", "Mouse pointer options")
        cursor_menu = QMenu(self)
        self.act_cursor = QAction("Show the mouse pointer in the video", self, checkable=True)
        self.act_cursor.toggled.connect(lambda v: self._set("record_cursor", v))
        cursor_menu.addAction(self.act_cursor)
        self.btn_cursor.setMenu(cursor_menu)
        self.btn_cursor.setPopupMode(QToolButton.InstantPopup)
        self.btn_cursor.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0px; }")
        for b in (self.btn_videos, self.btn_schedule, self.btn_cursor):
            tools.addWidget(b, 1)
        lay.addLayout(tools)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_recording(), "Video")
        self.tabs.addTab(self._tab_audio(), "Sound && Camera")
        self.tabs.addTab(self._tab_hotkeys(), "Hotkeys")
        self.tabs.addTab(self._tab_about(), "About")
        lay.addWidget(self.tabs)

        self.status = QLabel("Ready")
        self.status.setObjectName("statusPanel")
        self.status.setContentsMargins(4, 1, 4, 1)
        lay.addWidget(self.status)

        self.cb_region.toggled.connect(self._region_toggled)
        self.cmb_monitor.currentIndexChanged.connect(lambda i: self._set("monitor_index", i))
        self.cb_webcam.toggled.connect(self._webcam_toggled)
        self.cb_mic.toggled.connect(lambda v: self._set("mic_enabled", v))
        self.cb_sys.toggled.connect(lambda v: self._set("system_audio_enabled", v))
        self.cmb_webcam.currentTextChanged.connect(self._webcam_device_changed)
        self.cmb_mic.currentTextChanged.connect(lambda t: self._set("mic_device", t))
        self.cb_webcam.toggled.connect(self.cmb_webcam.setEnabled)
        self.cb_mic.toggled.connect(self.cmb_mic.setEnabled)

    def _tool(self, icon, text, tip):
        b = QToolButton()
        b.setIcon(theme.glyph_icon(icon))
        b.setIconSize(QSize(20, 20))
        b.setText(text)
        b.setToolTip(tip)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setAutoRaise(True)
        b.setMinimumHeight(46)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return b

    def _tab_recording(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        self.cmb_fps = QComboBox()
        self.cmb_fps.addItems([f"{f} fps" for f in FRAMERATES])
        self.cmb_fps.currentIndexChanged.connect(lambda i: self._set("framerate", FRAMERATES[i]))
        self.cmb_quality = QComboBox()
        self.cmb_quality.addItems(list(QUALITY_CRF))
        self.cmb_quality.currentTextChanged.connect(lambda t: self._set("quality", t))
        v.addLayout(_row("Frames per second", self.cmb_fps))
        v.addLayout(_row("Picture quality", self.cmb_quality))
        v.addWidget(_hline())
        self.cb_countdown = QCheckBox("Count down 3-2-1 before recording")
        self.cb_hide_tb = QCheckBox("No control bar during full-screen recordings")
        self.cb_snap = QCheckBox("Stick the area frame to screen edges")
        self.cb_countdown.toggled.connect(lambda x: self._set("show_countdown", x))
        self.cb_hide_tb.toggled.connect(lambda x: self._set("hide_toolbar_fullscreen", x))
        self.cb_snap.toggled.connect(self._snap_toggled)
        for cb in (self.cb_countdown, self.cb_hide_tb, self.cb_snap):
            v.addWidget(cb)
        v.addWidget(_hline())
        self.cb_trim = QCheckBox("Rolling recording")
        self.cb_trim.toggled.connect(self._trim_toggled)
        v.addWidget(self.cb_trim)
        hint = QLabel(
            "Leave it running as long as you like. On stop, only the\n"
            "latest minutes are saved - handy for catching a crash."
        )
        hint.setObjectName("hint")
        v.addWidget(hint)
        self.cmb_trim = QComboBox()
        self.cmb_trim.addItems([f"{m} min" + ("s" if m > 1 else "") for m in TRIM_MINUTES])
        self.cmb_trim.currentIndexChanged.connect(
            lambda i: self._set("auto_trim_minutes", TRIM_MINUTES[i])
        )
        self.lbl_trim = QLabel("Minutes kept")
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.lbl_trim)
        h.addWidget(self.cmb_trim)
        v.addLayout(h)
        v.addWidget(_hline())
        h = QHBoxLayout()
        h.addWidget(QLabel("Folder"))
        self.ed_out = QLineEdit()
        self.ed_out.editingFinished.connect(
            lambda: self._set("output_dir", self.ed_out.text().strip())
        )
        h.addWidget(self.ed_out, 1)
        browse = QToolButton()
        browse.setIcon(theme.glyph_icon("folder"))
        browse.setIconSize(QSize(16, 16))
        browse.setToolTip("Choose folder")
        browse.clicked.connect(self._browse_out)
        h.addWidget(browse)
        v.addLayout(h)
        v.addStretch(1)
        return w

    def _tab_audio(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        head = QLabel("Sound")
        head.setObjectName("heading")
        v.addWidget(head)
        self.cb_auto_level = QCheckBox("Set the mic level automatically")
        self.cb_auto_level.setToolTip(
            "When a recording is saved, bring the voice to a normal listening level"
        )
        self.cb_auto_level.toggled.connect(self._auto_level_toggled)
        v.addWidget(self.cb_auto_level)
        h = QHBoxLayout()
        self.lbl_mic_level = QLabel("Mic level")
        h.addWidget(self.lbl_mic_level)
        self.sl_vol = QSlider(Qt.Horizontal)
        self.sl_vol.setRange(0, 200)
        self.sl_vol.setTickInterval(50)
        self.sl_vol.setTickPosition(QSlider.TicksBelow)
        self.lbl_vol = QLabel("100%")
        self.lbl_vol.setFixedWidth(36)
        self.lbl_vol.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.sl_vol.valueChanged.connect(self._vol_changed)
        h.addWidget(self.sl_vol, 1)
        h.addWidget(self.lbl_vol)
        v.addLayout(h)
        self.cb_noise = QCheckBox("Reduce background noise")
        self.cb_tracks = QCheckBox("Put mic and system sound on separate tracks")
        self.cb_noise.toggled.connect(lambda x: self._set("noise_cancellation", x))
        self.cb_tracks.toggled.connect(lambda x: self._set("separate_tracks", x))
        v.addWidget(self.cb_noise)
        v.addWidget(self.cb_tracks)
        v.addWidget(_hline())
        head = QLabel("Camera")
        head.setObjectName("heading")
        v.addWidget(head)
        self.cb_mirror = QCheckBox("Flip the camera image left-right")
        self.cb_hd = QCheckBox("Use 720p camera mode")
        self.cb_mirror.toggled.connect(
            lambda x: (self._set("mirror_webcam", x), self._update_webcam())
        )
        self.cb_hd.toggled.connect(lambda x: (self._set("hd_webcam", x), self._update_webcam()))
        v.addWidget(self.cb_mirror)
        v.addWidget(self.cb_hd)
        hint = QLabel(
            "The webcam shows as a window on screen and is recorded with it. "
            "Drag it into the recording area; use the mouse wheel to resize."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        hint.setMinimumHeight(hint.fontMetrics().lineSpacing() * 3 + 4)
        v.addWidget(hint)
        refresh = QPushButton("Refresh devices")
        refresh.clicked.connect(self._load_devices)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(refresh)
        v.addLayout(h)
        v.addStretch(1)
        return w

    def _tab_hotkeys(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        self.hk_edits = {}
        for name, label in HOTKEY_LABELS.items():
            ed = HotkeyEdit()
            ed.changed.connect(lambda text, n=name: self._hotkey_changed(n, text))
            self.hk_edits[name] = ed
            v.addLayout(_row(label, ed))
        v.addWidget(_hline())
        hint = QLabel("Hotkeys work system-wide, even when pkcap is hidden.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        v.addWidget(hint)
        reset = QPushButton("Restore defaults")
        reset.clicked.connect(self._reset_hotkeys)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(reset)
        v.addLayout(h)
        v.addStretch(1)
        return w

    def _tab_about(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 14, 14, 10)
        h = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(64, 64))
        logo.setFixedSize(76, 72)
        logo.setAlignment(Qt.AlignCenter)
        logo.setFrameShape(QFrame.Panel)
        logo.setFrameShadow(QFrame.Sunken)
        logo.setStyleSheet("background: white;")
        h.addWidget(logo, 0, Qt.AlignTop)
        t = QVBoxLayout()
        name = QLabel("pkcap")
        f = name.font()
        f.setPointSize(18)
        f.setBold(True)
        name.setFont(f)
        t.addWidget(name)
        t.addWidget(QLabel(f"Lightweight screen recorder  -  version {__version__}"))
        t.addStretch(1)
        h.addLayout(t, 1)
        v.addLayout(h)
        v.addWidget(_hline())
        exe = ffmpeg_path()
        info = QLabel(
            f"Encoder: {exe or 'ffmpeg not found'}\n"
            f"System audio: {'available' if self.sys_audio_ok else 'unavailable (pip install soundcard)'}\n"
            f"Settings: {Settings.path()}\n"
            "MIT licensed. Bundled FFmpeg (GPL v3) and Qt (LGPL v3): see THIRD_PARTY_NOTICES.txt"
        )
        info.setObjectName("hint")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(info)
        v.addStretch(1)
        return w

    def _build_tray(self):
        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        self.tray.setToolTip("pkcap")
        menu = QMenu()
        self.act_tray_rec = menu.addAction("Record", self.start_or_stop)
        self.act_tray_pause = menu.addAction("Pause", self.recorder.toggle_pause)
        menu.addSeparator()
        menu.addAction("Show pkcap", self._show_main)
        menu.addAction("Open recordings folder", self._open_videos)
        menu.addSeparator()
        menu.addAction("Exit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: (
                self._show_main()
                if reason == QSystemTrayIcon.Trigger and not self.recorder.active
                else None
            )
        )
        self.tray.show()

    # ------------------------------------------------------------------ settings sync
    def _set(self, key, value):
        setattr(self.s, key, value)
        self.s.save()

    def _sync_from_settings(self):
        s = self.s
        self.cb_region.setChecked(s.region_enabled)
        self._region_toggled(s.region_enabled)
        self.cb_webcam.setChecked(s.webcam_enabled)
        self.cmb_webcam.setEnabled(s.webcam_enabled)
        self.cb_mic.setChecked(s.mic_enabled)
        self.cmb_mic.setEnabled(s.mic_enabled)
        self.cb_sys.setChecked(s.system_audio_enabled and self.sys_audio_ok)
        self.cb_sys.setEnabled(self.sys_audio_ok)
        if not self.sys_audio_ok:
            self.cb_sys.setToolTip("Install the 'soundcard' package to record system audio")
        self.act_cursor.setChecked(s.record_cursor)
        self.cmb_fps.setCurrentIndex(
            FRAMERATES.index(s.framerate) if s.framerate in FRAMERATES else 3
        )
        self.cmb_quality.setCurrentText(s.quality)
        self.cb_countdown.setChecked(s.show_countdown)
        self.cb_hide_tb.setChecked(s.hide_toolbar_fullscreen)
        self.cb_snap.setChecked(s.snap_to_edges)
        self.cb_trim.setChecked(s.auto_trim)
        self._trim_toggled(s.auto_trim)
        if s.auto_trim_minutes in TRIM_MINUTES:
            self.cmb_trim.setCurrentIndex(TRIM_MINUTES.index(s.auto_trim_minutes))
        self.ed_out.setText(s.output_dir)
        self.sl_vol.setValue(s.mic_volume)
        self._vol_changed(s.mic_volume)
        self.cb_auto_level.setChecked(s.auto_level)
        self._auto_level_toggled(s.auto_level)
        self.cb_noise.setChecked(s.noise_cancellation)
        self.cb_tracks.setChecked(s.separate_tracks)
        self.cb_mirror.setChecked(s.mirror_webcam)
        self.cb_hd.setChecked(s.hd_webcam)
        for name, ed in self.hk_edits.items():
            ed.setText(s.hotkeys.get(name, ""))
        self.toolbar.set_hotkey_tips(s.hotkeys)
        self.title_bar.buttons["more"].setChecked(s.options_expanded)
        self._toggle_options(s.options_expanded)

    def _load_devices(self):
        self.video_devices = camera_names()
        self.audio_devices = list_dshow_devices()[1]
        for cmb, items, saved in (
            (self.cmb_webcam, self.video_devices, self.s.webcam_device),
            (self.cmb_mic, self.audio_devices, self.s.mic_device),
        ):
            cmb.blockSignals(True)
            cmb.clear()
            cmb.addItems(items)
            if saved in items:
                cmb.setCurrentText(saved)
            cmb.blockSignals(False)
            cmb.setToolTip(cmb.currentText())
        if not self.s.webcam_device and self.video_devices:
            self.s.webcam_device = self.video_devices[0]
        if not self.s.mic_device and self.audio_devices:
            self.s.mic_device = self.audio_devices[0]
        self.cb_webcam.setEnabled(bool(self.video_devices))
        self.cb_mic.setEnabled(bool(self.audio_devices))
        self.cmb_monitor.blockSignals(True)
        self.cmb_monitor.clear()
        for i, m in enumerate(monitors()):
            r = m["rect"]
            label = f"Screen {i + 1}  ({r.width()} x {r.height()})" + (
                "  primary" if m["primary"] else ""
            )
            self.cmb_monitor.addItem(label)
        self.cmb_monitor.setCurrentIndex(min(self.s.monitor_index, self.cmb_monitor.count() - 1))
        self.cmb_monitor.blockSignals(False)

    # ------------------------------------------------------------------ handlers
    def _toggle_options(self, on):
        self.tabs.setVisible(on)
        self._set("options_expanded", on)
        QTimer.singleShot(0, self.adjustSize)

    def _region_toggled(self, on):
        self._set("region_enabled", on)
        self.btn_pick.setVisible(on)
        self.cmb_monitor.setVisible(not on)
        if on and self.isVisible() and not self.recorder.active:
            self.frame.show()
        elif not on:
            self.frame.hide()

    def _webcam_toggled(self, on):
        self._set("webcam_enabled", on)
        self._update_webcam()

    def _webcam_device_changed(self, name):
        self._set("webcam_device", name)
        self.cmb_webcam.setToolTip(name)
        self._update_webcam()

    def _webcam_moved(self, g):
        self.s.webcam_geom = [g.x(), g.y(), g.width(), g.height()]
        self._save_later()

    def _update_webcam(self):
        s = self.s
        want = s.webcam_enabled and bool(self.video_devices)
        want = want and (self.isVisible() or self.recorder.active or self._countdown is not None)
        self.webcam.configure(s.webcam_device, s.hd_webcam, s.mirror_webcam)
        if want and not self.webcam.isVisible():
            g = QRect(*s.webcam_geom) if len(s.webcam_geom) == 4 else QRect()
            on_screen = g.isValid() and any(
                sc.geometry().intersects(g) for sc in QGuiApplication.screens()
            )
            if not on_screen:
                area = self._capture_rect()[1]
                g = QRect(0, 0, 320, 180)
                g.moveBottomRight(area.bottomRight() - QPoint(16, 16))
            self.webcam.setGeometry(g)
            self.webcam.show()
        elif not want and self.webcam.isVisible():
            self.webcam.hide()

    def _region_moved(self, r):
        self.s.region = [r.x(), r.y(), r.width(), r.height()]
        self._save_later()

    def _save_later(self):
        if not hasattr(self, "_save_timer"):
            self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=self.s.save)
        self._save_timer.start()

    def _snap_toggled(self, on):
        self._set("snap_to_edges", on)
        self.frame.snap = on

    def _trim_toggled(self, on):
        self._set("auto_trim", on)
        self.cmb_trim.setEnabled(on)
        self.lbl_trim.setEnabled(on)

    def _vol_changed(self, v):
        self.lbl_vol.setText(f"{v}%")
        self._set("mic_volume", v)

    def _auto_level_toggled(self, on):
        self._set("auto_level", on)
        for w in (self.lbl_mic_level, self.sl_vol, self.lbl_vol):
            w.setEnabled(not on)

    def _stop_meter(self):
        if self._mic_meter:
            self._mic_meter.stop()
            self._mic_meter = None
        self.meter.reset()

    def _meter_tick(self):
        """Listen only while the window is up and idle, so the mic is not held open otherwise."""
        want = self.s.mic_device if self.s.mic_enabled else ""
        if (
            want not in self.audio_devices
            or not self.isVisible()
            or self.isMinimized()
            or self._countdown is not None
            or self.recorder.state != "idle"
        ):
            want = ""
        if (self._mic_meter.device if self._mic_meter else "") != want:
            self._stop_meter()
            if want:
                self._mic_meter = MicMeter(want)
        if self._mic_meter:
            gain = 0.0
            if not self.s.auto_level:
                gain = 20 * math.log10(max(self.s.mic_volume, 1) / 100)
            self.meter.set_level(self._mic_meter.take_peak_db() + gain)

    def _browse_out(self):
        d = QFileDialog.getExistingDirectory(self, "Save recordings to", self.s.output_dir)
        if d:
            d = os.path.normpath(d)
            self.ed_out.setText(d)
            self._set("output_dir", d)

    def _open_videos(self):
        Path(self.s.output_dir).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.s.output_dir))

    def _reveal_file(self, path):
        """Open Explorer on the file's folder with the file selected."""
        path = os.path.normpath(path)
        if not os.path.exists(path):
            self._open_videos()
            return
        # explorer.exe parses its own command line, so pass one string with the path quoted.
        subprocess.Popen(f'explorer /select,"{path}"')

    def _pick_area(self):
        self.frame.hide()
        self.hide()

        def done(rect):
            self._picker = None
            self._show_main()
            if rect is not None:
                self.cb_region.setChecked(True)
                self.frame.set_region(rect)
            if self.s.region_enabled:
                self.frame.show()

        QTimer.singleShot(150, lambda: setattr(self, "_picker", AreaPicker(done)))

    def _schedule(self):
        dlg = ScheduleDialog(self, self.schedule_start, self.schedule_stop)
        if dlg.exec():
            self.schedule_start, self.schedule_stop = dlg.result_values()
            self._update_status()

    def _hotkey_changed(self, name, text):
        hk = dict(self.s.hotkeys)
        for other, value in hk.items():  # a combination can only do one thing
            if other != name and value and value == text:
                hk[other] = ""
                self.hk_edits[other].setText("")
        hk[name] = text
        self._set("hotkeys", hk)
        self._register_hotkeys(warn=True)

    def _reset_hotkeys(self):
        self._set("hotkeys", dict(DEFAULT_HOTKEYS))
        for name, ed in self.hk_edits.items():
            ed.setText(DEFAULT_HOTKEYS[name])
        self._register_hotkeys(warn=True)

    def _register_hotkeys(self, warn=False):
        failed = self.hotkeys.register_all(self.s.hotkeys)
        self.toolbar.set_hotkey_tips(self.s.hotkeys)
        if failed and warn:
            names = ", ".join(f"{HOTKEY_LABELS[n]} ({self.s.hotkeys[n]})" for n in failed)
            self.status.setText(f"Hotkey in use by another app: {names}")

    def _on_hotkey(self, name):
        if name == "start_stop":
            self.start_or_stop()
        elif name == "pause_resume":
            self.recorder.toggle_pause()
        elif name == "cancel":
            if self._countdown:
                self._countdown._abort()
            self.recorder.cancel()
        elif name == "restart":
            self.recorder.restart()

    # ------------------------------------------------------------------ recording
    def _capture_rect(self):
        """(physical rect for ffmpeg, logical rect for placing UI)."""
        if self.s.region_enabled:
            return self.frame.physical_rect(), QRect(self.frame.region)
        mons = monitors()
        m = mons[min(self.s.monitor_index, len(mons) - 1)]["rect"]
        return QRect(m), physical_to_logical(m)

    def _config(self):
        phys, _ = self._capture_rect()
        s = self.s
        return RecordingConfig(
            rect=phys,
            framerate=s.framerate,
            crf=s.crf,
            draw_mouse=s.record_cursor,
            mic_device=s.mic_device if s.mic_enabled and self.audio_devices else "",
            mic_volume=s.mic_volume,
            auto_level=s.auto_level,
            noise_cancellation=s.noise_cancellation,
            system_audio=s.system_audio_enabled and self.sys_audio_ok,
            separate_tracks=s.separate_tracks,
            trim_minutes=s.auto_trim_minutes if s.auto_trim else 0,
            output_dir=s.output_dir,
        )

    def start_or_stop(self):
        if self._countdown:
            self._countdown._abort()
            return
        if self.recorder.active:
            self.recorder.stop()
        elif self.recorder.state == "idle":
            self.start_recording()

    def start_recording(self):
        if not ffmpeg_path():
            theme.message(
                self,
                "pkcap",
                "ffmpeg was not found.\n\nInstall ffmpeg or place ffmpeg.exe next to pkcap.",
                "error",
            )
            return
        self.schedule_start = None
        _, logical = self._capture_rect()
        if self.s.show_countdown:
            self._countdown = Countdown(3)
            self._countdown.finished.connect(self._begin)
            self._countdown.aborted.connect(self._countdown_aborted)
            self.hide()
            self._countdown.start(logical)
        else:
            self._begin()

    def _countdown_aborted(self):
        self._countdown = None
        self._show_main()

    def _begin(self):
        self._countdown = None
        self.hide()
        self._stop_meter()
        self.status.setText("Starting...")
        QApplication.processEvents()
        self.recorder.start(self._config())
        if self.recorder.active and self.schedule_stop:
            self._auto_stop_at = self.schedule_stop
            self.schedule_stop = 0
        elif not self.recorder.active:
            self._show_main()

    def _on_state(self, state):
        rec = state in ("recording", "paused")
        _, logical = self._capture_rect()
        self.frame.set_recording(rec or state == "starting")
        if rec or state == "saving":
            hide_tb = self.s.hide_toolbar_fullscreen and not self.s.region_enabled
            if not hide_tb:
                self.toolbar.set_state(state, self.recorder.elapsed())
                if not self.toolbar.isVisible():
                    self.toolbar.place_near(logical)
                    self.toolbar.show()
        else:
            self.toolbar.hide()
        self.act_tray_rec.setText("Stop" if rec else "Record")
        self.act_tray_pause.setText("Resume" if state == "paused" else "Pause")
        self.act_tray_pause.setEnabled(rec)
        self.tray.setToolTip(
            {
                "recording": "pkcap - recording",
                "paused": "pkcap - paused",
                "saving": "pkcap - saving",
            }.get(state, "pkcap")
        )
        if state == "idle":
            self._auto_stop_at = None
            self._show_main()
        self._update_webcam()
        self._update_status()

    def _on_error(self, text):
        self._show_main()
        theme.message(self, "pkcap", text, "error")

    def _on_saved(self, path):
        self._update_status(f"Saved {Path(path).name}")
        self.tray.showMessage("pkcap", f"Recording saved:\n{path}", theme.app_icon(), 4000)
        choice = theme.message(
            self,
            "Recording saved",
            f"Your recording was saved to:\n\n{path}",
            "info",
            ("Play", "Open folder", "Close"),
        )
        if choice == "Play":
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif choice == "Open folder":
            self._reveal_file(path)

    def _tick(self):
        state = self.recorder.state
        if state in ("recording", "paused"):
            el = self.recorder.elapsed()
            self.toolbar.tick(el)
            self.recorder.check_alive()
            if self._auto_stop_at and el >= self._auto_stop_at:
                self._auto_stop_at = None
                self.recorder.stop()
        elif (
            state == "idle"
            and self.schedule_start
            and QDateTime.currentDateTime() >= self.schedule_start
        ):
            self.schedule_start = None
            self._begin()

    def _update_status(self, text=None):
        if text is None:
            st = self.recorder.state
            if st == "idle":
                text = "Ready"
                if self.schedule_start:
                    text = f"Scheduled: {self.schedule_start.toString('ddd HH:mm:ss')}"
                    if self.schedule_stop:
                        text += f" for {fmt_time(self.schedule_stop)}"
                hk = self.s.hotkeys.get("start_stop")
                if hk and not self.schedule_start:
                    text += f"  -  {hk} to start/stop"
            else:
                text = {
                    "starting": "Starting...",
                    "recording": "Recording",
                    "paused": "Paused",
                    "saving": "Saving...",
                }[st]
        self.status.setText(text)

    # ------------------------------------------------------------------ window
    def _show_main(self):
        if self.recorder.active:
            return
        self.show()
        self.raise_()
        self.activateWindow()
        if self.s.region_enabled:
            self.frame.show()

    def _restore_pos(self):
        if len(self.s.window_pos) == 2:
            x, y = self.s.window_pos
            for screen in QGuiApplication.screens():
                if screen.availableGeometry().contains(x + 40, y + 10):
                    self.move(x, y)
                    return
        avail = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(avail.right() - self.width() - 60, avail.center().y() - self.height() // 2)

    def showEvent(self, e):
        super().showEvent(e)
        if self.s.region_enabled and not self.recorder.active:
            self.frame.show()
        self._update_webcam()

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible():
            self.s.window_pos = [self.x(), self.y()]
            self._save_later()

    def closeEvent(self, e):
        if self.recorder.active or self.recorder.state == "saving":
            choice = theme.message(
                self,
                "pkcap",
                "A recording is in progress. Stop and save it before exiting?",
                "info",
                ("Save and exit", "Discard and exit", "Cancel"),
            )
            if choice == "Cancel" or choice is None:
                e.ignore()
                return
            if choice == "Discard and exit":
                self.recorder.cancel()
            else:
                self.recorder.stop()
                while self.recorder.state == "saving":
                    QApplication.processEvents()
                    time.sleep(0.02)
        self._meter_clock.stop()
        self._stop_meter()
        self.s.save()
        self.hotkeys.unregister_all()
        self.frame.close()
        self.toolbar.close()
        self.webcam.close()
        self.tray.hide()
        e.accept()
        QApplication.instance().quit()

    def quit(self):
        self._show_main()
        self.close()


def main():
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pkcap.recorder")
    app = QApplication(sys.argv)
    app.setApplicationName("pkcap")
    app.setQuitOnLastWindowClosed(False)
    theme.apply_theme(app)
    app.setWindowIcon(theme.app_icon())
    win = MainWindow()
    win.show()
    return app.exec()
