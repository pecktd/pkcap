"""Recording engine.

Each record/resume cycle is one *segment*: an ffmpeg process grabbing the screen (gdigrab),
plus the microphone (dshow), and a Python thread writing system audio (WASAPI loopback) to a
WAV alongside it. The webcam is an on-screen window, so it is captured with the screen. Pause stops the current segment; resume starts the next.
On stop the segments are muxed with their system audio, joined, optionally trimmed to the last
N minutes, and remuxed to MP4 without re-encoding the video.
"""

import ctypes
import os
import shutil
import subprocess
import threading
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QRect, Signal

from .audio import LIMITER, NOISE_REDUCTION, level_filter
from .devices import CREATE_NO_WINDOW, ffmpeg_path

SYS_RATE = 48000
SYS_CHANNELS = 2


@dataclass
class RecordingConfig:
    rect: QRect  # physical desktop pixels
    framerate: int = 24
    crf: int = 20
    draw_mouse: bool = True
    mic_device: str = ""
    mic_volume: int = 100  # ignored when auto_level is on
    auto_level: bool = True
    noise_cancellation: bool = True
    system_audio: bool = False
    separate_tracks: bool = False
    trim_minutes: int = 0  # 0 = keep everything
    output_dir: str = ""
    extra: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------- system audio
class LoopbackWriter(threading.Thread):
    """Writes the default output device's loopback to a 16-bit WAV, padding silence by clock."""

    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path = path
        self._halt = threading.Event()
        self.error = None

    def stop(self):
        self._halt.set()

    def run(self):
        try:
            import numpy as np
            import soundcard as sc  # first import initialises COM on this thread

            ctypes.windll.ole32.CoInitializeEx(None, 0)  # later threads: S_FALSE if already done

            speaker = sc.default_speaker()
            mic = sc.get_microphone(id=str(speaker.name), include_loopback=True)
            with wave.open(str(self.path), "wb") as wav, mic.recorder(
                samplerate=SYS_RATE, channels=SYS_CHANNELS
            ) as rec:
                wav.setnchannels(SYS_CHANNELS)
                wav.setsampwidth(2)
                wav.setframerate(SYS_RATE)
                t0 = time.perf_counter()
                written = 0
                while not self._halt.is_set():
                    data = rec.record(numframes=None)
                    if len(data):
                        pcm = np.clip(data, -1.0, 1.0)
                        wav.writeframes((pcm * 32767).astype("<i2").tobytes())
                        written += len(data)
                    expected = int((time.perf_counter() - t0) * SYS_RATE)
                    gap = expected - written
                    if gap > SYS_RATE // 5:  # keep in step with the wall clock
                        wav.writeframes(b"\x00" * (gap * 2 * SYS_CHANNELS))
                        written += gap
                    time.sleep(0.01)
        except Exception as exc:  # pragma: no cover - device dependent
            self.error = str(exc)


