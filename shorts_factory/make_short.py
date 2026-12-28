#!/usr/bin/env python3
"""Story JSON  ->  finished 1080x1920 Short/TikTok (MP4 + SRT + script).

    python make_short.py stories/01_midnight_noodles.json
    python make_short.py stories/*.json --jobs 3
    python make_short.py stories/x.json --preview      # 540x960, fast check
    python make_short.py stories/x.json --audio-only   # just timing + mix

No API calls: voices (Kokoro), music, SFX and visuals are all generated locally.
"""
import argparse
import glob
import json
import math
import os
import re
import subprocess
import sys
from multiprocessing import Pool

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from factory import autosfx, eleven, music, scenes, sfx, visualizer, voice  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "output")
SR = 44100
FPS = 30
W, H = scenes.W, scenes.H
FONT_BLACK = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
FONT_BOLD = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
# editing tempo for short attention spans (override per story with "pace": {...})
PACE = {"line_gap": 0.17, "beat_gap": 0.2, "cut": 1.6, "swish_db": -30}
CROWD = ["am_michael*0.7+am_onyx*0.3", "am_fenrir", "am_onyx", "am_puck", "am_echo", "bm_george"]


def db(x):
    return 10 ** (x / 20)


# =============================================================== timeline ===
def build_timeline(story):
    nv = story.get("narrator", "warm")  # preset name; a dict only counts with "narrator_override": true
    if isinstance(nv, str):
        narr = dict(voice.NARRATORS.get(nv, voice.NARRATOR))
    else:
        narr = {**voice.NARRATOR, **nv} if story.get("narrator_override") else dict(voice.NARRATOR)
    voice.STORY_LEX.clear(); voice.STORY_LEX.update(story.get("lexicon", {}))
    single = story.get("voice_mode", "single") == "single"  # one narrator reads every line
    cast = story["cast"]
    pace = story.get("pace", PACE)
    t = 0.05
    beats, lines, events = [], [], []
    voice_track = np.zeros(int(SR * 400), np.float32)
    owner = np.full(int(SR * 400), -1, np.int16)  # which cast member is talking
    cast_ids = list(cast)
    acts, explicit = [], []   # stage directions with exact times; explicit crowd actions
    use_el = story.get("voice_engine") == "eleven"
    spoken = iter(eleven.episode([l.get("say", l["text"]) for b in story["beats"] for l in b["lines"] if l.get("who") != "crowd"],
                                 story.get("eleven"))) if use_el else None
    for bi, b in enumerate(story["beats"]):
        start = t
        if bi > 0:
            events.append((b.get("transition_sfx", "whoosh"), max(0, t - 0.22), None))
        for e in b.get("sfx", []):
            events.append((e["name"], t + e.get("at", 0.0), e.get("gain")))
        for ln in b["lines"]:
            who = ln.get("who", "narrator")
            el = next(spoken) if use_el and who != "crowd" else None
            if el:
                audio = el["audio"]
            elif who == "crowd":
                audio = voice.crowd_chant(ln["text"], ln.get("voices", CROWD))
            elif who == "narrator" or single:
                audio = voice.synth_best(ln.get("say", ln["text"]), narr["voice"], narr.get("speed", 1.04))
                if single and who != "narrator":
                    t += 0.05  # tiny breath before a quoted line
            else:
                c = cast[who]
                audio = voice.synth(ln["text"], c["voice"], c.get("speed", 1.04))
            t += ln.get("pre", 0.0)
            nwords = len(ln["text"].split())
            if (who == "narrator" or single) and who != "crowd" and lines and nwords >= 8 and not use_el and story.get("breaths", True):
                t += 0.12  # room for a breath, like a real narrator
                br = voice.breath(len(lines))
                j = int((t - 0.03) * SR) - len(br)
                voice_track[j:j + len(br)] += br
            i = int(t * SR)
            voice_track[i:i + len(audio)] += audio
            if who in cast:
                owner[i:i + len(audio)] = cast_ids.index(who)
            words = [(w, t + a, t + e) for w, a, e in el["words"]] if el else voice.word_timings(ln.get("caption", ln["text"]), audio, t)
            lines.append(dict(who=who, text=ln["text"], start=t, end=t + len(audio) / SR, words=words, shots=ln.get("shots")))
            for d in ln.get("do", []):  # stage direction: "at" = spoken word (exact), or seconds; "after" = from line end
                at = d.get("at", 0)
                if isinstance(at, str):
                    key = re.sub(r"\W", "", at.lower())
                    hit = [a for w, a, _ in words if re.sub(r"\W", "", w.lower()) == key]
                    if not hit:
                        raise SystemExit(f"stage direction word {at!r} is not in line {ln['text']!r}")
                    when = hit[0]
                else:
                    when = (t + len(audio) / SR if d.get("after") else t) + at
                if d["act"] == "sfx":
                    events.append((d["name"], when, d.get("gain", -15)))
                else:
                    acts.append({**{k: v for k, v in d.items() if k not in ("at", "after")}, "t": round(float(when), 3), "beat": bi})
            if ln.get("npc"):
                acts.append(dict(act="npc", npc=ln["npc"], t=round(t - .05, 3), beat=bi))
            for e in ln.get("sfx", []):
                at = e.get("at", 0.0)
                when = t + len(audio) / SR + at if e.get("after") else t + at
                events.append((e["name"], when, e.get("gain")))
            gap = ln.get("pause", pace["line_gap"])
            if "pause" not in ln:  # natural rhythm: a beat longer after a full stop, shorter after a comma
                tail = ln["text"].rstrip()[-1:]
                gap *= 1.25 if tail in ".…" and nwords >= 6 else (0.7 if tail in ",;-—" else 1.0)
            t += len(audio) / SR + gap
        t += min(b.get("tail", pace["beat_gap"]), 1.0) if bi == len(story["beats"]) - 1 else pace["beat_gap"]
        beats.append(dict(b, start=start, end=t, index=bi))
    total = t + 0.4
    n = int(total * SR)
    tl = dict(total=total, beats=beats, lines=lines, events=events,
              voice=voice_track[:n], owner=owner[:n], cast_ids=cast_ids,
              acts=sorted(acts, key=lambda a: a["t"]))
    tl["cuts"] = plan_cuts(tl, pace["cut"])
    tl["vis"] = visualizer.analyze(lines, beats)
    if not story.get("auto_actions", True):  # the story directs the crowd itself ("npc", "do", "shots")
        tl["vis"].update(actions=[], inserts=[], lights=[])
    if not story.get("auto_stickers", True):
        tl["vis"]["stickers"] = []
    auto = autosfx.place(lines, beats, tl["events"], cast_ids) if story.get("auto_sfx", True) else []
    tl["events"] += auto
    for st in tl["vis"]["stickers"]:
        if not any(abs(st["t"] - w) < .35 for _, w, _ in auto):
            tl["events"].append(("pop", st["t"], -27))
    for c in tl["cuts"]:
        if c["start"] > beats[c["beat"]]["start"] + 0.01:  # intra-beat cut: soft swish
            tl["events"].append(("swish", max(0, c["start"] - 0.06), pace["swish_db"]))
    return tl


