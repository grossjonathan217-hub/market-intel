#!/usr/bin/env python3
"""Find words the narrator may say wrong or choppy - before rendering, without tokens.

    python tools/pron_check.py stories/06_*.json          # dictionary check (instant)
    python tools/pron_check.py stories/06_*.json --asr    # + listen to every line with the offline recognizer

Flags:  GUESS   word not in the pronunciation dictionary (espeak guess) -> add to story "lexicon" or respell
        CAPS    abbreviation that may be spelled out letter by letter
        DIGIT   digits left after respelling
        CHOPPY  line with many commas/full stops in a row (sounds stop-start)
        HEARD   (--asr) recognizer misheard much of the line -> rewrite or add "say"
Exit code 0 = clean, 1 = something to look at. Fixes: story "lexicon": {"Word": "phonemes"},
or a line "say": "spoken text" (captions keep "text").
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from factory import voice, lexicon  # noqa: E402

args = sys.argv[1:]
bad = 0
for path in [a for a in args if a.endswith(".json")]:
    st = json.load(open(path))
    voice.STORY_LEX.clear(); voice.STORY_LEX.update(st.get("lexicon", {}))
    names = {c.get("name", k) for k, c in st["cast"].items()}
    print("==", os.path.basename(path))
    seen = set()
    for bi, b in enumerate(st["beats"]):
        for li, ln in enumerate(b["lines"]):
            if ln.get("who") == "crowd":
                continue
            raw = ln.get("say", ln["text"])
            sp = voice.speakable(raw)
            tag = f"  b{bi}.l{li}"
            r = voice.phonemes(sp, tokens=True)
            if r:
                for t in r[1]:
                    w = t.text
                    if t.rating is not None and t.rating <= 2 and w not in seen and w not in voice.STORY_LEX:
                        seen.add(w)
                        print(f"{tag} GUESS  {w!r} -> /{t.phonemes}/" + ("  (name: check once by ear)" if w in names else ""))
                        bad += 1
            for w in re.findall(r"\b[A-Z]{2,}\b", sp):
                if w not in lexicon.LEX and w not in voice.STORY_LEX and w not in seen and w not in ("I",):
                    seen.add(w); print(f"{tag} CAPS   {w!r} (spelled out? write it as spoken)"); bad += 1
            if re.search(r"\d", sp):
                print(f"{tag} DIGIT  {sp!r}"); bad += 1
            stops = len(re.findall(r"[.,!?;]", re.sub(r"\b[AP]\.M\.", "AM", sp))); words = len(sp.split())
            if words and stops / words > .4 and words > 5:
                print(f"{tag} CHOPPY {sp!r} ({stops} stops / {words} words)"); bad += 1
            if "--asr" in args:
                from factory import asr
                y = voice.synth(raw, voice.NARRATOR["voice"], voice.NARRATOR["speed"])
                e = asr.wer(sp, asr.recognize(y))
                if e > .5:
                    print(f"{tag} HEARD  wer {e:.2f}: {sp!r}"); bad += 1
print("OK" if not bad else f"{bad} thing(s) to check")
sys.exit(1 if bad else 0)
