# Two-part town stories (ElevenLabs voice, town concept)

One idea = two episodes (`NN_x_part1.json`, `NN+1_x_part2.json`), each 60 to 85 s, about 175 to 220 spoken words, English only.
Copy `07_*` / `08_*` (balloon) or `09_*` / `10_*` (lava) and change them.

## What keeps people watching
1. **0 to 3 s:** "In this town, <absurd thing that is normal here>." The picture already shows it.
2. **3 to 10 s:** "And it is strictly forbidden to <do the obvious human thing>." Then the price of breaking it.
3. **Every 5 to 10 s something new:** a person with a label, a rule, a sound, a twist. No line repeats what we already know.
4. **People:** the hero at the bottom of the town, a friend, the person guarding the rule, one odd person nobody listens to.
5. **Plant the solution early** ("he says the lava smells like lunch"). Viewers rewatch part 1 to find it.
6. **Part 1 ends in the middle of the action:** the hero breaks the rule, everyone screams, one strange thing happens, cut.
7. **Part 2 opens with the answer in under 6 s**, then asks the bigger question: who invented the rule, and why?
8. **Ending:** the rule was made from fear, nobody is punished, everybody is happy, and the last line turns the first line around.

Do not copy existing videos, games or characters. Invent the town.

## Story keys
`"voice_engine": "eleven"`, `"eleven": {"voice": "brian"}` (brian, liam, chris, adam, george, eric, bill), `"concept": "balloon" | "lava"`,
`"part": 1, "parts": 2` (used in the post caption; nothing is written into the picture), `"npc_tags": false`, `"auto_stickers": false`, `"auto_actions": false`.
The narrator speaks every line in one take. Takes are stored in `takes/`; only changed text costs credits (about 1,000 characters per episode).
So: finish the script first, then render.

## Beat keys
`bg`: plaza_day, plaza_sunset, plaza_dusk, factory (or any older one). `npc` (crowd): stand, scared, laugh, away, panic, panic_still, run, queue, cheer, soup_party.
`mood`: neutral, happy_calm, happy (jumps), sad, shock, angry. `pos`: `{"theo": [x, z]}`.
`clock`: `[8, 50]` sets the town hall clock (it must match what the narrator says).
Lava only: `high` (everyone on blocks), `low` (who stands on the ground), `lava` (level, -1 = dry), `soup`.

## Line keys
`shots`: what the camera shows, in order, cut on spoken words. `npc`: crowd mode from this line on.
Shots: drone, aerial, crowd, street, orbit, pullout, rooftop, wide, hero:x, closeup:x, medium:x, low:x, behind:x, walk:x, two:a:b, ots:a:b (camera behind b, looking at a),
up:x, topdown:x, jump:x, hand:x, balloon:x, chain:x, balloons, clock, npc:n, npcsad:n, queue, queue_back, lava, soup:x, pot, room_wide, room_corner.
`do`: things that happen exactly on a word: `{"act": "pop", "at": "pops", "who": "nia"}`. `at` = a word of the line, or seconds; `"after": true` counts from the end of the line.
Acts: eyes (`state`: closed, one, open), clock (`time`: [9, 0]), mood (`mood`), npc (`npc`), sfx (`name`, `gain`), step (`dx`), pop, release, return, free, drop, wobble, lava (`level`, `dur`, `frm`), jump (`to`: [x, z]), npcjump, soup, taste, drink, spoon, boil.

## Checks
`tools/validate_story.py`, `tools/storyboard.py stories/x.json --at 1,3,5,...` (stills in about 15 s), `tools/produce.sh`, `tools/review.py`.

## Picture rules
- **No text in the picture**: no title cards, name tags, speech bubbles, badges or progress bar. The narrator introduces everybody by name, so say who somebody is.
  `"titles": true` in a story brings them back. `tools/captions.py stories/x.json` makes a second file `output/<id>_words.mp4` with the spoken words (about 1 minute, no 3D render).
- Stories with a `concept` render in real 1080x1920 with the film look (`scene3d/post.js`): soft contact shadows, blurred background in close shots, glow. About 10 minutes per episode.
