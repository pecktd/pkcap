"""Microphone levelling on save, and the live input meter."""

import math
import re
import subprocess

import numpy as np
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

from .devices import CREATE_NO_WINDOW, ffmpeg_path

TARGET_LUFS = -16.0
MAX_GAIN_DB = 30.0
SILENCE_LUFS = -60.0  # quieter than this there is no voice to level, only noise

LIMITER = "alimiter=limit=0.84:level=0:attack=5:release=80"
NOISE_REDUCTION = "highpass=f=80,afftdn=nf=-25"

_LOUDNESS_RE = re.compile(r"^\s+I:\s+(-?[\d.]+|-inf|nan) LUFS", re.M)


def _loudness(files, chain) -> float:
    """Integrated loudness of the first audio track of `files`, played back to back."""
    inputs = [a for f in files for a in ("-vn", "-i", str(f))]
    pads = "".join(f"[{i}:a:0]" for i in range(len(files)))
    graph = f"{pads}concat=n={len(files)}:v=0:a=1,{chain},ebur128=framelog=quiet[a]"
    proc = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-nostats", "-nostdin", *inputs]
        + ["-filter_complex", graph, "-map", "[a]", "-f", "null", "-"],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    found = _LOUDNESS_RE.findall(proc.stderr.decode("utf-8", "replace"))
    value = float(found[-1]) if proc.returncode == 0 and found else -math.inf
    return value if math.isfinite(value) else -math.inf


def level_filter(files, noise_reduction=False) -> str:
    """ffmpeg filters that bring the voice in `files` to TARGET_LUFS.

    One constant gain covers the whole recording, so the voice keeps its dynamics; a limiter
    catches the peaks. Noise reduction runs after the gain because afftdn assumes a noise
    floor of -25 dB and would eat a quieter voice.
    """

    def chain(gain):
        nr = f"{NOISE_REDUCTION}," if noise_reduction else ""
        return f"volume={gain:.2f}dB,{nr}{LIMITER}"

    before = _loudness(files, "anull")
    if before < SILENCE_LUFS:
        return chain(0.0)
    gain = min(TARGET_LUFS - before, MAX_GAIN_DB)
    # The limiter and noise reduction take a little loudness away: measure and make up for it.
    after = _loudness(files, chain(gain))
    if after > SILENCE_LUFS:
        gain = min(gain + max(-3.0, min(3.0, TARGET_LUFS - after)), MAX_GAIN_DB)
    return chain(gain)


class MicMeter:
    """Listens to a microphone and reports its peak. Nothing is stored."""

    def __init__(self, device: str):
        self.device = device
        self._source = self._io = None
        found = [d for d in QMediaDevices.audioInputs() if d.description() == device]
        if found:
            fmt = found[0].preferredFormat()
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self._source = QAudioSource(found[0], fmt)
            self._io = self._source.start()

    def stop(self):
        if self._source:
            self._source.stop()
        self._source = self._io = None

    def take_peak_db(self) -> float:
        """Highest peak since the last call, in dBFS."""
        raw = bytes(self._io.readAll()) if self._io else b""
        pcm = np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.int32)
        peak = int(np.abs(pcm).max()) / 32768 if len(pcm) else 0.0
        return 20 * math.log10(max(peak, 1e-6))