def plan_cuts(tl, target=1.6, min_len=0.8):
    """Fast-cut plan shared by audio (swish SFX) and the 3D camera director."""
    cuts = []
    for b in tl["beats"]:
        ls = [l for l in tl["lines"] if b["start"] - 0.01 <= l["start"] < b["end"]]
        pts = [(b["start"], ls[0]["who"] if ls else "narrator")]
        for l in ls[1:]:
            if l["start"] - pts[-1][0] > min_len:
                pts.append((l["start"], l["who"]))
        words = [w[1] for l in ls for w in l["words"]]
        if any(l.get("shots") for l in ls):  # the script says exactly what to show
            seq = []
            for i, l in enumerate(ls):
                st = b["start"] if i == 0 else l["start"] - .04
                en = ls[i + 1]["start"] - .04 if i + 1 < len(ls) else b["end"]
                sh = l.get("shots") or [None]
                prev = st
                for k, name in enumerate(sh):
                    if k == len(sh) - 1:
                        cut = en
                    else:
                        goal = st + (en - st) * (k + 1) / len(sh)
                        cands = [w[1] for w in l["words"] if prev + .55 <= w[1] <= en - .5] or [goal]
                        cut = min(cands, key=lambda w: abs(w - goal)) - .03
                    seq.append(dict(start=round(prev, 3), end=round(cut, 3), who=l["who"], beat=b["index"], shot=name))
                    prev = cut
            cuts += seq
            continue
        for i, (st, who) in enumerate(pts):
            en = pts[i + 1][0] if i + 1 < len(pts) else b["end"]
            n = max(1, round((en - st) / target))
            prev = st
            for k in range(1, n):
                goal = st + (en - st) * k / n
                cands = [w for w in words if prev + min_len <= w <= en - min_len]
                if not cands:
                    break
                cut = min(cands, key=lambda w: abs(w - goal))
                cuts.append(dict(start=round(prev, 3), end=round(cut, 3), who=who, beat=b["index"]))
                prev = cut
            cuts.append(dict(start=round(prev, 3), end=round(en, 3), who=who, beat=b["index"]))
    return cuts


