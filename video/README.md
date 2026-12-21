# ypa-Werbevideos

Ein Befehl pro Video:
```
python3 video/tools/baue.py video/projekte/<name>            # alles
python3 video/tools/baue.py video/projekte/<name> --nur-blatt # nur Kontaktbogen (build/blatt.jpg) zur Kontrolle
python3 video/tools/baue.py video/projekte/<name> --ohne-stimme  # Stimme unverändert, nur neu rendern
```
Ergebnis: `video/ausgabe/<name>.mp4` (1080x1920, 30 fps, -14 LUFS).

| Datei | Zweck |
|---|---|
| `projekte/<name>/skript.json` | Sprechtext je Zeile (`id`, `text`, `pause`), Musik (`bpm`, `musik_lautstaerke`) |
| `projekte/<name>/szene.html` | Animation als `window.frame(t)`, Zeiten über `S.st('b')` / `S.en('b')` |
| `projekte/<name>/bilder/` | echte App-Bilder (`tools/aufnahme.mjs`, Test-Server `assistant/dev/server.py`) |
| `tools/sprecher.py` | fester Sprecher (Qwen3-TTS, Vorlage `stimme/referenz.wav`), „YPA“ → „Why Pe Eh“, Wortzeiten per Whisper |
| `tools/render.mjs` | Chromium rendert Bild für Bild |
| `tools/musik.py` | lizenzfreie Musik, hier erzeugt |
| `tools/stage.js/.css` | gemeinsamer Look: Sterne, iPhone, Untertitel, Mitteilungen, Chips |

Einrichtung (einmalig je Umgebung): Python-Umgebungen mit `qwen-tts faster-whisper "av<16"` (YPA_QVENV) und
`numpy soundfile` (YPA_VENV); Netz: Umgebung „market-intel Video“ (Hugging Face erlaubt).
