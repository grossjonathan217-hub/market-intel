#!/usr/bin/env python3
"""Quick visual check without rendering a whole video: one frame per beat.

    python contact_sheet.py stories/02_sweater_town.json   -> output/<id>_sheet.png
"""
import json
import os
import sys

from PIL import Image

import make_short as m

for path in sys.argv[1:]:
    s = json.load(open(path))
    tl = m.build_timeline(s)
    print(m.report(s, tl))
    r = m.Renderer(s, tl)
    ims = []
    for b in tl["beats"]:
        t = b["start"] + min(2.5, (b["end"] - b["start"]) * .5)
        ims.append(r.frame(int(t * m.FPS)).resize((360, 640)))
    cols = 4
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (360 * cols, 640 * rows))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 360, (i // cols) * 640))
    out = os.path.join(m.OUT, os.path.splitext(os.path.basename(path))[0] + "_sheet.png")
    os.makedirs(m.OUT, exist_ok=True)
    sheet.save(out)
    print("sheet:", out)
