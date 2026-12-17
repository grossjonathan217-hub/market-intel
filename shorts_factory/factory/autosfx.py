"""Script-aware sound design: reads the words and places fitting effects automatically.

    events = autosfx.place(lines, beats, existing_events)

Rules (all soft, under the voice):
- trigger words  -> matching effect at the moment the word is spoken (money -> ka-ching, idea -> magic, ...)
- hook           -> bass drop on the very first frame
- "except me"    -> slide-down whistle
- character line -> soft chat-bubble pop (game chat feel)
- happy ending   -> fanfare; the last line ends with a level-up jingle
Never two auto effects within MIN_GAP s, never on top of a hand-placed effect.
Turn off per story with "auto_sfx": false.
"""
import re

MIN_GAP = 1.3
WORDS = [  # (regex on the lowercase word, effect, dB)
    (r"^(money|bucks|dollars?|cash|paid|sold|rich|profit|price)$", "ka_ching", -23),
    (r"^coins?$", "coin", -22),
    (r"^(idea|plan|genius|brilliant)$", "magic", -24),
    (r"^(wins?|won|winner|champion|record|finally|works?|worked)$", "level_up", -24),
    (r"^(boom|explodes?|exploded|crash(es|ed)?|smash(es|ed)?)$", "bass_drop", -21),
    (r"^(jumps?|jumped|bounces?|hops?)$", "boing", -22),
    (r"^(sleeps?|asleep|sleeping|snores?|nap)$", "snore", -25),
    (r"^(runs?|ran|running|sprints?|chases?)$", "footsteps", -25),
    (r"^(fails?|failed|wrong|nope|broken|ruined|disaster|no)$", "error_buzz", -25),
    (r"^(dj|party|club|rave)$", "airhorn", -26),
    (r"^(suddenly|mystery|secret|silence|dark|darkness)$", "suspense", -23),
    (r"^(magic|perfect|sparkl\w*|shiny|glow\w*)$", "sparkle", -24),
    (r"^(glitch\w*|computer|hack\w*|wifi|internet)$", "glitch", -25),
    (r"^(text|texts|message|phone|notification|app)$", "notify", -24),
    (r"^(power|electricity|grid|zap)$", "zap", -25),
    (r"^(gulp|swallow\w*|slurp\w*)$", "gulp", -22),
    (r"^(rewind|remember|flashback|yesterday)$", "rewind", -25),
]
LIMIT = {"airhorn": 1, "zap": 2, "bass_drop": 3, "suspense": 2, "level_up": 2}


def _clean(w):
    return re.sub(r"[^a-z']", "", w.lower())


def place(lines, beats, existing, cast_ids=()):
    taken = [t for _, t, _ in existing]
    out, last, used = [], -9.0, {}

    def add(name, t, db, force=False):
        nonlocal last
        if not force and (t - last < MIN_GAP or any(abs(t - x) < .35 for x in taken)):
            return False
        if used.get(name, 0) >= LIMIT.get(name, 99):
            return False
        out.append((name, max(0.0, t), db)); taken.append(t); used[name] = used.get(name, 0) + 1
        if not force:
            last = t
        return True

    add("bass_drop", 0.05, -19, force=True)
    for ln in lines:
        ws = ln["words"]
        if ln["who"] in cast_ids:
            add("bubble", ln["start"] - .06, -27, force=True)
        text = " ".join(_clean(w) for w, _, _ in ws)
        m = re.search(r"\bexcept me\b", text)
        if m:
            idx = len(text[:m.start()].split())
            t = ws[min(idx + 1, len(ws) - 1)][2] + .05
            if not any(abs(t - x) < 1.5 for _, x, _ in existing):
                add("slide_down", t, -22)
        for w, a, e in ws:
            cw = _clean(w)
            for pat, name, db in WORDS:
                if re.match(pat, cw):
                    add(name, a, db)
                    break
    happy = [b for b in beats if b.get("energy") == "happy"]
    if happy:
        t = happy[0]["start"] + .05
        if not any(abs(t - x) < .8 for _, x, _ in existing):
            add("tada", t, -18, force=True)
    if lines:
        add("level_up", lines[-1]["end"] + .1, -20, force=True)
    return out
