"""Build Subcaste Sound brand assets for the app from the master logo.

    python tools/make_brand_assets.py [path/to/logo.webp]

Source: app/speakersim_app/theme/brand/source/subcaste_logo_black.webp
(the 2500x1226 "bumper on black" logo). Outputs go next to it, in brand/:
    logo_full.png      transparent full logo (for dark backgrounds), 1200 px wide
    logo_toolbar.png   transparent full logo, 64 px tall (2x for HiDPI 32 px)
    monogram.png       interlocking SS monogram, transparent, 512x512
    app_icon.png       monogram on a rounded black tile, 1024x1024
    app.ico            Windows icon (16..256)
The master artwork is red; every output is recoloured to Subcaste pink (theme.BRAND_RED) by to_pink().
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "app" / "speakersim_app" / "theme" / "brand"
SRC = BRAND / "source" / "subcaste_logo_black.webp"


PINK = (242, 68, 154)  # theme.BRAND_RED (Subcaste pink)


def to_pink(im: Image.Image) -> Image.Image:
    """The master logo's red becomes Subcaste pink; whites, greys and the bevel shading keep their brightness.

    Each pixel is split into a grey part (its smallest channel) and a red part (how far red rises above the
    other two). The red part is redrawn in pink, scaled so that full red (255) maps to full pink.
    """
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    grey = a.min(axis=2, keepdims=True)
    red = np.clip(a[..., :1] - a[..., 1:].max(axis=2, keepdims=True), 0, None)
    rest = a - grey - np.concatenate([red, np.zeros_like(red), np.zeros_like(red)], axis=2)
    out = grey + rest + red * (np.array(PINK, np.float32) / PINK[0])
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def key_out_black(im: Image.Image) -> Image.Image:
    """Logo is drawn on pure black: alpha from brightness, colour un-premultiplied."""
    a = np.asarray(im.convert("RGB")).astype(np.float32) / 255.0
    alpha = np.clip(a.max(axis=2) * 1.6, 0, 1)  # gain keeps the dark bevel shading mostly opaque
    rgb = np.where(alpha[..., None] > 1e-3, np.clip(a / np.maximum(alpha[..., None], 1e-3), 0, 1), 0)
    out = np.dstack([rgb, alpha]) * 255
    return Image.fromarray(out.astype(np.uint8), "RGBA")


def trim(im: Image.Image, pad: int = 0) -> Image.Image:
    bbox = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(bbox)
    if pad:
        canvas = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
        canvas.paste(im, (pad, pad))
        im = canvas
    return im


def monogram(src_rgb: Image.Image) -> Image.Image:
    m = src_rgb.crop((40, 30, 1045, 1170)).copy()  # SS region (source pixel coords)
    d = ImageDraw.Draw(m)
    d.rectangle((665, 985, m.width, m.height), fill=(0, 0, 0))  # remove the "oun" of "Sound"
    return trim(key_out_black(m))


def square(im: Image.Image, size: int, fill: float = 0.86) -> Image.Image:
    s = fill * size / max(im.size)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
    return canvas


def tile(mono: Image.Image, size: int = 1024) -> Image.Image:
    """Monogram on a rounded black tile with a thin pink keyline (app/taskbar icon)."""
    r = size // 5
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=r, fill=(12, 12, 13, 255))
    k = max(2, size // 128)
    d.rounded_rectangle((k, k, size - 1 - k, size - 1 - k), radius=r - k, outline=PINK + (255,), width=k)
    glyph = square(mono, size, fill=0.74)
    shadow = Image.new("RGBA", glyph.size, (0, 0, 0, 0))
    shadow.putalpha(glyph.getchannel("A").filter(ImageFilter.GaussianBlur(size // 90)))
    base.alpha_composite(shadow, (0, size // 120))
    base.alpha_composite(glyph)
    return base


def main(src: Path | None = None):
    BRAND.mkdir(parents=True, exist_ok=True)
    if src is not None:
        SRC.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, SRC)
    rgb = to_pink(Image.open(SRC))
    full = trim(key_out_black(rgb), pad=8)
    full.resize((1200, round(full.height * 1200 / full.width)), Image.LANCZOS).save(BRAND / "logo_full.png")
    full.resize((round(full.width * 64 / full.height), 64), Image.LANCZOS).save(BRAND / "logo_toolbar.png")
    mono = monogram(rgb)
    square(mono, 512, fill=0.96).save(BRAND / "monogram.png")
    ic = tile(mono)
    ic.save(BRAND / "app_icon.png")
    ic.save(BRAND / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    ic.save(BRAND / "app.icns")  # macOS app icon
    print("brand assets written to", BRAND)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
