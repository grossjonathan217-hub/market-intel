"""ElevenLabs narration: the whole episode is spoken in ONE take, then sliced into lines.

One take = natural flow across sentences (no stitched, choppy feel). Exact word times come from the API's
character timestamps, so captions, cuts and effects land on the spoken word.

    "voice_engine": "eleven", "eleven": {"voice": "brian"}      in a story
Takes are kept in takes/<hash>.mp3 + .json (committed), so re-rendering costs no credits. Only changed text does.
The API key is never in the code: the cloud environment's network secret adds it to requests. On your own
computer set ELEVENLABS_API_KEY.
"""
import base64
import difflib
import hashlib
import json
import os
import re
import subprocess
import time

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAKES = os.path.join(ROOT, "takes")
SR = 44100
VOICES = {  # all male, all in every ElevenLabs account
    "brian": "nPczCjzI2devNBz1zQrb",   # deep, resonant, comforting (default)
    "liam": "TX3LPaxmHKxFdv7VOQHJ",    # young, energetic, social media
    "chris": "iP95p4xoKVk53GoZ742B",   # charming, down to earth
    "adam": "pNInz6obpgDQGcFmaJgB",    # dominant, firm
    "george": "JBFqnCBsd6RMkjVDRZzb",  # warm British storyteller
    "eric": "cjVigY5qzO86Huf0OWal", "bill": "pqHfZKP75CvOlQylNhV4",
}
DEFAULT = dict(voice="brian", model="eleven_v4", stability=0.5, similarity_boost=0.8, speed=1.0, tempo=1.0)


def _call(text, cfg, seed):
    vid = VOICES.get(cfg["voice"], cfg["voice"])
    body = dict(text=text, model_id=cfg["model"], seed=seed,
                voice_settings=dict(stability=cfg["stability"], similarity_boost=cfg["similarity_boost"], speed=cfg["speed"]))
    cmd = ["curl", "-sS", "-w", "\n%{http_code}", "-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@-",
           f"https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps?output_format=mp3_44100_128"]
    if os.environ.get("ELEVENLABS_API_KEY"):
        cmd += ["-H", "xi-api-key: " + os.environ["ELEVENLABS_API_KEY"]]
    for attempt in range(6):  # the plan allows 3 requests at a time: wait for a free slot
        r = subprocess.run(cmd, input=json.dumps(body), capture_output=True, text=True, timeout=300)
        out, code = r.stdout.rsplit("\n", 1)
        if code != "429":
            break
        time.sleep(4 * (attempt + 1))
    if code != "200":
        raise RuntimeError(f"ElevenLabs HTTP {code}: {out[:300]} {r.stderr[:200]}")
    d = json.loads(out)
    return base64.b64decode(d["audio_base64"]), d["alignment"]


def take(text, cfg, seed=1):
    """(audio 44.1k mono float, char start times, char end times) - from disk if this text was spoken before."""
    os.makedirs(TAKES, exist_ok=True)
    key = hashlib.sha1(json.dumps([text, cfg["voice"], cfg["model"], cfg["stability"], cfg["similarity_boost"], cfg["speed"], seed]).encode()).hexdigest()[:16]
    p = os.path.join(TAKES, key)
    if not os.path.exists(p + ".mp3"):
        mp3, al = _call(text, cfg, seed)
        json.dump(dict(text=text, s=al["character_start_times_seconds"], e=al["character_end_times_seconds"],
                       chars=al["characters"]), open(p + ".json", "w"))
        open(p + ".mp3", "wb").write(mp3)
    al = json.load(open(p + ".json"))
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", p + ".mp3", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64), al


def _master(x):
    """Light touch only: the take already sounds human. Rumble cut, gentle levelling, peak."""
    x = sosfilt(butter(2, 60, btype="high", fs=SR, output="sos"), x)
    env = np.sqrt(np.convolve(x ** 2, np.ones(4410) / 4410, "same")) + 1e-6
    ref = np.percentile(env[env > env.max() * .1], 60)
    g = np.clip((ref / env) ** 0.35, 0.7, 1.5)
    g = np.convolve(g, np.ones(8820) / 8820, "same")
    x = x * g
    return x / (np.percentile(np.abs(x), 99.97) or 1) * 0.8


