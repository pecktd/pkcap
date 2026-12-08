"""Win32 helpers: monitors, logical<->physical pixel mapping, capture exclusion, global hotkeys."""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QPoint, QRect, Signal
from PySide6.QtGui import QGuiApplication

user32 = ctypes.windll.user32

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


def monitors():
    """Physical monitor rects: list of dicts {name, rect: QRect, primary}."""
    result = []
    proc_type = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def _cb(hmon, _hdc, _rect, _lp):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        user32.GetMonitorInfoW(hmon, ctypes.byref(info))
        r = info.rcMonitor
        result.append(
            {
                "name": info.szDevice,
                "rect": QRect(r.left, r.top, r.right - r.left, r.bottom - r.top),
                "primary": bool(info.dwFlags & 1),
            }
        )
        return 1

    user32.EnumDisplayMonitors(None, None, proc_type(_cb), 0)
    result.sort(key=lambda m: (not m["primary"], m["rect"].x(), m["rect"].y()))
    return result


def _native_origin(screen):
    for m in monitors():
        if m["name"] == screen.name():
            return m["rect"].topLeft()
    g = screen.geometry()
    d = screen.devicePixelRatio()
    return QPoint(round(g.x() * d), round(g.y() * d))


def logical_to_physical(rect: QRect) -> QRect:
    """Map a Qt logical rect to physical desktop pixels (as used by screen capture)."""
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    g = screen.geometry()
    d = screen.devicePixelRatio()
    o = _native_origin(screen)
    return QRect(
        o.x() + round((rect.x() - g.x()) * d),
        o.y() + round((rect.y() - g.y()) * d),
        round(rect.width() * d),
        round(rect.height() * d),
    )


def physical_to_logical(rect: QRect) -> QRect:
    for screen in QGuiApplication.screens():
        o = _native_origin(screen)
        d = screen.devicePixelRatio()
        g = screen.geometry()
        native = QRect(o.x(), o.y(), round(g.width() * d), round(g.height() * d))
        if native.contains(rect.center()):
            return QRect(
                g.x() + round((rect.x() - o.x()) / d),
                g.y() + round((rect.y() - o.y()) / d),
                round(rect.width() / d),
                round(rect.height() / d),
            )
    return QRect(rect)


def screen_scale_at(point: QPoint) -> float:
    screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
    return screen.devicePixelRatio()


def exclude_from_capture(widget, exclude: bool = True) -> None:
    """Keep a window out of screen recordings (Windows 10 2004+). Silently ignored elsewhere."""
    try:
        hwnd = int(widget.winId())
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE)
    except Exception:
        pass


# ----------------------------------------------------------------------------- hotkeys
_NAMED_VK = {
    "SPACE": 0x20,
    "PGUP": 0x21,
    "PAGEUP": 0x21,
    "PGDOWN": 0x22,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "PRINT": 0x2C,
    "INS": 0x2D,
    "INSERT": 0x2D,
    "DEL": 0x2E,
    "DELETE": 0x2E,
    "PAUSE": 0x13,
    "SCROLLLOCK": 0x91,
}


def parse_hotkey(text: str):
    """'Ctrl+Alt+F12' -> (modifiers, vk) or None."""
    if not text:
        return None
    mods, vk = 0, None
    for part in text.replace(" ", "").split("+"):
        p = part.upper()
        if p in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif p == "ALT":
            mods |= MOD_ALT
        elif p == "SHIFT":
            mods |= MOD_SHIFT
        elif p in ("WIN", "META"):
            mods |= MOD_WIN
        elif len(p) >= 2 and p[0] == "F" and p[1:].isdigit() and 1 <= int(p[1:]) <= 24:
            vk = 0x6F + int(p[1:])
        elif len(p) == 1 and p.isalnum():
            vk = ord(p)
        elif p in _NAMED_VK:
            vk = _NAMED_VK[p]
        else:
            return None
    if vk is None:
        return None
    return mods, vk


class HotkeyManager(QObject, QAbstractNativeEventFilter):
    """Registers system-wide hotkeys against a window handle and emits `triggered(name)`."""

    triggered = Signal(str)

    def __init__(self, widget):
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self._hwnd = int(widget.winId())
        self._ids = {}  # id -> name
        self._next_id = 0xB000

    def register_all(self, hotkeys: dict) -> list:
        """Register {name: 'Ctrl+Alt+F12'}; returns list of names that failed."""
        self.unregister_all()
        failed = []
        for name, text in hotkeys.items():
            parsed = parse_hotkey(text)
            if not parsed:
                if text:
                    failed.append(name)
                continue
            mods, vk = parsed
            hid = self._next_id
            self._next_id += 1
            if user32.RegisterHotKey(self._hwnd, hid, mods | MOD_NOREPEAT, vk):
                self._ids[hid] = name
            else:
                failed.append(name)
        return failed

    def unregister_all(self):
        for hid in list(self._ids):
            user32.UnregisterHotKey(self._hwnd, hid)
        self._ids.clear()

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG" or event_type == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam in self._ids:
                self.triggered.emit(self._ids[msg.wParam])
                return True, 0
        return False, 0