# ================================================================== audio ===
def _smooth(x, attack, release):
    out = np.empty_like(x)
    a, r = math.exp(-1 / (SR * attack)), math.exp(-1 / (SR * release))
    # downsampled envelope follower for speed
    hop = 64
    xs = x[::hop]
    ys = np.empty_like(xs)
    a, r = math.exp(-hop / (SR * attack)), math.exp(-hop / (SR * release))
    y = 0.0
    for i, v in enumerate(xs):
        c = a if v > y else r
        y = c * y + (1 - c) * v
        ys[i] = y
    out = np.repeat(ys, hop)[: len(x)]
    return out


def mix(tl, story, path):
    v = tl["voice"]
    n = len(v)
    speech = (np.abs(v) > 0.02).astype(np.float32)
    speech = np.convolve(speech[::64], np.ones(8) / 8, "same")
    speech = np.clip(np.repeat(speech, 64)[:n] * 3, 0, 1)
    duck = _smooth(speech, 0.06, 0.45)  # 0 = free, 1 = someone talking

    m = story.get("music", {})
    secs = [(b["start"], b["end"], b.get("energy", "mid")) for b in tl["beats"]]
    bed = music.generate(tl["total"], secs, bpm=m.get("bpm", 98), key=m.get("key", "A"), seed=m.get("seed", 1))
    bed = np.pad(bed, (0, max(0, n - len(bed))))[:n]
    # music stays audible under the voice: only the speech band (300 Hz - 4 kHz) is pushed down hard,
    # bass and drums keep driving (like a pro "dynamic EQ" duck)
    from scipy.signal import butter as _bt, sosfilt as _sf
    low = _sf(_bt(2, 250, btype="low", fs=SR, output="sos"), bed)
    air = _sf(_bt(2, 5000, btype="high", fs=SR, output="sos"), bed)
    mid = bed - low - air
    lvl, dk = db(m.get("level_db", -13)), db(m.get("duck_db", -26))
    music_track = (low * (lvl * (1 - duck) + db(m.get("duck_db", -26) + 5) * duck)
                   + air * (lvl * (1 - duck) + db(m.get("duck_db", -26) + 2) * duck)
                   + mid * (lvl * (1 - duck) + dk * duck))

    fx = np.zeros(n, np.float32)
    for name, when, gain in tl["events"]:
        s = sfx.get(name)
        i = int(when * SR)
        if i >= n:
            continue
        j = min(n, i + len(s))
        talking = duck[i:j].mean() > 0.3
        g = db(gain) if gain is not None else (db(-21) if talking else db(-11))
        if talking:
            g = min(g, db(-22))  # effects never compete with words
        fx[i:j] += s[: j - i] * g * (1 - 0.55 * duck[i:j])  # and duck further, sample by sample, under speech

    out = v * 1.0 + music_track + fx
    out = np.tanh(out * 1.05) / math.tanh(1.05)
    tmp = path.replace(".wav", ".raw.wav")
    sf.write(tmp, out.astype(np.float32), SR)
    loudnorm(tmp, path)
    os.remove(tmp)


