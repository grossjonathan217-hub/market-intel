# Regeln für die Arbeit an den ypa-Werbevideos

Aufbau, Werkzeuge und Ablauf stehen in `README.md`. Mit dem Nutzer kurz und in einfachem Deutsch sprechen.

## ElevenLabs – feste Regeln des Nutzers

1. **Kein Verbrauch vor der Freigabe.** Guthaben kostet nur der finale Versuch: erst wenn Stimme, Text, Aussprache und Betonung fertig besprochen sind und der Nutzer das Erzeugen ausdrücklich freigegeben hat. Genau eine Erzeugung je Freigabe; vor jedem weiteren Versuch neu fragen. Vorher die Zeichenzahl nennen.
2. **Stimmen immer zuerst ohne Verbrauch vorstellen.** Nur die fertigen, kostenlosen Hörproben von ElevenLabs schicken (`preview_url`), nie eigene Proben erzeugen – auch keine kurzen Tests.
3. **Englische Wörter englisch aussprechen**, auch YPA („why pee ay“, nicht „üpsilon pe a“).

Technik dazu:
- `tools/stimmen.py` (Guthaben, Suche, Vorstellung mit Nummern) macht nur kostenlose Abfragen und erzeugt nie etwas.
- `tools/sprecher_el.py zeigen <projekt>` (kostenlos) zeigt den genauen Text und die Zeichenzahl. `… aufnehmen <projekt> go=<zeichen>` ist der einzige Weg, Guthaben auszugeben: nur nach dem ausdrücklichen „Go“, nie wiederholen, nie daran vorbei.
- Gewählte Stimme (28.12.): Katja, Einstellungen in `projekte/test6/stimme/elevenlabs.json`. Bezahlte Aufnahme für test6: 28.12., ganzer Text doppelt, 2.154 Zeichen = 862 Credits (etwa 0,4 je Zeichen). In `regie.py` ihren Klang nicht umfärben, nur die S-Laute zähmen: `W.liste(laut=3., druck=.3, farbe=0., zisch=7.)` ergibt rund −16 LUFS.
- Kurz-Spots `nacht`, `preis`, `klausur`, `abos`: Texte und Einstellungen liegen bereit, aber es gibt noch keine Aufnahme (Zeiten geschätzt, Videos ohne Stimme). Erst nach dem „Go“ aufnehmen, eine Aufnahme je Spot; zusammen 2.266 Zeichen, etwa 906 Credits (ganzer Text doppelt).
- Steht das Guthaben niedriger als erwartet, zeigt `GET /v1/history` (kostenlos), wann erzeugt wurde. Am 28.12. liefen Erzeugungen, die nicht aus diesem Projekt kamen: 19:00–19:09 UTC neun (2.013 Credits), 20:34–20:36 UTC 25 kurze (987), 21:01 UTC 15 kurze (432); im Verlauf stehen dazu weder Text noch Stimme. Weitere 1.106 Credits fehlen, ohne im Verlauf aufzutauchen (742 zwischen 19:30 und 20:45 UTC, 364 bis 21:11 UTC). Fremd zusammen 4.538, Stand 21:59 UTC: 34.600 frei. Dem Nutzer gemeldet.
- Kostenlos sind nur Leseabfragen, z. B. `GET /v1/voices`, `/v1/shared-voices`, `/v1/models`, `/v1/user/subscription` und das Laden der `preview_url`.
- Guthaben kostet jede Erzeugung (`POST` auf text-to-speech, text-to-dialogue, text-to-voice, speech-to-speech, sound-generation, music …).
- Der Schlüssel liegt als Network secret für `api.elevenlabs.io` in der Umgebung (Header `xi-api-key`, wird automatisch eingesetzt). Nie in Dateien, Befehle oder den Chat schreiben.
- Jede bezahlte Aufnahme sofort als Original sichern, damit sie nie zweimal bezahlt werden muss.
