"""Draws the app icons in icons/ (white snowflake on navy). Run: python3 make_icons.py (needs Pillow)."""
import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "icons"
NAVY, WHITE = (15, 76, 138, 255), (255, 255, 255, 255)


def flake(d, cx, cy, R, w, col):
    for a in range(6):
        t = math.radians(a * 60 + 90)
        d.line([(cx, cy), (cx + R * math.cos(t), cy - R * math.sin(t))], fill=col, width=w)
        for f in (0.55, 0.78):                      # side branches
            bx, by = cx + R * f * math.cos(t), cy - R * f * math.sin(t)
            for s in (-1, 1):
                u = t + s * math.radians(42)
                L = R * (0.32 if f < 0.7 else 0.22)
                d.line([(bx, by), (bx + L * math.cos(u), by - L * math.sin(u))], fill=col, width=max(2, int(w * .8)))
    d.ellipse([cx - w * .9, cy - w * .9, cx + w * .9, cy + w * .9], fill=col)


def icon(size, pad, name, maskable=False):
    S = size * 4                                    # draw big, shrink for smooth edges
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=0 if maskable else int(S * .22), fill=NAVY)
    flake(d, S / 2, S / 2, S * (0.5 - pad), int(S * .055), WHITE)
    im.resize((size, size), Image.LANCZOS).save(OUT / name)


OUT.mkdir(exist_ok=True)
icon(192, .17, "icon-192.png")
icon(512, .17, "icon-512.png")
icon(180, .17, "apple-touch-icon.png")
icon(512, .27, "maskable-512.png", maskable=True)   # Android crops these to a circle or squircle
# Android status-bar badge: white snowflake on transparent
S = 288
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
flake(ImageDraw.Draw(im), S / 2, S / 2, S * .42, int(S * .07), WHITE)
im.resize((72, 72), Image.LANCZOS).save(OUT / "badge-72.png")
