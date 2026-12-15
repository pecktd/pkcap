"""Build the pkcap icons from the cap artwork in assets/pkcap_source.png.

Writes:
- assets/pkcap.ico  multi-size Windows icon for the exe (16-256 px)
- assets/pkcap.png  512 px square, for the README / website
- pkcap/icon.png    256 px square, loaded at runtime by theme.app_icon()
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "assets" / "pkcap_source.png"
PAD = 0.03  # margin around the cap, as a fraction of the square side


def square_art() -> Image.Image:
    """Crop the artwork to the cap (ignoring faint edge pixels) and centre it on a square."""
    im = Image.open(SOURCE).convert("RGBA")
    bbox = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    cap = im.crop(bbox)
    side = int(max(cap.size) * (1 + 2 * PAD))
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(cap, ((side - cap.width) // 2, (side - cap.height) // 2))
    return sq


def main() -> None:
    art = square_art()
    art.resize((512, 512), Image.LANCZOS).save(ROOT / "assets" / "pkcap.png")
    art.resize((256, 256), Image.LANCZOS).save(ROOT / "pkcap" / "icon.png")
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    images = [art.resize((s, s), Image.LANCZOS) for s in sizes]
    images[-1].save(
        ROOT / "assets" / "pkcap.ico",
        sizes=[im.size for im in images],
        append_images=images[:-1],
    )
    print("wrote", ROOT / "assets" / "pkcap.ico")


if __name__ == "__main__":
    main()
