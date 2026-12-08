"""Render the pkcap cap icon to assets/pkcap.ico and assets/pkcap.png."""

import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkcap import theme  # noqa: E402


def main():
    app = QApplication(sys.argv)  # noqa: F841
    out = Path(__file__).resolve().parent / "assets"
    out.mkdir(exist_ok=True)
    icon = theme.app_icon()
    icon.pixmap(256, 256).save(str(out / "pkcap.png"))
    from io import BytesIO

    from PIL import Image

    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        icon.pixmap(size, size).save(buf, "PNG")
        images.append(Image.open(BytesIO(bytes(buf.data()))).convert("RGBA"))
    images[-1].save(out / "pkcap.ico", sizes=[im.size for im in images], append_images=images[:-1])
    print("wrote", out / "pkcap.ico")


if __name__ == "__main__":
    main()
