#!/usr/bin/env python3
"""Burn the spoken words into a finished clean video, one big word at a time (about 1 minute, no 3D render).

    python tools/captions.py stories/07_balloon_town_part1.json [more.json ...]

Reads output/<id>.mp4 (picture without any text) and writes output/<id>_words.mp4.
"""
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
paths = sys.argv[1:]
sys.argv = sys.argv[:1]
import json  # noqa: E402

import make_short as m  # noqa: E402

FONTS = os.path.join(ROOT, "cache", "fonts")


def font():
    """libass takes the thinnest weight of a variable font, so cut out the bold one."""
    dst = os.path.join(FONTS, "FredokaBold.ttf")
    if not os.path.exists(dst):
        from fontTools.ttLib import TTFont
        from fontTools.varLib import instancer
        os.makedirs(FONTS, exist_ok=True)
        f = TTFont(glob.glob(os.path.join(ROOT, "scene3d", "**", "Fredoka.ttf"), recursive=True)[0])
        f = instancer.instantiateVariableFont(f, {a.axisTag: 700 if a.axisTag == "wght" else a.defaultValue for a in f["fvar"].axes})
        for n in f["name"].names:
            if n.nameID in (1, 4, 6, 16):
                n.string = "FredokaBold"
        f.save(dst)
    return FONTS


def ts(t):
    c = max(0, round(t * 100))
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def ass(tl):
    rows = [(w[0], w[1] - .04, l["end"] + .25) for l in tl["lines"] for w in l["words"]]
    out = []
    for i, (w, a, end) in enumerate(rows):
        b = min(end, rows[i + 1][1]) if i + 1 < len(rows) else end
        w = w.translate(str.maketrans("", "", '"“”{}\\'))
        size = 128 if len(w) > 11 else 150 if len(w) > 8 else 176
        out.append(f"Dialogue: 0,{ts(a)},{ts(b)},W,,0,0,0,,{{\\pos(540,1262)\\fs{size}\\fscx118\\fscy118\\t(0,90,\\fscx100\\fscy100)}}{w}")
    return ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: W,FredokaBold,176,&H0026FFF2,&H0026FFF2,&H00000000,&H73000000,0,0,0,0,100,100,-1,0,1,11,8,5,0,0,0,1\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(out) + "\n")


for p in paths:
    sid = os.path.splitext(os.path.basename(p))[0]
    src, sub, dst = (os.path.join("output", sid + e) for e in (".mp4", ".ass", "_words.mp4"))
    open(sub, "w").write(ass(m.build_timeline(json.load(open(p)))))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", f"ass={sub}:fontsdir={font()}", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "17", "-maxrate", "7500k", "-bufsize", "15000k", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", dst], check=True)
    os.remove(sub)
    print("words:", dst)
