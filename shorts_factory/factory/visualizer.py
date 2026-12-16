"""Script-to-picture: read every spoken line and turn it into visual directions.

No LLM, no tokens: a lexicon of verbs/nouns -> crowd actions, word-synced emoji stickers,
prop insert shots and light changes. Extend the tables below to teach it new words.

Output (added to the timeline):
  stickers : [{t, emoji}]                     pop up exactly when the word is spoken
  actions  : [{start, end, action, scope, who}]  what the crowd / characters do during a line
  inserts  : [{start, end, emoji}]            nouns worth a close-up of the object
  lights   : [{t, state}]                     'off' / 'on' (blackouts, lights coming back)
"""
import re

# word stem (regex, matched on lowercase word) -> emoji sticker
STICKERS = [
    (r"^noodles?$", "🍜"), (r"^pot$", "🍲"), (r"^bikes?$", "🚲"), (r"^kitchens?$", "🍳"), (r"^recipe$", "📜"),
    (r"^spic(e|y)$", "🌶️"), (r"^starving$|^hungry$", "😩"), (r"^food$", "🍽️"), (r"^flower$", "🪴"),
    (r"^music$|^track$|^song$", "🎵"), (r"^party(ing)?$|^partie[sd]$|^club$", "🪩"), (r"^danc(e|es|ing)$", "💃"),
    (r"^sweaters?$", "🧶"), (r"^knit(s|ted|ting)?$", "🧶"), (r"^needles?$", "🪡"), (r"^wrist$|^cast$", "🩹"),
    (r"^cold$|^freezing$", "🥶"), (r"^doors?$", "🚪"), (r"^mailman$", "📬"), (r"^surprise$|^gifts?$", "🎁"),
    (r"^friends?$", "🤝"), (r"^games?$|^gaming$|^gamers?$|^consoles?$", "🎮"), (r"^power$|^grid$|^transformer$", "⚡"),
    (r"^boom$", "💥"), (r"^dark$|^blackout$", "🌑"), (r"^streamer$|^stream(s|ing)?$|^chat$", "📱"), (r"^fans$", "👥"),
    (r"^manuals?$", "📘"), (r"^megaphone$", "📣"), (r"^pedal(ing|s)?$", "🚲"), (r"^record$", "🏆"),
    (r"^lights?$", "💡"), (r"^croissants?$", "🥐"), (r"^bread$|^bakery$", "🥖"), (r"^basket$", "🧺"), (r"^bell$", "🔔"),
    (r"^photo$", "📸"), (r"^pajamas$", "🛌"), (r"^sleep(s|ing)?$|^asleep$", "😴"), (r"^sundays?$|^sunrise$", "🌅"),
    (r"^dogs?$", "🐕"), (r"^poodle$", "🐩"), (r"^police$", "🚓"), (r"^chihuahua$|^taco$", "🌮"), (r"^fireworks$", "🎆"),
    (r"^forest$", "🌲"), (r"^goose$|^geese$|^honking$", "🪿"), (r"^midnight$", "🕛"), (r"^bucks$|^money$", "💵"),
    (r"^line$", "🧍"), (r"^home$", "🏠"), (r"^hero$", "🦸"), (r"^terrified$|^panics$", "😱"), (r"^grumpy$", "😠"),
    (r"^basketball$", "🏀"), (r"^best$", "🏆"), (r"^embarrassing$", "😳"), (r"^ten$|^five$", None),
]

