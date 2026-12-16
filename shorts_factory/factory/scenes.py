"""Backgrounds, particles and blocky-avatar characters drawn with Pillow."""
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
GROUND_Y = 1580
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"

PRESETS = {
    "party_town": dict(sky=("#12042a", "#5a1877"), ground="#22113a", bld=("#2b1747", "#3a1f5e"),
                       lit=.7, win="#ffd36b", stars=True, beams=True, particles="confetti"),
    "night_street": dict(sky=("#070b1f", "#25306a"), ground="#1a1d2c", bld=("#141a35", "#1f2850"),
                         lit=.35, win="#ffcf70", stars=True, lamps=True),
    "blackout": dict(sky=("#020309", "#0b0f22"), ground="#090a12", bld=("#0a0d1c", "#0f1428"),
                     lit=0.0, win="#000000", stars=True, dark=True),
    "gaming_night": dict(sky=("#050a24", "#1d1250"), ground="#141028", bld=("#12163a", "#1a1d4a"),
                         lit=.8, win="#59d6ff", stars=True),
    "snow_town": dict(sky=("#7fb4f0", "#e4f1ff"), ground="#f5f9ff", bld=("#c9737a", "#7aa6c9"),
                      lit=.25, win="#fff1b0", particles="snow", roofs="#ffffff"),
    "snow_night": dict(sky=("#0e1a3d", "#3b4f8a"), ground="#dfe8f7", bld=("#5a3e5e", "#3e5a7a"),
                       lit=.8, win="#ffd77a", particles="snow", roofs="#ffffff", stars=True),
    "dawn": dict(sky=("#4b5bc4", "#ffc48c"), ground="#5a4a3a", bld=("#6b5a8a", "#8a6a7a"),
                 lit=.08, win="#ffe0a0", sun=("#ffd27a", 1250)),
    "morning": dict(sky=("#6fb7ff", "#ffe6c4"), ground="#7a9a5a", bld=("#d98e6a", "#e8b86a"),
                    lit=0.0, win="#ffffff", sun=("#fff0a8", 560)),
    "park_day": dict(sky=("#4aa8ff", "#c8ecff"), ground="#62b84a", trees=True, sun=("#fff4a8", 420)),
    "park_night": dict(sky=("#05081c", "#1c2550"), ground="#183420", trees=True, stars=True,
                       particles="fireworks", dark_trees=True),
    "kitchen": dict(interior=True, wall=("#f7dcae", "#e9bf86"), floor="#a8683f", tiles="#ffffff"),
    "bakery": dict(interior=True, wall=("#ffe7c2", "#f3c98f"), floor="#8a5a3a", tiles="#f8efe4",
                   shelves=True),
    "gym": dict(interior=True, wall=("#2d3e66", "#22304f"), floor="#c98b4f", stripes=True),
    "cozy_room": dict(interior=True, wall=("#e8a99a", "#d98c7c"), floor="#7a4a3a", shelves=True),
    "station": dict(sky=("#030512", "#121a38"), ground="#15151c", bld=("#1d2233", "#262c40"),
                    lit=0.0, win="#000", stars=True, towers=True),
}


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _grad(top, bottom, h=H):
    a, b = np.array(_hex(top), float), np.array(_hex(bottom), float)
    t = np.linspace(0, 1, h)[:, None]
    col = (a * (1 - t) + b * t).astype(np.uint8)
    return np.repeat(col[:, None, :], W, axis=1)


