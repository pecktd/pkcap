# pkcap

A lightweight screen recorder for Windows with a classic desktop look.

The settings are part of the main window, so you can record straight away after launching.
Recordings are saved as H.264/AAC `.mp4` files.

## Features

- **Area or full-screen capture.** A dashed frame marks the recording area. Drag its
  handles to resize it, drag the border or the centre button to move it, or type an exact
  size into the width x height box in its corner. A lock button keeps the aspect ratio.
  **Select area...** dims the screen so you can drag out a new area; a single click takes
  the whole monitor.
- **Webcam** picture-in-picture. The camera appears as a small window on screen and is
  recorded with it. Drag it to move it; use the mouse wheel or the corner grip to resize it.
  It can be flipped left-right or switched to 720p.
- **Microphone** with a live level meter and optional background-noise reduction. The voice is
  brought to a normal listening level (-16 LUFS) when the recording is saved; turn that off to
  set the level yourself (0-200%).
- **System sound** (what you hear), mixed with the microphone or kept on a separate track.
- **Pause / continue, discard, and discard-and-start-over** from a floating control bar,
  the tray icon or global hotkeys.
- **3-2-1 count** before recording starts (press Esc to abort).
- **Rolling recording:** leave it running; on stop only the most recent minutes are saved,
  handy for catching a hard-to-reproduce crash.
- **Timer:** begin at a set date and time, and/or record for a set length.
- **Pointer:** show the mouse pointer in the video or leave it out.
- pkcap's own frame, toolbar and countdown are kept out of the video.

## Default hotkeys

| Action                 | Hotkey           |
|------------------------|------------------|
| Record / stop          | Ctrl + Alt + F12 |
| Pause / continue       | Ctrl + Alt + F11 |
| Discard the recording  | Ctrl + Alt + F9  |
| Discard and start over | Ctrl + Alt + F10 |

To change a hotkey, open the **Hotkeys** tab, click its field and press the new combination.
Backspace clears it. The hotkeys work system-wide, even when pkcap is hidden. If another
program already uses a combination, the status bar says so.

## Running from source

Requirements: Windows 10 (2004) or later, Python 3.10+, and `ffmpeg` on the PATH (or
`ffmpeg.exe` in `bin\` next to the `pkcap` package).

```bat
pip install -r requirements.txt
pythonw pkcap.pyw
```

`python -m pkcap` also works and keeps a console open for debugging.

## Building a standalone folder

```bat
pip install pyinstaller pillow
build.bat
```

This produces `dist\pkcap\pkcap.exe` and copies `ffmpeg.exe` from the PATH into the same
folder. The full ffmpeg build is about 200 MB of the total. A smaller "essentials" ffmpeg
build works just as well, because pkcap only uses gdigrab, dshow, libx264 and aac.

## Where things are

- Settings: `%APPDATA%\pkcap\settings.json`
- Recordings: `%USERPROFILE%\Videos\pkcap` by default (change it on the Video tab)
- While recording, segments go into a hidden `.pkcap_tmp_*` folder inside the output folder.
  It is removed once the final file has been written. If saving fails, the folder is kept so
  nothing is lost.

## How it works

| Module              | Role                                                                 |
|---------------------|----------------------------------------------------------------------|
| `pkcap/app.py`      | Main window, settings tabs, tray icon, hotkeys, recording control    |
| `pkcap/recorder.py` | ffmpeg segments, system-audio thread, joining/trimming on stop       |
| `pkcap/audio.py`    | Mic levelling on save, live mic meter                                |
| `pkcap/region.py`   | Recording frame, size toolbar, drag-to-select overlay                |
| `pkcap/webcam.py`   | On-screen webcam window (Qt Multimedia)                              |
| `pkcap/widgets.py`  | Recording toolbar, countdown, schedule dialog, hotkey field          |
| `pkcap/theme.py`    | Classic palette, 3D bevels, gradient title bars, icons               |
| `pkcap/winutil.py`  | Monitors, DPI mapping, capture exclusion, global hotkeys (Win32)     |
| `pkcap/devices.py`  | Locating ffmpeg, listing microphones                                 |
| `pkcap/settings.py` | Persistent settings                                                  |

Each record/resume cycle runs one ffmpeg process: `gdigrab` captures the screen and `dshow`
captures the microphone, both encoded with x264 `ultrafast` into a Matroska segment. A Python
thread records system audio through WASAPI loopback (the `soundcard` package) into a WAV
next to each segment. On stop, the mic is measured and levelled, each segment is muxed with its system audio, the segments are
concatenated, trimmed if rolling recording is on, and remuxed to MP4. The video is never
re-encoded after capture.

## Notes and limits

- Capture is GDI-based. It suits desktop apps and windowed programs; exclusive-fullscreen
  games may record black.
- A recording area that spans monitors with different scaling factors is mapped using the
  monitor under its centre.
- When **No control bar during full-screen recordings** is on, control the recording with
  the hotkeys or the tray icon.

## Feedback and bug reports

pkcap is in beta, so feedback is very welcome. To report a bug or suggest a feature,
[open an issue](https://github.com/pecktd/pkcap/issues/new) on GitHub (you need a free
GitHub account). Please check the [existing issues](https://github.com/pecktd/pkcap/issues)
first in case it has already been reported.

A bug report is most useful when it includes:

- the pkcap version (shown on the **About** tab) and your Windows version
- what you did, what you expected, and what happened instead
- your settings, if they matter (e.g. area or full screen, webcam, rolling recording)
- any error shown in the status bar, or the console output from `python -m pkcap` if you run
  from source

## License

pkcap's source code is released under the MIT License (see `LICENSE`).

The standalone build bundles third-party software under its own licences: FFmpeg (GPL v3),
Qt / PySide6 (LGPL v3), Python (PSF), SoundCard and NumPy (BSD). See
`THIRD_PARTY_NOTICES.txt` and the `licenses` folder. `build.bat` copies all of them into
`dist\pkcap`.