def _rms(x, win=0.012):
    k = max(1, int(win * SR))
    return np.sqrt(np.convolve(x ** 2, np.ones(k) / k, "same"))


def _squeeze(x, max_gap, thr):
    """Shorten silences > max_gap with a crossfade. Returns audio and a function old_time -> new_time."""
    quiet = _rms(x) < thr
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(int)))
    keep, xf = int(max_gap * SR), int(.02 * SR)
    out, pos, cuts = [], 0, []
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a > keep + 2 * xf and a > 0 and b < len(x):
            h = keep // 2
            c0, c1 = a + h, b - h  # drop x[c0:c1], crossfading over xf
            r = np.linspace(0, 1, xf)
            seg = x[pos:c0].copy()
            seg[-xf:] = seg[-xf:] * (1 - r) + x[c1 - xf:c1] * r
            out.append(seg); cuts.append((c0 / SR, (c1 - c0) / SR)); pos = c1
    out.append(x[pos:])

    def remap(t):
        d = 0.0
        for c, l in cuts:
            if t > c:
                d += min(l, t - c)
        return t - d
    return np.concatenate(out), remap


def episode(texts, cfg=None, max_gap=0.2):
    """texts: spoken text per line. Returns one dict per line: audio (float32), words [(word, start, end)] relative."""
    cfg = {**DEFAULT, **(cfg or {})}
    full, spans = "", []
    for t in texts:
        t = re.sub(r"\s+", " ", t).strip()
        spans.append((len(full), len(full) + len(t)))
        full += t + " "
    full = full.rstrip()
    x, al = take(full, cfg, cfg.get("seed", 1))
    s, e = al["s"], al["e"]
    if len(s) != len(full):
        raise RuntimeError(f"alignment has {len(s)} chars, text has {len(full)}")
    x = _master(x)
    env = _rms(x)
    thr = max(env.max() * .012, 1e-4)
    s, e = _snap(full, s, e, env, thr)
    letters = lambda a, b: [i for i in range(a, b) if full[i].isalnum()]  # noqa: E731
    # cut points: the quietest moment between the last letter of a line and the first of the next
    cut = [0]
    for (a, b), (c, d) in zip(spans, spans[1:]):
        t0, t1 = s[letters(a, b)[-1]], s[letters(c, d)[0]] + .02
        i0, i1 = int(t0 * SR), max(int(t0 * SR) + 10, int(t1 * SR))
        cut.append(i0 + int(np.argmin(env[i0:i1])) if env[i0:i1].min() > thr else
                   i0 + int(np.median(np.flatnonzero(env[i0:i1] <= thr))))
    cut.append(len(x))
    out = []
    for k, (a, b) in enumerate(spans):
        seg, base = x[cut[k]:cut[k + 1]], cut[k] / SR
        loud = np.flatnonzero(_rms(seg) > thr * 1.3)
        i0, i1 = max(0, loud[0] - int(.03 * SR)), min(len(seg), loud[-1] + int(.07 * SR))
        seg = seg[i0:i1].copy()
        f = int(.012 * SR)
        seg[:f] *= np.linspace(0, 1, f); seg[-f:] *= np.linspace(1, 0, f)
        base += i0 / SR
        seg, remap = _squeeze(seg, max_gap, thr)
        words, dur = [], len(seg) / SR
        for m in re.finditer(r"\S+", full[a:b]):
            L = letters(a + m.start(), a + m.end())
            if not L:
                continue
            w0, w1 = remap(s[L[0]] - base), remap(e[L[-1]] - base)
            words.append((m.group(0), float(np.clip(w0, 0, dur)), float(np.clip(w1, 0, dur))))
        out.append(dict(audio=seg.astype(np.float32), words=words))
    return _recheck(out, full, cfg)