def build_background(name, seed=0):
    """Static layer for a scene (cached per beat)."""
    p = PRESETS[name]
    rnd = random.Random(seed)
    if p.get("interior"):
        img = Image.fromarray(_grad(*p["wall"]))
        d = ImageDraw.Draw(img)
        if p.get("tiles"):
            for y in range(900, GROUND_Y - 260, 70):
                for x in range(-35 if (y // 70) % 2 else 0, W, 70):
                    d.rectangle([x + 3, y + 3, x + 67, y + 67], outline=p["tiles"], width=3)
        if p.get("window_night") or p.get("window_snow"):
            d.rounded_rectangle([300, 380, 780, 800], 20, fill="#121a3f" if p.get("window_night") else "#bcd9ff",
                                outline="#ffffff", width=14)
            d.line([540, 380, 540, 800], fill="#ffffff", width=10)
            d.line([300, 590, 780, 590], fill="#ffffff", width=10)
            if p.get("window_night"):
                d.ellipse([640, 430, 720, 510], fill="#fff4c4")
        if p.get("shelves"):
            for y in (560, 760):
                d.rectangle([90, y, 990, y + 22], fill="#8a5a3a")
        if p.get("stripes"):
            d.rectangle([0, 1100, W, 1130], fill="#f2b632")
            # hoop
            d.rectangle([430, 420, 650, 560], outline="#ffffff", width=10)
            d.ellipse([470, 560, 610, 600], outline="#ff6a2a", width=10)
        d.rectangle([0, GROUND_Y - 260, W, H], fill=p["floor"])
        for x in range(0, W, 120):
            d.line([x, GROUND_Y - 260, x - 200, H], fill=tuple(max(0, c - 18) for c in _hex(p["floor"])), width=4)
        return img
    img = Image.fromarray(_grad(*p["sky"]))
    d = ImageDraw.Draw(img)
    if p.get("sun"):
        col, y = p["sun"]
        for r, a in ((260, 40), (190, 80), (130, 255)):
            ov = Image.new("RGBA", (W, H))
            ImageDraw.Draw(ov).ellipse([780 - r, y - r, 780 + r, y + r], fill=_hex(col) + (a,))
            img.paste(ov, (0, 0), ov)
        d = ImageDraw.Draw(img)
    if p.get("stars"):
        for _ in range(110):
            x, y = rnd.randrange(W), rnd.randrange(0, 1000)
            r = rnd.choice((1, 2, 2, 3))
            d.ellipse([x - r, y - r, x + r, y + r], fill="#ffffff")
    if p.get("towers"):
        for x in (180, 880):
            d.line([x - 90, GROUND_Y - 120, x, 700], fill="#3b4360", width=12)
            d.line([x + 90, GROUND_Y - 120, x, 700], fill="#3b4360", width=12)
            for y in (850, 1000, 1150):
                d.line([x - 70, y, x + 70, y], fill="#3b4360", width=8)
        d.line([180, 760, 880, 760], fill="#3b4360", width=4)
    if p.get("trees"):
        for k in range(7):
            x = rnd.randrange(-50, W + 50)
            y = GROUND_Y - 200 + rnd.randrange(-60, 40)
            r = rnd.randrange(110, 170)
            trunk = "#3a2a1a" if p.get("dark_trees") else "#7a5230"
            leaf = "#0f2a18" if p.get("dark_trees") else rnd.choice(["#3f9a3a", "#4caf50", "#2e8b3e"])
            d.rectangle([x - 18, y, x + 18, GROUND_Y - 120], fill=trunk)
            d.ellipse([x - r, y - r * 1.4, x + r, y + r * .4], fill=leaf)
    if "bld" in p:
        x = -40
        while x < W:
            bw = rnd.randrange(130, 230)
            bh = rnd.randrange(380, 820)
            top = GROUND_Y - 120 - bh
            col = p["bld"][rnd.randrange(2)]
            d.rectangle([x, top, x + bw, GROUND_Y], fill=col)
            if p.get("roofs"):
                d.polygon([(x - 10, top), (x + bw / 2, top - 70), (x + bw + 10, top)], fill=p["roofs"])
            for wy in range(top + 40, GROUND_Y - 160, 90):
                for wx in range(x + 24, x + bw - 50, 70):
                    if rnd.random() < p.get("lit", 0):
                        d.rectangle([wx, wy, wx + 38, wy + 52], fill=p["win"])
                    else:
                        d.rectangle([wx, wy, wx + 38, wy + 52], fill=tuple(max(0, c - 22) for c in _hex(col)))
            x += bw + rnd.randrange(0, 18)
    d.rectangle([0, GROUND_Y - 120, W, H], fill=p["ground"])
    d.rectangle([0, GROUND_Y - 120, W, GROUND_Y - 108], fill=tuple(min(255, c + 25) for c in _hex(p["ground"])))
    if p.get("lamps"):
        for x in (120, 960):
            d.rectangle([x - 8, 1000, x + 8, GROUND_Y - 110], fill="#3a3f55")
            ov = Image.new("RGBA", (W, H))
            ImageDraw.Draw(ov).polygon([(x, 1000), (x - 200, GROUND_Y - 110), (x + 200, GROUND_Y - 110)],
                                       fill=(255, 220, 140, 40))
            img.paste(ov, (0, 0), ov)
            d = ImageDraw.Draw(img)
            d.ellipse([x - 26, 980, x + 26, 1030], fill="#ffe7a0")
    return img


class Particles:
    def __init__(self, kind, seed=0, count=None):
        self.kind = kind
        r = np.random.default_rng(seed)
        n = count or {"confetti": 70, "snow": 90, "fireworks": 0, "sparks": 40}.get(kind, 0)
        self.x = r.uniform(0, W, n)
        self.y = r.uniform(-H, H, n)
        self.v = r.uniform(120, 320, n)
        self.ph = r.uniform(0, 6.28, n)
        self.size = r.uniform(8, 18, n)
        pal = ["#ff4f7b", "#ffd23f", "#3ee6a0", "#4fb3ff", "#b36bff", "#ffffff"]
        self.col = [pal[i % len(pal)] for i in range(n)]
        self.rng = r

    def draw(self, d, t):
        if self.kind == "fireworks":
            for k in range(4):
                period = 2.2
                tt = (t + k * .55) % period
                cyc = int((t + k * .55) // period)
                rr = random.Random(cyc * 13 + k)
                cx, cy = rr.randrange(150, 930), rr.randrange(200, 800)
                col = rr.choice(["#ff4f7b", "#ffd23f", "#3ee6a0", "#4fb3ff", "#ffffff"])
                if tt < 1.4:
                    rad = 260 * (1 - math.exp(-tt * 3))
                    a = max(0, 1 - tt / 1.4)
                    for j in range(18):
                        ang = j / 18 * 6.283
                        px, py = cx + math.cos(ang) * rad, cy + math.sin(ang) * rad + tt * tt * 60
                        s = 7 * a + 2
                        d.ellipse([px - s, py - s, px + s, py + s], fill=col)
            return
        for i in range(len(self.x)):
            y = (self.y[i] + self.v[i] * t) % (H + 100) - 50
            x = self.x[i] + math.sin(t * 1.5 + self.ph[i]) * 30
            s = self.size[i]
            if self.kind == "snow":
                s *= .6
                d.ellipse([x - s, y - s, x + s, y + s], fill="#ffffff")
            elif self.kind == "sparks":
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill="#ffe27a")
            else:
                ang = t * 4 + self.ph[i]
                dx, dy = math.cos(ang) * s, math.sin(ang) * s * .5
                d.polygon([(x - dx, y - dy), (x + dy, y - dx * .5), (x + dx, y + dy), (x - dy, y + dx * .5)],
                          fill=self.col[i])


def draw_beams(img, t):
    ov = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(ov)
    cols = [(255, 60, 160, 46), (60, 200, 255, 46), (255, 220, 80, 40)]
    for k, (bx, col) in enumerate(zip((180, 540, 900), cols)):
        ang = math.sin(t * 1.1 + k * 2) * .55 - math.pi / 2
        L = 1700
        spread = .12
        p1 = (bx + math.cos(ang - spread) * L, GROUND_Y - 120 + math.sin(ang - spread) * L)
        p2 = (bx + math.cos(ang + spread) * L, GROUND_Y - 120 + math.sin(ang + spread) * L)
        d.polygon([(bx, GROUND_Y - 120), p1, p2], fill=col)
    img.paste(ov, (0, 0), ov)


# ---------------------------------------------------------------- emoji -----
_emoji_font = None
_emoji_cache = {}


def emoji_img(ch, size):
    global _emoji_font
    key = (ch, size)
    if key in _emoji_cache:
        return _emoji_cache[key]
    if _emoji_font is None:
        _emoji_font = ImageFont.truetype(EMOJI_FONT, 109)
    im = Image.new("RGBA", (160, 160))
    ImageDraw.Draw(im).text((10, 10), ch, font=_emoji_font, embedded_color=True)
    bb = im.getbbox() or (0, 0, 1, 1)
    im = im.crop(bb)
    sc = size / max(im.size)
    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)
    _emoji_cache[key] = im
    return im


# ------------------------------------------------------------- avatars ------
def _shade(c, k):
    r, g, b = _hex(c)
    return (max(0, min(255, int(r * k))), max(0, min(255, int(g * k))), max(0, min(255, int(b * k))))


def _rot_rect(d, cx, cy, w, h, ang, fill):
    """Rectangle hanging from (cx,cy) rotated by ang (radians)."""
    ca, sa = math.cos(ang), math.sin(ang)
    pts = []
    for px, py in ((-w / 2, 0), (w / 2, 0), (w / 2, h), (-w / 2, h)):
        pts.append((cx + px * ca - py * sa, cy + px * sa + py * ca))
    d.polygon(pts, fill=fill)
    return pts


def draw_avatar(img, spec, x, feet_y, scale, t, mouth=0.0, mood="neutral", blink_seed=0):
    """Blocky, toy-like avatar. spec keys: skin, hair, hair_style, shirt, pants, acc, kind, emoji."""
    if spec.get("kind") == "emoji":
        size = int(300 * scale * spec.get("size", 1.0))
        hop = abs(math.sin(t * 5 + blink_seed)) * 30 * scale if mood == "happy" else 0
        hop += mouth * 25 * scale
        e = emoji_img(spec["emoji"], size)
        if spec.get("flip"):
            e = e.transpose(Image.FLIP_LEFT_RIGHT)
        img.paste(e, (int(x - e.width / 2), int(feet_y - e.height - hop)), e)
        return
    d = ImageDraw.Draw(img, "RGBA")
    S = 430 * scale
    happy = mood == "happy"
    jump = abs(math.sin(t * 6 + blink_seed)) * 40 * scale if happy else 0
    bob = math.sin(t * 2.4 + blink_seed) * 4 * scale + mouth * 6 * scale
    fy = feet_y - jump - bob
    skin, shirt, pants = spec.get("skin", "#f1c27d"), spec.get("shirt", "#4f8cff"), spec.get("pants", "#2f3542")
    hair = spec.get("hair", "#2b1b0e")
    leg_w, leg_h = S * .13, S * .27
    tor_w, tor_h = S * .40, S * .33
    head = S * .32
    # shadow
    d.ellipse([x - S * .28, feet_y - S * .03, x + S * .28, feet_y + S * .03], fill=(0, 0, 0, 80))
    # legs
    for sx in (-1, 1):
        d.rectangle([x + sx * S * .1 - leg_w / 2, fy - leg_h, x + sx * S * .1 + leg_w / 2, fy], fill=pants)
        d.rectangle([x + sx * S * .1 - leg_w / 2 - 3, fy - S * .04, x + sx * S * .1 + leg_w / 2 + 3, fy], fill="#1d1d1d")
    top = fy - leg_h - tor_h
    # arms
    swing = math.sin(t * 2.4 + blink_seed) * .08 + mouth * .35
    for sx in (-1, 1):
        ang = (-2.6 if happy else (.12 + swing * (1 if sx > 0 else .4))) * -sx
        if happy:
            ang = sx * (2.5 + math.sin(t * 9) * .2)
        pts = _rot_rect(d, x + sx * (tor_w / 2 + S * .055), top + S * .03, S * .12, S * .3, ang, shirt)
        hx = sum(p[0] for p in pts[2:]) / 2
        hy = sum(p[1] for p in pts[2:]) / 2
        d.ellipse([hx - S * .055, hy - S * .055, hx + S * .055, hy + S * .055], fill=skin)
    d.rounded_rectangle([x - tor_w / 2, top, x + tor_w / 2, top + tor_h], radius=int(S * .04), fill=shirt)
    acc = spec.get("acc", [])
    if "apron" in acc:
        d.rounded_rectangle([x - tor_w * .36, top + tor_h * .25, x + tor_w * .36, top + tor_h], radius=8, fill="#ffffff")
    if "scarf" in acc:
        d.rectangle([x - tor_w * .45, top - 4, x + tor_w * .45, top + S * .06], fill=spec.get("scarf", "#e63946"))
        d.rectangle([x + tor_w * .15, top, x + tor_w * .3, top + S * .17], fill=spec.get("scarf", "#e63946"))
    if "badge" in acc:
        d.regular_polygon((x + tor_w * .22, top + tor_h * .3, S * .04), 5, fill="#ffd23f")
    if "sweater" in acc:
        for k in range(4):
            yy = top + tor_h * (.25 + k * .18)
            d.line([x - tor_w / 2 + 6, yy, x + tor_w / 2 - 6, yy], fill=spec.get("stripe", "#ffffff"), width=int(S * .02))
    # head
    hx0, hy0 = x - head / 2, top - head * .96
    style = spec.get("hair_style", "short")
    if style == "long":
        d.rounded_rectangle([hx0 - S * .03, hy0 - S * .02, hx0 + head + S * .03, hy0 + head * 1.25], radius=int(S * .06), fill=hair)
    d.rounded_rectangle([hx0, hy0, hx0 + head, hy0 + head], radius=int(S * .06), fill=skin)
    if style in ("short", "long", "bun", "curly", "spiky"):
        d.rounded_rectangle([hx0 - 3, hy0 - S * .03, hx0 + head + 3, hy0 + head * .26], radius=int(S * .05), fill=hair)
    if style == "bun":
        d.ellipse([x - S * .08, hy0 - S * .14, x + S * .08, hy0 + S * .01], fill=hair)
    if style == "curly":
        for k in range(6):
            cx = hx0 + head * (k + .5) / 6
            d.ellipse([cx - S * .05, hy0 - S * .07, cx + S * .05, hy0 + S * .03], fill=hair)
    if style == "spiky":
        for k in range(5):
            cx = hx0 + head * (k + .5) / 5
            d.polygon([(cx - S * .035, hy0), (cx, hy0 - S * .09), (cx + S * .035, hy0)], fill=hair)
    if style == "cap":
        cc = spec.get("cap", "#e63946")
        d.rounded_rectangle([hx0 - 4, hy0 - S * .04, hx0 + head + 4, hy0 + head * .25], radius=int(S * .06), fill=cc)
        d.rectangle([hx0 + head * .5, hy0 + head * .14, hx0 + head * 1.2, hy0 + head * .25], fill=cc)
    if style == "police":
        d.rectangle([hx0 - 8, hy0 - S * .06, hx0 + head + 8, hy0 + head * .2], fill="#1f3a8a")
        d.rectangle([hx0 - 14, hy0 + head * .16, hx0 + head + 14, hy0 + head * .24], fill="#111111")
        d.regular_polygon((x, hy0 + S * .01, S * .03), 6, fill="#ffd23f")
    if style == "chef":
        d.rectangle([hx0 + 4, hy0 - S * .08, hx0 + head - 4, hy0 + head * .12], fill="#ffffff")
        for k in range(3):
            cx = hx0 + head * (k + .5) / 3
            d.ellipse([cx - S * .07, hy0 - S * .2, cx + S * .07, hy0 - S * .04], fill="#ffffff")
    if style == "beanie":
        cc = spec.get("cap", "#2a9d8f")
        d.rounded_rectangle([hx0 - 4, hy0 - S * .07, hx0 + head + 4, hy0 + head * .28], radius=int(S * .08), fill=cc)
        d.ellipse([x - S * .04, hy0 - S * .13, x + S * .04, hy0 - S * .05], fill="#ffffff")
    # face
    ey = hy0 + head * .45
    blink = ((t + blink_seed * .7) % 3.3) < .12
    for sx in (-1, 1):
        ex = x + sx * head * .2
        if blink:
            d.rectangle([ex - S * .025, ey, ex + S * .025, ey + S * .008], fill="#1a1a1a")
        else:
            d.rounded_rectangle([ex - S * .022, ey - S * .03, ex + S * .022, ey + S * .03], radius=int(S * .02), fill="#1a1a1a")
            d.ellipse([ex - S * .01, ey - S * .022, ex + S * .002, ey - S * .01], fill="#ffffff")
    if "glasses" in acc:
        for sx in (-1, 1):
            ex = x + sx * head * .2
            d.ellipse([ex - S * .05, ey - S * .045, ex + S * .05, ey + S * .045], outline="#222222", width=int(S * .012))
        d.line([x - head * .1, ey, x + head * .1, ey], fill="#222222", width=int(S * .01))
    if "beard" in acc:
        d.rounded_rectangle([hx0 + head * .12, hy0 + head * .66, hx0 + head * .88, hy0 + head * 1.08], radius=int(S * .05), fill=spec.get("beard", hair))
    if "blush" in acc or happy:
        for sx in (-1, 1):
            bx = x + sx * head * .33
            d.ellipse([bx - S * .03, ey + S * .04, bx + S * .03, ey + S * .065], fill=(255, 130, 150))
    my = hy0 + head * .76
    mw = head * .2
    if mouth > .08:
        mh = S * (.015 + .06 * min(1, mouth))
        d.rounded_rectangle([x - mw / 2, my - mh / 2, x + mw / 2, my + mh / 2], radius=int(S * .02), fill="#5a1a1a")
    elif mood == "sad":
        d.arc([x - mw / 2, my, x + mw / 2, my + S * .06], 200, 340, fill="#3a1a1a", width=int(S * .014))
    elif mood == "shock":
        d.ellipse([x - S * .025, my - S * .03, x + S * .025, my + S * .03], fill="#3a1a1a")
    else:
        d.arc([x - mw / 2, my - S * .05, x + mw / 2, my + S * .02], 20, 160, fill="#3a1a1a", width=int(S * .014))
    if "headphones" in acc:
        d.arc([hx0 - S * .04, hy0 - S * .06, hx0 + head + S * .04, hy0 + head * .7], 180, 360, fill="#222222", width=int(S * .03))
        for sx in (-1, 1):
            cx = x + sx * head * .53
            d.rounded_rectangle([cx - S * .04, ey - S * .06, cx + S * .04, ey + S * .07], radius=int(S * .02), fill=spec.get("cap", "#ff3d7f"))
    prop = spec.get("prop")
    if prop:
        e = emoji_img(prop, int(S * .22))
        img.paste(e, (int(x + tor_w / 2 + S * .02), int(top + tor_h * .45)), e)