# ----------------------------------------------------------------------------- segment
class Segment:
    def __init__(self, cfg: RecordingConfig, index: int, workdir: Path):
        self.cfg = cfg
        self.video = workdir / f"seg_{index:03d}.mkv"
        self.sys_wav = workdir / f"seg_{index:03d}_sys.wav"
        self.proc = None
        self.loopback = None
        self.started = threading.Event()
        self.log = []
        self.has_mic = bool(cfg.mic_device)

    def command(self, exe):
        c = self.cfg
        r = c.rect
        w, h = r.width() // 2 * 2, r.height() // 2 * 2
        args = [exe, "-hide_banner", "-y", "-nostats", "-loglevel", "info"]
        args += ["-thread_queue_size", "1024", "-f", "gdigrab", "-framerate", str(c.framerate)]
        args += ["-draw_mouse", "1" if c.draw_mouse else "0"]
        args += ["-offset_x", str(r.x()), "-offset_y", str(r.y()), "-video_size", f"{w}x{h}"]
        args += ["-i", "desktop"]
        if c.mic_device:
            args += ["-thread_queue_size", "1024", "-f", "dshow", "-audio_buffer_size", "50"]
            args += ["-i", f"audio={c.mic_device}"]
        args += ["-map", "0:v", "-vf", "format=yuv420p"]
        args += ["-c:v", "libx264", "-preset", "ultrafast"]
        args += ["-crf", str(c.crf), "-g", str(c.framerate * 2)]
        if c.mic_device:
            # Keep audio out of any filter_complex shared with video: ffmpeg then
            # drops most of the screen frames.
            if c.auto_level:  # levelled on save; stay lossless until then
                args += ["-map", "1:a", "-af", "aresample=48000", "-c:a", "pcm_s16le"]
            else:
                chain = f"volume={max(0, c.mic_volume) / 100:.2f}"
                if c.noise_cancellation:
                    chain += "," + NOISE_REDUCTION
                args += ["-map", "1:a", "-af", chain + ",aresample=48000"]
                args += ["-c:a", "aac", "-b:a", "160k"]
        args += [str(self.video)]
        return args

    def start(self, exe):
        self.proc = subprocess.Popen(
            self.command(exe),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=CREATE_NO_WINDOW,
        )
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        for raw in iter(self.proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            self.log.append(line)
            del self.log[:-60]
            if not self.started.is_set() and (line.startswith("Output #0") or "Press [q]" in line):
                self.started.set()
                if self.cfg.system_audio:
                    self.loopback = LoopbackWriter(self.sys_wav)
                    self.loopback.start()
        self.started.set()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self, kill=False):
        if self.loopback:
            self.loopback.stop()
        if self.proc and self.proc.poll() is None:
            try:
                if kill:
                    self.proc.kill()
                else:
                    self.proc.stdin.write(b"q")
                    self.proc.stdin.flush()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.loopback:
            self.loopback.join(timeout=5)

    def error_text(self):
        lines = [l for l in self.log if l and not l.startswith("  ")]
        return "\n".join(lines[-8:]) or "ffmpeg exited unexpectedly."


