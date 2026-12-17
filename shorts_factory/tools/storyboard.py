#!/usr/bin/env python3
"""What will the viewer SEE when each line is spoken?  (cheap check before a full render)

    python tools/storyboard.py stories/03_the_blackout.json [--no-render] [--lines | --at 12.5,40]

--lines: one still per spoken character line (checks chat bubbles); --at: stills at given seconds.

Prints the script-to-picture plan (crowd actions, insert shots, lights, stickers) and renders one
still per event into output/<id>_storyboard.png.
"""
import glob
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
sys.argv, args = sys.argv[:1], sys.argv[1:]
import make_short as m  # noqa: E402
from factory import visualizer  # noqa: E402

for path in [a for a in args if a.endswith(".json")]:
    s = json.load(open(path))
    sid = os.path.splitext(os.path.basename(path))[0]
    tl = m.build_timeline(s)
    v = tl["vis"]
    print(f"== {sid}\n" + visualizer.describe(v))
    if "--no-render" in args:
        continue
    ev = [(a["start"] + .6, f"{a['scope']}: {a['action']}") for a in v["actions"]]
    ev += [(i["start"] + .5, f"insert {i['emoji']}") for i in v["inserts"]]
    ev += [(l["t"] + .9, f"lights {l['state']}") for l in v["lights"]]
    if "--at" in args:  # explicit times: --at 12.5,40,61
        ev = [(float(x), "t") for x in args[args.index("--at") + 1].split(",")]
    if "--lines" in args:  # one still in the middle of every spoken character line
        ev = [((l["start"] + l["end"]) / 2, l["who"]) for l in tl["lines"] if l["who"] not in ("narrator", "crowd")]
    ev.sort()
    frames = [int(t * m.FPS) for t, _ in ev][:24]
    tj = os.path.join(m.OUT, sid + ".sb.json")
    m.export_timeline(s, tl, tj)
    pre = os.path.join(m.OUT, "_sb_" + sid)
    subprocess.run(["node", "render3d.js", tj, "-", pre, "--stills", ",".join(map(str, frames))], check=True)
    ims = []
    f = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 18)
    for (t, lab), fr in zip(ev, frames):
        im = Image.open(f"{pre}_{fr:05d}.png").convert("RGB").resize((240, 427))
        ImageDraw.Draw(im).rectangle([0, 395, 240, 427], fill="#000")
        ImageDraw.Draw(im).text((6, 400), f"{t:.1f}s {lab}", font=f, fill="#fff")
        ims.append(im)
    cols = 8
    sheet = Image.new("RGB", (240 * cols, 427 * ((len(ims) + cols - 1) // cols)))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 240, (i // cols) * 427))
    out = os.path.join(m.OUT, sid + "_storyboard.png")
    sheet.save(out)
    for x in glob.glob(pre + "_*.png") + [tj]:
        os.remove(x)
    print("storyboard:", out)
