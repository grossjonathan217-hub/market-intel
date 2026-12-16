#!/usr/bin/env python3
"""Quick visual check without rendering a whole video: 2 frames per beat (3D engine).

    python contact_sheet.py stories/02_sweater_town.json   -> output/<id>_sheet.png
"""
import glob
import json
import os
import subprocess
import sys

from PIL import Image

import make_short as m

for path in sys.argv[1:]:
    s = json.load(open(path))
    sid = os.path.splitext(os.path.basename(path))[0]
    tl = m.build_timeline(s)
    print(m.report(s, tl))
    tj = os.path.join(m.OUT, sid + ".timeline.json")
    os.makedirs(m.OUT, exist_ok=True)
    m.export_timeline(s, tl, tj)
    frames = []
    for b in tl["beats"]:
        d = b["end"] - b["start"]
        frames += [int((b["start"] + d * .3) * m.FPS), int((b["start"] + d * .75) * m.FPS)]
    prefix = os.path.join(m.OUT, "_still_" + sid)
    subprocess.run(["node", os.path.join(m.ROOT, "render3d.js"), tj, "-", prefix, "--stills", ",".join(map(str, frames))], check=True)
    ims = [Image.open(f"{prefix}_{f:05d}.png").convert("RGB").resize((270, 480)) for f in frames]
    cols = 8
    sheet = Image.new("RGB", (270 * cols, 480 * ((len(ims) + cols - 1) // cols)))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 270, (i // cols) * 480))
    out = os.path.join(m.OUT, sid + "_sheet.png")
    sheet.save(out)
    for f in glob.glob(prefix + "_*.png"):
        os.remove(f)
    os.remove(tj)
    print("sheet:", out)
