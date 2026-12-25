"""Persistent user settings, stored as JSON in %APPDATA%\\pkcap\\settings.json."""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


def _config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "pkcap"


def _default_output_dir() -> str:
    return str(Path.home() / "Videos" / "pkcap")


DEFAULT_HOTKEYS = {
    "start_stop": "Ctrl+Alt+F12",
    "pause_resume": "Ctrl+Alt+F11",
    "cancel": "Ctrl+Alt+F9",
    "restart": "Ctrl+Alt+F10",
}

HOTKEY_LABELS = {
    "start_stop": "Record / stop",
    "pause_resume": "Pause / continue",
    "cancel": "Discard the recording",
    "restart": "Discard and start over",
}

QUALITY_CRF = {"Low": 32, "Medium": 26, "High": 20, "Very high": 16}
FRAMERATES = [10, 15, 20, 24, 25, 30, 50, 60]
TRIM_MINUTES = [1, 2, 5, 10, 15, 30, 60]


@dataclass
class Settings:
    # capture
    region_enabled: bool = True
    region: list = field(default_factory=lambda: [200, 150, 1280, 720])  # logical x, y, w, h
    monitor_index: int = 0
    webcam_enabled: bool = False
    webcam_device: str = ""
    mic_enabled: bool = False
    mic_device: str = ""
    system_audio_enabled: bool = True
    record_cursor: bool = True

    # recording
    framerate: int = 24
    quality: str = "High"
    show_countdown: bool = True
    hide_toolbar_fullscreen: bool = False
    snap_to_edges: bool = False
    auto_trim: bool = False
    auto_trim_minutes: int = 5
    output_dir: str = field(default_factory=_default_output_dir)

    # audio & webcam
    mic_volume: int = 100  # used when auto_level is off
    auto_level: bool = True
    noise_cancellation: bool = True
    separate_tracks: bool = False
    mirror_webcam: bool = False
    hd_webcam: bool = False
    webcam_geom: list = field(default_factory=list)  # logical x, y, w, h

    # hotkeys
    hotkeys: dict = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))

    # ui
    options_expanded: bool = True
    window_pos: list = field(default_factory=list)

    @property
    def crf(self) -> int:
        return QUALITY_CRF.get(self.quality, 20)

    # ------------------------------------------------------------------
    @classmethod
    def path(cls) -> Path:
        return _config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        known = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key in known:
                setattr(s, key, value)
        merged = dict(DEFAULT_HOTKEYS)
        merged.update({k: v for k, v in (s.hotkeys or {}).items() if k in DEFAULT_HOTKEYS})
        s.hotkeys = merged
        return s

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