def loudnorm(src, dst, extra=None):
    """Two-pass EBU R128 normalisation to -14 LUFS (single pass lands ~1.5 dB low)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", src, "-af",
                          "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I={input_i}:measured_TP={input_tp}:"
          "measured_LRA={input_lra}:measured_thresh={input_thresh}:offset={target_offset}").format(**m)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", af, "-ar", "48000"]
                   + (extra or []) + [dst], check=True)


# =============================================================== captions ===
def caption_groups(lines, max_words=3, max_chars=16):
    groups = []
    for li, ln in enumerate(lines):
        cur = []
        for w in ln["words"]:
            cur.append(w)
            txt = " ".join(x[0] for x in cur)
            if len(cur) >= max_words or len(txt) >= max_chars or re.search(r"[.,!?;:]$", w[0]):
                groups.append((li, cur))
                cur = []
        if cur:
            groups.append((li, cur))
    out = []
    for gi, (li, ws) in enumerate(groups):
        start = ws[0][1]
        end = ws[-1][2]
        if gi + 1 < len(groups) and groups[gi + 1][0] == li:
            end = groups[gi + 1][1][0][1]
        else:
            end = min(end + 0.25, lines[li]["end"] + 0.25)
        out.append(dict(line=li, words=ws, start=start, end=end))
    return out


def _clean(w):
    return re.sub(r"[\"“”]", "", w).upper()


_font_cache = {}


def font(path, size):
    k = (path, size)
    if k not in _font_cache:
        _font_cache[k] = ImageFont.truetype(path, size)
    return _font_cache[k]


def render_caption(words, active, color):
    size = 96
    txts = [_clean(w[0]) for w in words]
    while True:
        f = font(FONT_BLACK, size)
        widths = [f.getlength(t) for t in txts]
        space = f.getlength(" ")
        total = sum(widths) + space * (len(txts) - 1)
        if total < 940 or size <= 60:
            break
        size -= 6
    img = Image.new("RGBA", (int(total) + 60, size + 60))
    d = ImageDraw.Draw(img)
    x = 30
    for i, (t, wdt) in enumerate(zip(txts, widths)):
        fill = color if i == active else "#ffffff"
        d.text((x, 22), t, font=f, fill=fill, stroke_width=11, stroke_fill="#000000")
        x += wdt + space
    return img


# ================================================================= render ===
def ease_out(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


class Renderer:
    def __init__(self, story, tl):
        self.s, self.tl = story, tl
        self.cast = story["cast"]
        self.bg_cache = {}
        self.parts = {}
        self.groups = caption_groups(tl["lines"])
        self.cap_cache = {}
        # per-frame mouth openness per cast member
        nfr = int(tl["total"] * FPS) + 1
        self.mouth = {cid: np.zeros(nfr) for cid in tl["cast_ids"]}
        v, own = np.abs(tl["voice"]), tl["owner"]
        hop = SR // FPS
        for f in range(nfr):
            seg = slice(f * hop, (f + 1) * hop)
            o = own[seg]
            if len(o) and (o >= 0).any():
                cid = tl["cast_ids"][int(np.bincount(o[o >= 0]).argmax())]
                self.mouth[cid][f] = min(1.0, float(np.sqrt(np.mean(v[seg] ** 2))) * 6)
        self.booms = [w for n, w, _ in tl["events"] if n in ("boom", "thud", "scratch", "power_down", "clonk_big", "splash", "balloon_pop")]

    def beat_at(self, t):
        if t < self.tl["beats"][0]["start"]:
            return self.tl["beats"][0]
        for b in self.tl["beats"]:
            if b["start"] <= t < b["end"]:
                return b
        return self.tl["beats"][-1]

    def background(self, b):
        k = b["index"]
        if k not in self.bg_cache:
            self.bg_cache[k] = scenes.build_background(b["bg"], seed=k + 3)
            pk = b.get("particles") or scenes.PRESETS[b["bg"]].get("particles")
            self.parts[k] = scenes.Particles(pk, seed=k) if pk else None
        return self.bg_cache[k]

    def frame(self, fi):
        t = fi / FPS
        b = self.beat_at(t)
        bt = t - b["start"]
        img = self.background(b).copy()
        d = ImageDraw.Draw(img)
        if scenes.PRESETS[b["bg"]].get("beams") or b.get("beams"):
            scenes.draw_beams(img, t)
            d = ImageDraw.Draw(img)
        if self.parts.get(b["index"]) and not b.get("particles_front"):
            self.parts[b["index"]].draw(d, t)

        # floating story icons
        icons = b.get("icons", [])
        for k, ic in enumerate(icons):
            n = len(icons)
            x = 540 + (k - (n - 1) / 2) * 230
            y = 560 + math.sin(t * 2 + k) * 14
            pop = ease_out((bt - .15 - k * .12) / .35)
            if pop <= 0:
                continue
            size = int(190 * (0.6 + 0.4 * pop) * (1 + 0.04 * math.sin(t * 3 + k)))
            e = scenes.emoji_img(ic, size)
            img.paste(e, (int(x - e.width / 2), int(y - e.height / 2)), e)

        # characters
        on = b.get("on_screen", [])
        focus = b.get("focus")
        mood = b.get("mood", {})
        n = len(on)
        order = sorted(range(n), key=lambda i: on[i] == focus)
        spread = 760 if n > 3 else 640 if n > 2 else 440
        for i in order:
            cid = on[i]
            spec = self.cast[cid]
            x = 540 if n == 1 else 540 - spread / 2 + spread * i / (n - 1)
            sc = (1.12 if cid == focus else 0.9) if n > 1 else 1.3
            if n >= 5:
                sc *= .82
            enter = b.get("enter", [])
            if cid in enter:
                p = ease_out((bt - 0.1) / 0.45)
                x = x + (1 - p) * (700 if x > 540 else -700)
            m = self.mouth.get(cid)
            mo = float(m[fi]) if m is not None and fi < len(m) else 0.0
            md = mood.get(cid, mood.get("*", "neutral")) if isinstance(mood, dict) else mood
            feet = scenes.GROUND_Y + (0 if cid == focus else -40)
            scenes.draw_avatar(img, spec, x, feet, sc, t, mo, md, blink_seed=i * 1.7)

        if self.parts.get(b["index"]) and b.get("particles_front"):
            self.parts[b["index"]].draw(ImageDraw.Draw(img), t)

        # camera: slow push + punch-in at beat start + shake on hits
        z = 1.0 + 0.035 * min(1, bt / max(1, b["end"] - b["start"])) + 0.07 * math.exp(-bt * 9)
        shake = 0
        for w in self.booms:
            if 0 <= t - w < .35:
                shake = 16 * (1 - (t - w) / .35)
        if z > 1.001 or shake:
            cw, ch = W / z, H / z
            ox = (W - cw) / 2 + math.sin(t * 90) * shake
            oy = (H - ch) / 2 + math.cos(t * 77) * shake
            img = img.crop((int(ox), int(oy), int(ox + cw), int(oy + ch))).resize((W, H), Image.BILINEAR)
        if scenes.PRESETS[b["bg"]].get("dark"):
            img = Image.blend(img, Image.new("RGB", (W, H)), 0.25)

        self.overlay(img, t, b, bt)
        if b["index"] > 0 and bt < 0.12:
            img = Image.blend(img, Image.new("RGB", (W, H), "#ffffff"), 0.55 * (1 - bt / .12))
        return img

    def overlay(self, img, t, b, bt):
        d = ImageDraw.Draw(img, "RGBA")
        # progress bar
        d.rectangle([0, 0, W, 10], fill=(255, 255, 255, 60))
        d.rectangle([0, 0, int(W * t / self.tl["total"]), 10], fill="#ffe14d")
        # chapter card
        label = b.get("label")
        if label:
            p = ease_out(bt / .4)
            y = int(150 - (1 - p) * 220)
            f = font(FONT_BLACK, 64)
            tw = f.getlength(label)
            acc = b.get("label_color", "#ff3d6e")
            d.rounded_rectangle([540 - tw / 2 - 40, y, 540 + tw / 2 + 40, y + 104], 28, fill=acc)
            d.text((540, y + 52), label, font=f, fill="#ffffff", anchor="mm")
            sub = b.get("sub")
            if sub:
                fs = font(FONT_BOLD, 44)
                sw = fs.getlength(sub)
                p2 = ease_out((bt - .25) / .4)
                if p2 > 0:
                    a = int(220 * p2)
                    d.rounded_rectangle([540 - sw / 2 - 30, y + 122, 540 + sw / 2 + 30, y + 198], 22, fill=(0, 0, 0, int(150 * p2)))
                    d.text((540, y + 160), sub, font=fs, fill=(255, 255, 255, a), anchor="mm")
        # captions
        g = None
        for gr in self.groups:
            if gr["start"] - 0.05 <= t < gr["end"]:
                g = gr
                break
        if g:
            ln = self.tl["lines"][g["line"]]
            who = ln["who"]
            active = 0
            for k, w in enumerate(g["words"]):
                if t >= w[1] - 0.03:
                    active = k
            color = "#ffe14d" if who in ("narrator", "crowd") else self.cast[who].get("caption", "#5ef2ff")
            key = (id(g), active)
            if key not in self.cap_cache:
                self.cap_cache.clear() if len(self.cap_cache) > 50 else None
                self.cap_cache[key] = render_caption(g["words"], active, color)
            cap = self.cap_cache[key]
            pop = 0.86 + 0.14 * ease_out((t - g["start"]) / .09)
            if pop < 0.999:
                cap = cap.resize((int(cap.width * pop), int(cap.height * pop)), Image.BILINEAR)
            cy = 930
            img.paste(cap, (int(540 - cap.width / 2), int(cy - cap.height / 2)), cap)
            if who not in ("narrator",):
                name = "EVERYONE" if who == "crowd" else self.cast[who]["name"].upper()
                f = font(FONT_BLACK, 40)
                nw = f.getlength(name)
                d = ImageDraw.Draw(img, "RGBA")
                d.rounded_rectangle([540 - nw / 2 - 24, cy - 140, 540 + nw / 2 + 24, cy - 82], 18, fill=color)
                d.text((540, cy - 111), name, font=f, fill="#000000", anchor="mm")


def render_video(story, tl, wav, mp4, preview=False):
    r = Renderer(story, tl)
    nfr = int(tl["total"] * FPS)
    size = "540x960" if preview else f"{W}x{H}"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size,
           "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium",
           "-crf", "28" if preview else "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
           "-shortest", "-movflags", "+faststart", mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(nfr):
        im = r.frame(fi)
        if preview:
            im = im.resize((540, 960), Image.BILINEAR)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    p.wait()


def write_srt(tl, path):
    def ts(x):
        h, m = int(x // 3600), int(x % 3600 // 60)
        s = x % 60
        return f"{h:02d}:{m:02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    with open(path, "w") as f:
        for i, g in enumerate(caption_groups(tl["lines"], 6, 34), 1):
            f.write(f"{i}\n{ts(g['start'])} --> {ts(g['end'])}\n{' '.join(w[0] for w in g['words'])}\n\n")


def report(story, tl):
    rows = [f"{story['title']}  —  {tl['total']:.1f}s"]
    for b in tl["beats"]:
        rows.append(f"  [{b['start']:5.1f}-{b['end']:5.1f}] {b['end']-b['start']:4.1f}s  {b.get('label','')}")
    return "\n".join(rows)


def mouth_tracks(tl):
    nfr = int(tl["total"] * FPS) + 1
    mouth = {cid: np.zeros(nfr) for cid in tl["cast_ids"]}
    v, own = np.abs(tl["voice"]), tl["owner"]
    hop = SR // FPS
    for f in range(nfr):
        seg = slice(f * hop, (f + 1) * hop)
        o = own[seg]
        if len(o) and (o >= 0).any():
            cid = tl["cast_ids"][int(np.bincount(o[o >= 0]).argmax())]
            mouth[cid][f] = min(1.0, float(np.sqrt(np.mean(v[seg] ** 2))) * 6)
    return mouth


def export_timeline(story, tl, path):
    """Everything the 3D page needs, as JSON."""
    keep = ("index", "start", "end", "bg", "label", "sub", "label_color", "energy", "on_screen", "focus",
            "enter", "mood", "icons", "particles", "bikes", "npc", "high", "low", "lava", "soup", "pos", "clock")
    data = dict(
        fps=FPS, total=tl["total"], seed=story.get("music", {}).get("seed", 1),
        cast={k: {**v, "name": v.get("name", k)} for k, v in story["cast"].items()},
        cast_ids=tl["cast_ids"],
        beats=[{k: b[k] for k in keep if k in b} for b in tl["beats"]],
        lines=[dict(who=l["who"], start=round(l["start"], 3), end=round(l["end"], 3),
                    words=[[w, round(a, 3), round(e, 3)] for w, a, e in l["words"]]) for l in tl["lines"]],
        mouth={k: [round(float(x), 2) for x in v] for k, v in mouth_tracks(tl).items()},
        hits=[round(w, 3) for n, w, _ in tl["events"] if n in ("boom", "thud", "scratch", "power_down", "clonk_big", "splash", "balloon_pop")],
        honks=[round(w, 3) for n, w, _ in tl["events"] if n == "honk"],
        cuts=tl["cuts"], acts=tl.get("acts", []), concept=story.get("concept"), part=story.get("part"), parts=story.get("parts"),
        npc_tags=story.get("npc_tags", True), titles=story.get("titles", not story.get("concept")), words=story.get("words", not story.get("concept")),
        **tl["vis"],
    )
    with open(path, "w") as f:
        json.dump(data, f)


def make(path, preview=False, audio_only=False, engine="3d", workers=3):
    story = json.load(open(path))
    sid = os.path.splitext(os.path.basename(path))[0]
    os.makedirs(OUT, exist_ok=True)
    tl = build_timeline(story)
    print(report(story, tl), flush=True)
    wav = os.path.join(OUT, sid + ".wav")
    mix(tl, story, wav)
    write_srt(tl, os.path.join(OUT, sid + ".srt"))
    with open(os.path.join(OUT, sid + "_script.txt"), "w") as f:
        f.write(story["title"] + "\n\n" + "\n".join(
            f"[{l['start']:5.1f}s] {l['who'].upper()}: {l['text']}" for l in tl["lines"]))
        if story.get("caption"):
            f.write("\n\nPOST CAPTION:\n" + story["caption"] + "\n")
    if audio_only:
        return wav
    mp4 = os.path.join(OUT, sid + ("_preview" if preview else "") + ".mp4")
    if engine == "3d":
        tj = os.path.join(OUT, sid + ".timeline.json")
        export_timeline(story, tl, tj)
        cmd = ["node", os.path.join(ROOT, "render3d.js"), tj, wav, mp4, "--workers", str(workers)]
        subprocess.run(cmd + (["--preview"] if preview else []), check=True)
        os.remove(tj)
    else:
        render_video(story, tl, wav, mp4, preview)
    os.remove(wav)
    print("done:", mp4, flush=True)
    return mp4


def _job(a):
    return make(*a)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stories", nargs="+")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--audio-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="stories rendered at the same time")
    ap.add_argument("--workers", type=int, default=3, help="3D: browser processes per story")
    ap.add_argument("--engine", choices=["3d", "2d"], default="3d")
    a = ap.parse_args()
    files = [f for s in a.stories for f in sorted(glob.glob(s))]
    if a.jobs > 1:
        # synthesize all voices first (one model load), then render in parallel
        for f in files:
            build_timeline(json.load(open(f)))
        with Pool(a.jobs) as pool:
            pool.map(_job, [(f, a.preview, a.audio_only, a.engine, a.workers) for f in files])
    else:
        for f in files:
            make(f, a.preview, a.audio_only, a.engine, a.workers)
