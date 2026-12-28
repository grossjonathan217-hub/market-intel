---
name: in-this-town-shorts
description: Make new "In this town, everybody X... except me" story videos (YouTube Shorts / TikTok, 1080x1920, English, >60s, always two episodes, blocky 3D characters, one male ElevenLabs narrator) with the local shorts_factory. Use when asked for new trend videos, story shorts, or variants.
---
# In-this-town shorts (cheap path)

Rendering, voice, music, SFX and QC are local tools, so keep the main conversation light:

1. Delegate writing: Agent `shorts-writer` with the ideas (or "N new ideas"). It writes and validates `shorts_factory/stories/NN_*.json`.
2. Delegate rendering: Agent `shorts-producer` with the story paths. It runs `tools/produce.sh` (validate, render, QC) and returns PASS/FAIL lines.
3. Optionally open each `output/<id>_qc.png` once, then send the `output/<id>.mp4` files and the post caption from `output/<id>_script.txt`.

Defaults: English only, no text in the picture (`tools/captions.py` adds the spoken words as an extra file when wanted), two episodes per idea (part 1 ends on a cliffhanger, part 2 solves it), longer than 60 s each, ElevenLabs narrator "brian", see `stories/TWO_PART_GUIDE.md`.
ElevenLabs: the key is a network secret of the cloud environment, never in files. HTTP 401/403 means the secret is missing: call `request_credential` for api.elevenlabs.io (header xi-api-key).
Finished takes live in `takes/` and are committed; re-rendering costs no credits.

Manual commands: `tools/validate_story.py`, `tools/storyboard.py` (script→picture plan + stills), `make_short.py --workers 4`, `tools/qc.py output/*.mp4`,
`contact_sheet.py` (stills), `tools/voice_audition.py` (compare narrator voices; the default is in `factory/voice.py: NARRATOR`).
