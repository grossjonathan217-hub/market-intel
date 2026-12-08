"""Erzeugt die App-Symbole (YPA) als PNG in app/web/icons/. Aufruf: python deploy/make_icons.py"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 1024  # Grundgröße, wird herunterskaliert
OUT = os.path.join(os.path.dirname(__file__), "..", "app", "web", "icons")
FONT = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
FONT_B = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
BLUE1, BLUE2 = (10, 132, 255), (0, 64, 221)


def gradient(c1, c2, diag=True):
    img = Image.new("RGB", (S, S))
    px = img.load()
    for y in range(S):
        for x in range(S):
            t = ((x + y) / (2 * S)) if diag else y / S
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return img


def text_center(draw, txt, size, fill, font=FONT, dy=0, tracking=-0.02):
    f = ImageFont.truetype(font, size)
    widths = [draw.textlength(ch, font=f) for ch in txt]
    track = size * tracking
    total = sum(widths) + track * (len(txt) - 1)
    box = draw.textbbox((0, 0), txt, font=f)
    h = box[3] - box[1]
    x = (S - total) / 2
    y = (S - h) / 2 - box[1] + dy
    for ch, w in zip(txt, widths):
        draw.text((x, y), ch, font=f, fill=fill)
        x += w + track


def sparkle_pts(cx, cy, r, waist=0.12, steps=24):
    """Geschwungener 4-Zacken-Stern (wie ein Funkeln)."""
    tips = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    pts = []
    for i in range(4):
        p0, p2 = tips[i], tips[(i + 1) % 4]
        ctrl = (cx + ((p0[0] + p2[0]) / 2 - cx) * waist * 2, cy + ((p0[1] + p2[1]) / 2 - cy) * waist * 2)
        for k in range(steps):
            t = k / steps
            pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * ctrl[0] + t * t * p2[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * ctrl[1] + t * t * p2[1]))
    return pts


def sparkle(img, cx, cy, r, fill, glow=True):
    """Funkeln mit weichem Leuchten."""
    if glow:
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).ellipse((cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9), fill=170)
        img.paste((40, 130, 255), mask=m.filter(ImageFilter.GaussianBlur(r * 0.6)))
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).polygon(sparkle_pts(cx, cy, r * 1.08), fill=200)
        img.paste((70, 160, 255), mask=m.filter(ImageFilter.GaussianBlur(r * 0.12)))
    ImageDraw.Draw(img).polygon(sparkle_pts(cx, cy, r), fill=fill)
    # heller Kern
    ImageDraw.Draw(img).polygon(sparkle_pts(cx, cy, r * 0.45, waist=0.18), fill=(225, 240, 255))


def classic():
    img = gradient(BLUE1, BLUE2)
    d = ImageDraw.Draw(img)
    text_center(d, "YPA", 330, "white")
    return img


def bubble():
    img = gradient(BLUE1, BLUE2)
    shadow = Image.new("L", (S, S), 0)
    sd = ImageDraw.Draw(shadow)
    box = (170, 230, 854, 730)
    sd.rounded_rectangle((box[0], box[1] + 18, box[2], box[3] + 18), 150, fill=90)
    sd.polygon([(300, 700), (250, 850), (440, 718)], fill=90)
    img.paste((0, 30, 120), mask=shadow.filter(ImageFilter.GaussianBlur(24)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, 150, fill="white")
    d.polygon([(300, 690), (240, 840), (450, 712)], fill="white")
    text_center(d, "YPA", 250, BLUE2, dy=-32)
    return img


def spark():
    img = gradient((28, 28, 34), (5, 5, 8), diag=False)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((520, 120, 1000, 600), fill=120)
    img.paste((10, 100, 255), mask=mask.filter(ImageFilter.GaussianBlur(150)))
    d = ImageDraw.Draw(img)
    text_center(d, "YPA", 300, "white", dy=50)
    # Funkeln: großes auf der Spitze des A, weitere drumherum
    sparkle(img, 712, 372, 118, (64, 156, 255))
    sparkle(img, 858, 262, 46, (120, 186, 255))
    sparkle(img, 214, 360, 40, (100, 175, 255))
    sparkle(img, 840, 690, 30, (90, 165, 255))
    sparkle(img, 300, 700, 20, (110, 180, 255), glow=False)
    d = ImageDraw.Draw(img)
    for x, y, r in ((600, 300, 7), (930, 400, 6), (160, 520, 5), (560, 730, 6), (780, 170, 5)):
        d.ellipse((x - r, y - r, x + r, y + r), fill=(150, 200, 255))
    return img


def ring():
    img = Image.new("RGB", (S, S), (246, 247, 251))
    ringimg = gradient((40, 160, 255), (0, 60, 210))
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((130, 130, 894, 894), fill=255)
    md.ellipse((190, 190, 834, 834), fill=0)
    img.paste(ringimg, mask=mask)
    d = ImageDraw.Draw(img)
    text_center(d, "YPA", 240, BLUE2)
    return img


def y_mono():
    img = gradient(BLUE1, BLUE2)
    d = ImageDraw.Draw(img)
    text_center(d, "Y", 560, "white", dy=-70)
    text_center(d, "P A", 150, (220, 235, 255), font=FONT_B, dy=300, tracking=0.08)
    return img


STYLES = {"klassisch": classic, "blase": bubble, "funke": spark, "ring": ring, "y": y_mono}
SIZES = (180, 192, 512)


def build(name):
    big = STYLES[name]()
    for s in SIZES:
        big.resize((s, s), Image.LANCZOS).save(os.path.join(OUT, f"{name}-{s}.png"), optimize=True)
    return big


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    names = sys.argv[1:] or ["funke"]
    for n in names:
        build(n)