def _recheck(lines, full, cfg):
    """Second opinion on word times from the offline recognizer; fixes words that are > 0.13 s off. Cached."""
    from factory import asr
    key = hashlib.sha1(json.dumps([full, cfg, [w for l in lines for w in l["words"]]]).encode()).hexdigest()[:16]
    os.makedirs(os.path.join(ROOT, "cache"), exist_ok=True)
    p = os.path.join(ROOT, "cache", f"words_{key}.json")
    if os.path.exists(p):
        fixed = json.load(open(p))
    else:
        if asr.parakeet(np.zeros(SR // 2)) is None:
            return lines
        n = lambda x: re.sub(r"\W", "", x.lower())  # noqa: E731
        pairs = []
        for i, l in enumerate(lines):
            heard = asr.parakeet(l["audio"])[1]
            a, b = [n(w[0]) for w in l["words"]], [n(w[0]) for w in heard]
            for x, y, k in difflib.SequenceMatcher(None, a, b, False).get_matching_blocks():
                pairs += [(i, x + q, heard[y + q][1]) for q in range(k)]
        off = float(np.median([t - lines[i]["words"][w][1] for i, w, t in pairs]))
        fixed = [[list(w) for w in l["words"]] for l in lines]
        for i, w, t in pairs:
            t = max(0.0, t - off)
            if abs(t - fixed[i][w][1]) > .13:
                fixed[i][w][1] = t
        for ws in fixed:  # keep the order and close overlaps
            for q in range(1, len(ws)):
                ws[q][1] = max(ws[q][1], ws[q - 1][1] + .04)
                ws[q - 1][2] = min(max(ws[q - 1][2], ws[q - 1][1] + .04), ws[q][1])
            ws[-1][2] = max(ws[-1][2], ws[-1][1] + .05)
        json.dump(fixed, open(p, "w"))
    for l, ws in zip(lines, fixed):
        l["words"] = [tuple(w) for w in ws]
    return lines


def _snap(full, s, e, env, thr):
    """The API's timestamps can be off by up to half a second. Pin every sentence end/start to the real pause in the
    audio and stretch the times in between. Returns corrected (starts, ends)."""
    quiet = env < thr * 1.6
    ed = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(int)))
    sil = [(a / SR, b / SR) for a, b in zip(ed[::2], ed[1::2]) if b - a > .12 * SR]
    ax, ay, last = [0.0], [0.0], 0.0
    for m in re.finditer(r"\w([.?!,]+\"?) +(\w)", full):
        t0, t1 = e[m.start()], s[m.start(2)]
        cand = [(abs(b - t1), a, b) for a, b in sil if a > last and -.65 < b - t1 < .3]
        if not cand:
            continue
        # among pauses in reach prefer the longest near one: sentence gaps are the big silences
        d, a, b = min(cand, key=lambda c: c[0] - .5 * min(.6, c[2] - c[1]))
        lo, hi = min(t0, t1 - .02), t1
        if lo > ax[-1] + .05 and a > ay[-1]:
            ax += [lo, hi]; ay += [a, b]; last = b
    ax.append(e[-1]); ay.append(max(ay[-1] + .05, sil[-1][0] if sil and sil[-1][1] > len(env) / SR - .3 else e[-1]))
    f = lambda v: np.interp(v, ax, ay)  # noqa: E731
    return f(np.asarray(s)), f(np.asarray(e))


def credits():
    r = subprocess.run(["curl", "-sS", "https://api.elevenlabs.io/v1/user/subscription"]
                       + (["-H", "xi-api-key: " + os.environ["ELEVENLABS_API_KEY"]] if os.environ.get("ELEVENLABS_API_KEY") else []),
                       capture_output=True, text=True).stdout
    d = json.loads(r)
    return d.get("character_limit", 0) - d.get("character_count", 0)
