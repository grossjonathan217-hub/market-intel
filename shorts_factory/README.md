# Shorts Factory: "In this town…" story videos

Takes a small JSON story and builds a finished **1080×1920 YouTube Short / TikTok**
with voice, captions, sound effects and music. Rendering runs locally and costs no tokens.
New stories use an ElevenLabs narrator (about 1,000 credits per episode); older ones use the free local voice.

**New format:** two episodes per idea, see [`stories/TWO_PART_GUIDE.md`](stories/TWO_PART_GUIDE.md).

```bash
./setup.sh                                   # once: deps + Kokoro voice model (~350 MB)
python make_short.py "stories/*.json" --workers 4   # 3D (default), ~5 min per video
python make_short.py stories/x.json --engine 2d     # old flat 2D look, ~1 min
python make_short.py stories/05_the_goose.json --preview   # fast low-res check
python contact_sheet.py stories/05_the_goose.json          # 2 frames per beat -> PNG
```

Each story produces `output/<id>.mp4`, `<id>.srt` (subtitles) and `<id>_script.txt`
(the timed script plus a suggested post caption).

## What each tool does

| File | Job |
|---|---|
| `factory/eleven.py` | ElevenLabs narrator. The whole episode is one take, cut into lines at the real pauses, with word times checked twice (API timestamps, then the offline recognizer). Takes are stored in `takes/`. On your own computer set `ELEVENLABS_API_KEY`; in the cloud the key is a network secret of the environment. |
| `factory/asr.py` | What a listener understands: Parakeet speech recognition, offline. Used by `review.py` for every line, with and without music. |
| `scene3d/concepts.js` | Town ideas made visible: balloon town (pop, let go, follow, drop) and lava town (rising lava, jumps, soup). Each event happens on the spoken word. |
| `factory/voice.py` | Kokoro TTS (54 voices). Trims silence so pacing is tighter than a human read. Light studio chain (rumble cut, presence, soft compression). Estimates word timings for captions. Layers voices for crowd chants ("Huss! Huss! Huss!"). Results are cached in `cache/tts`. |
| `factory/sfx.py` | 19 synthesized effects: whoosh, pop, ding, sparkle, boom, thud, bounce, riser, record scratch, sad trombone, crowd cheer, clap, power down/up, goose honk, bark, bell, clock tick, snow chime. No licensing issues. |
| `factory/music.py` | Background beat that follows the story's energy: `low` (problem), `mid`, `high` (hook/plan) and `happy` (major key for the ending). |
| `factory/scenes.py` | 15 backgrounds (party town, night street, blackout, snow town, dawn, park, kitchen, bakery, gym…), particles (confetti, snow, fireworks, sparks), blocky toy-style characters with hairstyles, accessories, lip-sync, blinking and moods (`happy`, `sad`, `shock`), and emoji props. |
| `scene3d/` | **3D engine** (three.js in headless Chromium): a blocky toy-style town with a plaza, park, power station and interior rooms (kitchen, bakery, living room, gym), plus day, night, party, snow, dawn and blackout lighting. Characters walk, talk with gestures, jump, dance and react, and a crowd of extras fills the scenes. |
| `scene3d/director.js` | **Automatic camera director**: cuts every 2 to 3.5 s and never uses the same shot twice in a row. Shots: drone dive, aerial, flyby, street level, close-up, medium, low angle (hero), over-the-shoulder, two-shot, orbit, crane, follow from behind and pull-out. Picks shots by who is speaking, adds handheld drift, a punch-in on every cut and shake on hits. |
| `render3d.js` | Renders the frames in parallel browser workers and muxes the video with the audio. |
| `tools/captions.py` | Burns the spoken words into a finished clean video as an extra file (`output/<id>_words.mp4`), no 3D render. |
| `scene3d/post.js` | Film look for the two-part stories: ambient occlusion, depth of field, glow, colour grade. |
| `make_short.py` | Builds the timeline, mixes the audio (voice at the front, music ducked to −27 dB under speech, SFX at −19 dB under speech and −11 dB in gaps, loudnorm to −14 LUFS), and renders word-by-word captions, chapter cards, a progress bar, punch-in zooms, camera shake on hits and flash transitions, then encodes the MP4. |
| `contact_sheet.py` | Two 3D frames per beat, for a quick visual check. |

## Writing a new video (the formula)

Copy `stories/_template.json.example` and keep this structure (about 10 s per beat, 65–80 s in total):

1. **Hook** (`IN THIS TOWN...`): "In this town, everybody X." → hero: "Except me." → a stake ("…and tonight, everything breaks").
2. **THE PROBLEM**: what is wrong, in numbers ("300 dogs. Gone.").
3. to 5. **MEET …**: one new person per beat, each with `label` + `sub` + a short line of their own.
6. **THE PLAN**: the hero's idea (`riser` SFX, `energy: high`).
7. **Climax**: a time stamp as the label ("3:00 A.M."), and the plan works.
8. **HAPPY ENDING**: everyone `mood: happy`, crowd "Huss! Huss! Huss!", a callback to the hook line.

