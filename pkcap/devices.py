"""Locate ffmpeg and enumerate capture devices."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000


def ffmpeg_path() -> str | None:
    """ffmpeg.exe next to the app (bundled builds), in ./bin, or on PATH."""
    roots = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).parent)
        roots.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)))
    roots.append(Path(__file__).resolve().parent.parent / "bin")
    for root in roots:
        candidate = root / "ffmpeg.exe"
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")


def run_hidden(args, **kwargs):
    return subprocess.run(args, creationflags=CREATE_NO_WINDOW, **kwargs)


_DEVICE_RE = re.compile(r'\]\s+"(?P<name>[^"]+)"\s+\((?P<kind>video|audio|none)\)')


def list_dshow_devices():
    """Return (video_devices, audio_devices) as lists of friendly names."""
    exe = ffmpeg_path()
    if not exe:
        return [], []
    try:
        proc = run_hidden(
            [exe, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return [], []
    video, audio = [], []
    for line in proc.stderr.splitlines():
        m = _DEVICE_RE.search(line)
        if not m:
            continue
        name, kind = m.group("name"), m.group("kind")
        if kind == "audio":
            audio.append(name)
        elif kind == "video":
            video.append(name)
    return video, audio


def system_audio_available() -> bool:
    try:
        import soundcard  # noqa: F401
    except Exception:
        return False
    return os.name == "nt"