# crowd/character actions (first match wins); applied for the duration of the line
ACTIONS = [
    (r"\bdanc|\bpartying\b|\bparties\b|\bgoes? out partying", "dance"),
    (r"\bsleep|\basleep\b|\bsleeping\b|\bpajamas\b", "sleep"),
    (r"\bpanic|\bbreaks? loose|\bterrified|\bscream|\bran away|\bdisappears?\b", "panic"),
    (r"\bstarving\b|\bhungry\b|\bgrumpy\b", "hungry"),
    (r"\bhuss\b|\bcheer|\bcelebrat|\bsaved\b|\bhappy\b", "cheer"),
    (r"\bpedal", "pedal"),
    (r"\bknit", "knit"),
    (r"\bline wraps|\bthe line\b|\bqueue", "queue"),
    (r"\bgrab\w* (warm |hot |fresh )?(croissant|food|noodle|bread)|\beat\b|\beating\b|\bsells out", "eat"),
    (r"\bvideo games\b|\bgames? all night\b|\bconsoles?\b|\bgaming\b", "game"),
    (r"\bcold\b|\bfreez", "shiver"),
    (r"\bwaiting\b|\bwait\b", "wait"),
    (r"\bran\b|\brunning\b|\bstorms?\b|\bchase|\bruns? (out|away|to|through|after|past|around|\w+ kilometers)|\brun!", "run"),
    (r"\bwalks? out\b|\bknocks?\b", "walk"),
]
# who does it: the whole town, or the characters on screen
SCOPE_ALL = r"\b(everybody|everyone|whole town|the town|town|hundreds|thousands?|crowd|people|gamers|all|every single|dogs|kids, parents)\b"

# nouns that deserve an insert shot (close-up of the object) when the narrator says them
INSERTS = {"noodles": "🍜", "pot": "🍲", "bike": "🚲", "recipe": "📜", "sweater": "🧶", "sweaters": "🧶",
           "needles": "🪡", "croissants": "🥐", "basket": "🧺", "bell": "🔔", "megaphone": "📣", "manuals": "📘",
           "fireworks": "🎆", "phone": "📱", "photo": "📸", "transformer": "⚡", "bikes": "🚲", "flower": "🪴"}

LIGHTS_OFF = r"grid goes down|power goes out|blackout|lights go out|goes dark"
LIGHTS_ON = r"lights? (flicker )?(come |comes )?back on|power (is )?back|lights flicker back"


def _clean(w):
    return re.sub(r"[^a-z']", "", w.lower())


def analyze(lines, beats):
    stickers, actions, inserts, lights = [], [], [], []
    last_sticker = -9
    for ln in lines:
        text = ln["text"].lower()
        # stickers synced to words (max one every 0.9 s, no repeats in a row)
        prev = None
        for w, a, _ in ln["words"]:
            cw = _clean(w)
            for pat, emo in STICKERS:
                if emo and re.match(pat, cw):
                    if a - last_sticker >= 0.9 and emo != prev:
                        stickers.append(dict(t=round(a, 3), emoji=emo))
                        last_sticker, prev = a, emo
                    break
        for pat, act in ACTIONS:
            if re.search(pat, text):
                scope = "all" if re.search(SCOPE_ALL, text) or ln["who"] == "crowd" else "cast"
                actions.append(dict(start=round(ln["start"], 3), end=round(ln["end"] + 0.3, 3), action=act,
                                    scope=scope, who=ln["who"]))
                break
        if ln["who"] == "narrator":
            for w, a, e in ln["words"]:
                cw = _clean(w)
                if cw in INSERTS:
                    inserts.append(dict(start=round(a - 0.15, 3), end=round(a + 1.3, 3), emoji=INSERTS[cw]))
                    break
        m = re.search(LIGHTS_OFF, text)
        if m:
            lights.append(dict(t=_word_time(ln, m.group(0)), state="off"))
        m = re.search(LIGHTS_ON, text)
        if m:
            lights.append(dict(t=_word_time(ln, m.group(0)), state="on"))
    return dict(stickers=stickers, actions=actions, inserts=inserts, lights=lights)


def _word_time(ln, phrase):
    last = _clean(phrase.split()[-1])
    for w, a, _ in ln["words"]:
        if _clean(w) == last:
            return round(a, 3)
    return round(ln["start"], 3)


def describe(vis):
    """Human-readable summary (used by tools/storyboard.py)."""
    out = []
    for a in vis["actions"]:
        out.append(f"{a['start']:6.1f}s  {a['scope']:4s} -> {a['action']}")
    for i in vis["inserts"]:
        out.append(f"{i['start']:6.1f}s  insert shot {i['emoji']}")
    for l in vis["lights"]:
        out.append(f"{l['t']:6.1f}s  lights {l['state']}")
    out.append(f"stickers: {' '.join(s['emoji'] for s in vis['stickers'])}")
    return "\n".join(sorted(out))