# ----------------------------------------------------------------------------- recorder
class Recorder(QObject):
    state_changed = Signal(str)  # idle | starting | recording | paused | saving
    error = Signal(str)
    saved = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "idle"
        self.cfg = None
        self.workdir = None
        self.segments = []
        self._accum = 0.0
        self._seg_start = None

    # -- state -----------------------------------------------------------------
    def _set_state(self, state):
        self.state = state
        self.state_changed.emit(state)

    def elapsed(self) -> float:
        extra = time.monotonic() - self._seg_start if self._seg_start else 0.0
        return self._accum + extra

    @property
    def active(self):
        return self.state in ("starting", "recording", "paused")

    # -- control ---------------------------------------------------------------
    def start(self, cfg: RecordingConfig):
        if self.active or self.state == "saving":
            return
        exe = ffmpeg_path()
        if not exe:
            self.error.emit("ffmpeg was not found. Put ffmpeg.exe next to pkcap or on your PATH.")
            return
        out = Path(cfg.output_dir)
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.error.emit(f"Cannot create the output folder:\n{exc}")
            return
        self.cfg = cfg
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.workdir = out / f".pkcap_tmp_{stamp}"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.segments = []
        self._accum = 0.0
        self._set_state("starting")
        self._start_segment()

    def _start_segment(self):
        seg = Segment(self.cfg, len(self.segments), self.workdir)
        self.segments.append(seg)
        seg.start(ffmpeg_path())
        seg.started.wait(timeout=15)
        if not seg.alive():
            msg = seg.error_text()
            self.segments.pop()
            self.error.emit(f"Recording failed to start:\n\n{msg}")
            if self.segments:  # a resume failed: keep what was already recorded
                self._set_state("paused")
                self.stop()
            else:
                self._discard()
                self._set_state("idle")
            return False
        self._seg_start = time.monotonic()
        self._set_state("recording")
        return True

    def _close_segment(self, kill=False):
        if self.segments:
            self.segments[-1].stop(kill=kill)
        if self._seg_start:
            self._accum += time.monotonic() - self._seg_start
            self._seg_start = None

    def check_alive(self):
        """Call periodically: reports an ffmpeg crash mid-recording."""
        if self.state == "recording" and self.segments and not self.segments[-1].alive():
            msg = self.segments[-1].error_text()
            self._close_segment()
            self.error.emit(f"Recording stopped unexpectedly:\n\n{msg}")
            self.stop()

    def pause(self):
        if self.state == "recording":
            self._close_segment()
            self._set_state("paused")

    def resume(self):
        if self.state == "paused":
            self._start_segment()

    def toggle_pause(self):
        if self.state == "recording":
            self.pause()
        elif self.state == "paused":
            self.resume()

    def cancel(self):
        if not self.active:
            return
        self._close_segment(kill=True)
        self._discard()
        self._set_state("idle")

    def restart(self):
        if not self.active:
            return
        cfg = self.cfg
        self.cancel()
        self.start(cfg)

    def stop(self):
        if not self.active:
            return
        self._close_segment()
        self._set_state("saving")
        threading.Thread(target=self._finalize, daemon=True).start()

    # -- finishing -------------------------------------------------------------
    def _discard(self):
        if self.workdir and self.workdir.exists():
            shutil.rmtree(self.workdir, ignore_errors=True)
        self.workdir = None
        self.segments = []
        self._accum = 0.0
        self._seg_start = None

    def _run(self, args):
        proc = subprocess.run(
            [ffmpeg_path(), "-hide_banner", "-y", "-loglevel", "error", *args],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip()[-800:])

    def _mic_filter(self, segments) -> str:
        """Filters for the mic track on save; the same for every segment. Empty = leave as is."""
        files = [s.video for s in segments if s.has_mic]
        if not files or not self.cfg.auto_level:
            return ""
        return level_filter(files, self.cfg.noise_cancellation)

    def _mux_segment(self, seg: Segment, mic_filter: str) -> Path:
        has_sys = seg.sys_wav.exists() and seg.sys_wav.stat().st_size > 1024
        if not has_sys and not mic_filter:
            return seg.video
        out = seg.video.with_name(seg.video.stem + "_mux.mkv")
        args = ["-i", str(seg.video)]
        if has_sys:
            args += ["-i", str(seg.sys_wav)]
        args += ["-map", "0:v", "-c:v", "copy"]
        mic = f"[0:a]{mic_filter or 'anull'}"
        if not has_sys:
            args += ["-filter_complex", f"{mic}[a]", "-map", "[a]"]
        elif seg.has_mic and not self.cfg.separate_tracks:
            mix = f"{mic}[m];[m][1:a]amix=inputs=2:duration=first:normalize=0"
            if mic_filter:
                mix += "," + LIMITER
            args += ["-filter_complex", f"{mix}[a]", "-map", "[a]"]
        elif seg.has_mic:
            args += ["-filter_complex", f"{mic}[a]", "-map", "[a]", "-map", "1:a"]
        else:
            args += ["-map", "1:a"]
        args += ["-c:a", "aac", "-aac_coder", "fast", "-b:a", "192k", "-ar", "48000"]
        if has_sys:
            args += ["-shortest"]
        args += [str(out)]
        if has_sys and seg.has_mic and self.cfg.separate_tracks:
            args[-1:-1] = ["-metadata:s:a:0", "title=Microphone", "-metadata:s:a:1", "title=System"]
        self._run(args)
        return out

    def _finalize(self):
        try:
            segments = [
                s for s in self.segments if s.video.exists() and s.video.stat().st_size >= 1024
            ]
            if not segments:
                raise RuntimeError("Nothing was recorded.")
            mic_filter = self._mic_filter(segments)
            parts = [self._mux_segment(s, mic_filter) for s in segments]
            joined = self.workdir / "joined.mkv"
            if len(parts) == 1:
                joined = parts[0]
            else:
                listing = self.workdir / "concat.txt"
                listing.write_text(
                    "".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8"
                )
                self._run(
                    [
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        str(listing),
                        "-map",
                        "0",
                        "-c",
                        "copy",
                        str(joined),
                    ]
                )
            name = datetime.now().strftime("pkcap_%Y-%m-%d_%H-%M-%S.mp4")
            final = Path(self.cfg.output_dir) / name
            trim = []
            if self.cfg.trim_minutes and self._accum > self.cfg.trim_minutes * 60:
                trim = ["-sseof", f"-{self.cfg.trim_minutes * 60}"]
            self._run(
                [
                    *trim,
                    "-i",
                    str(joined),
                    "-map",
                    "0",
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(final),
                ]
            )
            self._discard()
            self._set_state("idle")
            self.saved.emit(str(final))
        except Exception as exc:
            keep = self.workdir
            self._set_state("idle")
            self.error.emit(
                f"Saving the recording failed:\n\n{exc}\n\nRaw segments were kept in:\n{keep}"
            )
