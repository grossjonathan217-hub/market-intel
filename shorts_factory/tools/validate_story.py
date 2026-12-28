#!/usr/bin/env python3
"""Check a story JSON before rendering (instant, no TTS, no tokens).

    python tools/validate_story.py stories/*.json

Checks: required keys, cast ids, known backgrounds/SFX/moods, hook + happy ending,
~10 s per beat and > 60 s total (estimated from word counts), at least 3 different people.
Exit code 1 if any ERROR.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from factory import sfx  # noqa: E402

BGS = {"plaza_day", "plaza_sunset", "plaza_dusk", "factory", "party_town", "night_street", "blackout", "gaming_night", "snow_town", "snow_night", "dawn", "morning",
       "park_day", "park_night", "station", "kitchen", "bakery", "cozy_room", "gym"}
MOODS = {"happy_calm", "angry", "neutral", "happy", "sad", "shock"}
WPS = 2.9  # words per second of the narrator (measured)


def check(path):
    errs, warns = [], []
    try:
        s = json.load(open(path))
    except Exception as e:  # noqa: BLE001
        return [f"invalid JSON: {e}"], [], 0
    for k in ("title", "cast", "beats"):
        if k not in s:
            errs.append(f"missing '{k}'")
    if errs:
        return errs, warns, 0
    cast = s["cast"]
    total = 0.2
    people = set()
    for i, b in enumerate(s["beats"]):
        tag = f"beat {i + 1} ({b.get('label', '?')})"
        if b.get("bg") not in BGS:
            errs.append(f"{tag}: unknown bg '{b.get('bg')}' (use one of {sorted(BGS)})")
        for cid in b.get("on_screen", []) + b.get("enter", []) + ([b["focus"]] if b.get("focus") else []):
            if cid not in cast:
                errs.append(f"{tag}: '{cid}' is not in cast")
        mood = b.get("mood", {})
        for v in (mood.values() if isinstance(mood, dict) else [mood]):
            if v not in MOODS:
                errs.append(f"{tag}: unknown mood '{v}'")
        for e in b.get("sfx", []) + [e for ln in b.get("lines", []) for e in ln.get("sfx", [])]:
            if e.get("name") not in sfx.LIBRARY:
                errs.append(f"{tag}: unknown sfx '{e.get('name')}' (have {sorted(sfx.LIBRARY)})")
        words = 0
        for ln in b.get("lines", []):
            who = ln.get("who", "narrator")
            if who not in ("narrator", "crowd") and who not in cast:
                errs.append(f"{tag}: line speaker '{who}' not in cast")
            if who in cast:
                people.add(who)
            words += len(ln.get("text", "").split())
        dur = words / WPS + 0.12 * len(b.get("lines", [])) + 0.12
        total += dur
        if not b.get("lines"):
            errs.append(f"{tag}: no lines")
        elif not s.get("concept") and (dur < 6 or dur > 14):
            warns.append(f"{tag}: ~{dur:.1f}s (aim for 8-12 s so new info comes every ~10 s)")
        people |= set(b.get("on_screen", []))
    first, last = s["beats"][0], s["beats"][-1]
    if "in this town" not in " ".join(l["text"].lower() for l in first["lines"]):
        warns.append("hook beat should say 'In this town, ...'")
    if last.get("energy") != "happy" and s.get("part", 2) == s.get("parts", 2):
        warns.append("last beat should have energy 'happy' (problem solved, everyone happy)")
    if not s.get("concept") and not any(l.get("who") == "crowd" for l in last["lines"]):
        warns.append("last beat has no crowd 'Huss! Huss! Huss!' line")
    if len([p for p in people if cast[p].get("kind") != "emoji"]) < 3:
        warns.append("fewer than 3 different people introduced")
    if total < 60:
        errs.append(f"estimated length {total:.0f}s < 62 s: add lines")
    return errs, warns, total


def main():
    bad = False
    for p in sys.argv[1:]:
        e, w, t = check(p)
        status = "ERROR" if e else ("WARN" if w else "OK")
        print(f"[{status}] {os.path.basename(p)}  ~{t:.0f}s")
        for x in e:
            print("   ERROR", x)
        for x in w:
            print("   warn ", x)
        bad |= bool(e)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