Beat keys: `bg` (party_town, night_street, blackout, gaming_night, snow_town, snow_night, dawn, morning, park_day, park_night, station, kitchen, bakery, cozy_room, gym), `label`, `sub`, `label_color`, `energy`, `on_screen`, `focus`, `enter`,
`mood` (`{"name": "happy"}` or `{"*": "happy"}`), `icons` (emojis), `particles`,
`particles_front`, `sfx` ([{name, at}]), `transition_sfx`, `tail`.
Line keys: `who` (`narrator` / cast id / `crowd`), `text`, `pause`, `pre`, `sfx` ([{name, at, after}]).
Cast keys: `voice`, `speed`, `skin`, `hair`, `hair_style` (short, long, bun, curly, spiky, cap,
beanie, police, chef, bald), `shirt`, `pants`, `acc` (glasses, beard, headphones, apron, scarf,
badge, sweater), `prop` (emoji), `caption` (caption colour), or `kind: "emoji"` for animals (`"emoji": "🪿"` becomes a 3D goose).

## Tempo (for short attention spans)
- **A cut about every 1.6 s.** `plan_cuts()` in `make_short.py` plans the cuts at word boundaries. The 3D director and the audio both use the same plan, and each cut gets a quiet swish.
- **Between chapters:** a whip-pan with motion blur. **Every other cut:** a 0.07 s zoom blur plus a punch-in.
- **Energetic shots:** every shot starts fast and then settles.
- **Pauses:** 0.07 s between lines and 0.12 s between chapters. The narrator speaks at 1.11×.
- **Chapter cards:** they animate in within 0.2 s.
- **Per-story tuning:** `"pace": {"line_gap": 0.07, "beat_gap": 0.12, "cut": 1.6, "swish_db": -30}`.

## Voice
Narrator presets (`"narrator": "warm"` in a story): warm (default), classic, deep, smooth, british. `tools/narrator_pick.py` renders them all back to back into `output/audition/narrators.wav`, so you can pick by ear. On 20 story lines, warm was clearer than the old classic voice (word error 0.105 vs 0.128) with 38 % fewer pitch glitches. The chain now adds more warmth, a silky top end, a stronger de-esser, soft analog saturation and a faint short plate.
**Pronunciation:** text is turned into phonemes with misaki, the pronunciation dictionary Kokoro was trained on, instead of espeak. On 30 story lines the recognizer misheard 16 % fewer words (0.204 vs 0.243). Set `SHORTS_G2P=espeak` to compare.
**Human feel:** a soft synthesized in-breath before longer sentences (`voice.breath`, turn off with `"breaths": false`), plus natural rhythm: a slightly longer pause after a full stop and a shorter one after a comma.
One adult male narrator reads the whole story, including the characters' quoted lines. The characters still
lip-sync their own lines. The default is a Kokoro blend, `am_michael*0.7+am_onyx*0.3`: deep (~106 Hz),
calm but not monotone. It goes through a broadcast chain: pauses shortened to at most 0.24 s, added warmth,
presence and a de-esser, soft compression and a tiny room. Change it in `factory/voice.py` (`NARRATOR`).
Pronunciation safety: soft-onset-aware trimming (no clipped h/f/s), crossfaded pause shortening (no clicks), a
mild de-esser, speed 1.04, and a text normaliser (`speakable()`: Mrs. → Missus, 10 km → 10 kilometers, 9× → 9 times, … → pause).
`tools/speech_check.py` speaks every line, runs an offline recognizer (pocketsphinx) over it and reports clarity (WER),
clicks and cut-off onsets, and `--compare` compares voice settings. Measured: 0 clicks, 0 cut-off onsets, and clarity equal to unprocessed Kokoro.
`tools/voice_audition.py` renders every male voice and blend side by side, with pitch, liveliness and fluency
numbers, into `output/audition/all.wav`. **Best take:** every narrator line is spoken 3 ways (small blend and speed variations), each take is scored by the offline recognizer plus pitch-glitch and click detectors (`factory/asr.py`), and the cleanest take is used. The choice is cached, so re-renders cost nothing.
To give characters their own voices again, set `"voice_mode": "multi"` in a story.

## Look: "blox" style (default)
`scene3d/blox.js` gives everything the look of block-building online games, as an original take (no logos or game assets):
- studs on every upward-facing surface, computed in the shader from world position. Any size works, and studs fade out at a distance instead of shimmering.
- glossy toy-plastic materials with soft studio reflections. They switch off at night and in blackouts.
- floating name tags. Cast members show their names; townspeople get funny game-style usernames (xX_BaconChef_Xx …). Tags hide when they would cover the title card.
- white chat bubbles over the speaker for every character line. They stay below the title card and above the caption.
- rounded game font (Fredoka, OFL licensed, `scene3d/fonts/`).

