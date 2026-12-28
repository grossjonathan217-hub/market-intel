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
- Kostenlos sind nur Leseabfragen, z. B. `GET /v1/voices`, `/v1/shared-voices`, `/v1/models`, `/v1/user/subscription` und das Laden der `preview_url`.
- Guthaben kostet jede Erzeugung (`POST` auf text-to-speech, text-to-dialogue, text-to-voice, speech-to-speech, sound-generation, music …).
- Der Schlüssel liegt als Network secret für `api.elevenlabs.io` in der Umgebung (Header `xi-api-key`, wird automatisch eingesetzt). Nie in Dateien, Befehle oder den Chat schreiben.
- Jede bezahlte Aufnahme sofort als Original sichern, damit sie nie zweimal bezahlt werden muss.
