"""Draws the app icon (app/icon.ico, app/web/icon.png). Run: uv run --with pillow installer/make_icon.py"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
S = 1024


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # rounded tile with a blue -> violet diagonal gradient
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    a, b = (59, 130, 246), (139, 92, 246)
    for i in range(2 * S):
        t = i / (2 * S)
        c = tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3))
        gd.line([(i, 0), (0, i)], fill=c + (255,), width=2)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=220, fill=255)
    img.paste(grad, (0, 0), mask)
    # field: center line + circle, ball in the middle
    w = 34
    d.rounded_rectangle([170, 230, S - 170, S - 230], radius=90, outline=(255, 255, 255, 120), width=w)
    d.line([(S // 2, 230), (S // 2, S - 230)], fill=(255, 255, 255, 120), width=w)
    r = 150
    d.ellipse([S // 2 - r, S // 2 - r, S // 2 + r, S // 2 + r], fill=(255, 255, 255, 255))
    # boost streak
    d.polygon([(250, 470), (360, 512), (250, 554)], fill=(255, 196, 64, 255))
    return img


if __name__ == "__main__":
    im = draw()
    im.save(ROOT / "app" / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    im.resize((256, 256), Image.LANCZOS).save(ROOT / "app" / "web" / "icon.png")
    print("icon written")
