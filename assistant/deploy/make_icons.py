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


def sparkle(draw, cx, cy, r, fill):
    pts = []
    for i in range(8):
        a = math.pi / 4 * i - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.28
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    draw.polygon(pts, fill=fill)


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
    ImageDraw.Draw(mask).ellipse((560, 100, 980, 520), fill=150)
    img.paste((10, 100, 255), mask=mask.filter(ImageFilter.GaussianBlur(140)))
    d = ImageDraw.Draw(img)
    text_center(d, "YPA", 310, "white", dy=40)
    sparkle(d, 770, 300, 105, (64, 156, 255))
    sparkle(d, 640, 215, 42, (140, 196, 255))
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
    names = sys.argv[1:] or list(STYLES)
    for n in names:
        build(n)
