---
name: in-this-town-shorts
description: Make new "In this town, everybody X... except me" story videos (YouTube Shorts / TikTok, 1080x1920, English, >60s) with the local shorts_factory. Use when asked for new trend videos, story shorts, or variants.
---
# In-this-town shorts

All rendering is local and free; the only work is writing a story JSON.

1. If `shorts_factory/models/` is missing, run `shorts_factory/setup.sh`.
2. Write `shorts_factory/stories/NN_slug.json`, copying the structure of `stories/_template.json.example`
   and following the 8-beat formula in `shorts_factory/README.md`: hook, problem, 3 "MEET" beats with new people,
   plan, climax, happy ending with "Huss! Huss! Huss!" and a callback. Aim for ~25 spoken words per beat.
3. `cd shorts_factory && python contact_sheet.py stories/NN_slug.json` prints the beat timings (target 65-80 s,
   ~10 s per beat) and saves `output/NN_slug_sheet.png`. Look at it once.
4. `python make_short.py stories/NN_slug.json --workers 4` (3D, about 5 min per video; run it in the background).
5. Deliver `output/NN_slug.mp4` and the `_script.txt` post caption.