For the older matte look, add `?style=plain` to the page URL.

## Pronunciation tools
`factory/lexicon.py` turns written text into what a narrator would say, before the voice sees it:
- 2:59 → "two fifty-nine", 3:00 → "three o'clock", 500K → "five hundred thousand", 50% → "fifty percent", Mrs. → Missus
- A.M./P.M. (any spelling) are spoken as one fluent word, "ay-em" / "pee-em"
- exact phonemes for words that must always sound the same (OK, DJ, TV …)

Stories can add their own words with `"lexicon": {"Rosa": "ɹˈOzə"}`, or give a line `"say": "…"` (spoken text, while the captions keep `"text"`).

`tools/pron_check.py story.json [--asr]` lists everything risky:
- GUESS: the word is not in the dictionary
- CAPS: an abbreviation that might be spelled out
- DIGIT: digits left after rewriting
- CHOPPY: too many stops in a row
- HEARD: the line was misheard by the offline recognizer

## Review (critic)
`tools/review.py story.json` checks the finished video and prints a score out of 100, plus an IMPROVE list that says where and what to change. It checks:
- size, length and loudness, and frozen frames
- the music/voice balance
- voice clarity, alone and in the mix (the latter shows which effect or music masks which line)
- pitch wobbles and dead air
- pronunciation risks
- beat lengths and speaking speed, and the hook timing
- whether the picture shows what is said

The report is also saved as `output/<id>_review.json`. Loop: render → review → fix the top items → render again.

## Music
`factory/music.py` builds a game-style track that follows each beat's energy:
- chords with 7ths and a catchy 2-bar lead melody (rounded-square game tone; a bell when the energy is low)
- a sidechain pump on the kick, reverb, and the beat

Under the voice only the speech band (300 Hz–4 kHz) ducks, to −26 dB; bass and drums keep going. That way the music stays audible and the voice stays clear. Set it per story with `"music": {"level_db": -13, "duck_db": -24, "bpm": 100, "key": "A", "seed": 11}`.

## Sound design (automatic)
`factory/sfx.py` has 44 synthesized effects: coin, level_up, tada, boing, bass_drop, airhorn, ka_ching, error_buzz, notify, bubble, slide_up/down, pew, rimshot, drumroll, glitch, zap, rewind, click, suspense, magic, snore, gulp, footsteps, plus the older ones.
`factory/autosfx.py` reads the script and places them under the voice:
- trigger words: money → ka-ching, idea → magic, finally/won → level-up, boom → bass drop, sleep → snore, …
- a bass drop on the hook
- a slide whistle after "except me"
- a chat pop on every character line
- a fanfare on the happy ending and a level-up at the end

It never stacks effects. To add a rule, add one line to `WORDS`. To turn it off for a story, set `"auto_sfx": false`.

## Script → picture (the video shows what is said)
`factory/visualizer.py` reads the script before rendering and turns it into stage directions:
- **Crowd actions:** "the whole town dances" → all 30 townspeople dance. The same works for sleep, panic, run, queue, eat, pedal, knit, game, shiver, wait, hungry and cheer. "Everyone except me" → the hero does not join in.
- **Insert shots:** a noun the narrator stresses (recipe, soup, book, …) gets a close-up cut of that object.
- **Lights:** "the lights go out/on" switches the town's lights, with flicker.
- **Stickers:** emoji popping in sync with the spoken word, with a soft pop.

`tools/storyboard.py stories/NN.json` prints this plan and renders one still per event into `output/NN_storyboard.png`, so the plan can be checked in seconds without rendering the whole video. To add a new action, add one regex line in `ACTIONS` and a pose in `scene3d/avatar.js`.

## Low-token workflow (agents + tools)
| Tool | What it does |
|---|---|
| `.claude/agents/shorts-writer.md` | Sonnet agent: turns ideas into validated story JSON |
| `.claude/agents/shorts-producer.md` | Haiku agent: renders and runs QC, returns one line per video |
| `tools/produce.sh` | validate → render → QC in one command |
| `tools/validate_story.py` | instant check: keys, cast, backgrounds, SFX, ~10 s beats, >60 s, hook + happy ending |
| `tools/qc.py` | checks the finished MP4: duration, 1080x1920, −14 LUFS, peaks, white/black/frozen frames, plus a 16-frame sheet |
| `tools/voice_audition.py` | compares narrator voices |
| `tools/storyboard.py` | script→picture plan + stills at each event (fast preview); `--lines` = one still per character line, `--at 3,40` = stills at given seconds |
| `tools/narrator_pick.py` | all narrator presets back to back, to pick a voice by ear |
| `tools/speech_check.py` | pronunciation/smoothness check per line (offline recognizer, clicks, cut-off starts) |

## Posting tip
The music is original, so it is safe to post. If you want the trend sound ("Numbers" by TEMPOREX),
add it in the TikTok/YouTube editor at 5–10 % volume. Your voice and SFX stay on top.
