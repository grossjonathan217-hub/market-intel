# ypa-Werbevideos

Feste Regeln des Nutzers (z. B. für ElevenLabs: nichts verbrauchen, bevor alles freigegeben ist) stehen in `CLAUDE.md`.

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

## Film (3D-iPhones, echte App, Kurzvideos – eine Einstellung ohne Schnitte)

Beispiel: `projekte/test6` (rund eine Minute, erklärt die App; `test5` = kurze Fassung). Alles Bewegliche steht in **einer** Datei, `regie.py` (Zeiten `T`, Handy-Wege `_c`, abhebende Elemente `HEBEN`, Karten `KARTEN`, Licht, Geräusche `TON`).
**Die Stimme gibt den Takt vor:** erst den Text aufnehmen (`stimme/zeilen.json`, ein Absatz = eine Aufnahme, `|` = hier darf eine Extra-Pause hinein), dann rechnet `regie.py` jede Bewegung aus den gesprochenen Wörtern aus: `W("p2", "Donnerstag")` ist die Sekunde, in der das Wort fällt. Längere Pausen, damit man sich etwas ansehen kann, stehen in der Liste `W = Sprechzeit(…)`; `python regie.py` zeigt den Zeitplan und schreibt `build/zeiten.json` für die App-Aufnahme.
Für ein neues Video: Ordner kopieren, `stimme/zeilen.json` (was gesagt wird), `app_film.mjs` (was die App zeigt) und `regie.py` (was wann passiert) ändern. Reihenfolge: Stimme (`sprecher_el.py` = ElevenLabs, Regeln in `CLAUDE.md`; oder gratis `stimme.py`) → `regie.py` → `app_film.mjs` → `regie_pruefen.py` → `komp.py … blatt` → `mach.py … bilder` → `schnitt` → `pruefen` → `synchron.py` (ist jedes gesprochene Wort da und zur richtigen Zeit?).
Gedankenblasen (weiche 3D-Wolken mit Text und zwei Kügelchen, ploppen auf, schweben und werden in den Chat gesogen): Texte in `bilder/blasen.json`, `node tools/blasen.mjs <projekt>` (Sekunden), in `regie.py` `KARTEN.update(gedanken([(name, x, z, y, neigung), …], auf, rein))` und in `karte()` die Zeile `if "blase" in k: return gedanke(k, t)`; acht fertige Formen liegen in `tools/blasen/`, neue macht `tools/film/blasen.py` (Blender, ≈35 s je Form).

Haftzettel mit Handschrift: `bilder/zettel.json` + `node tools/zettel.mjs <projekt>`, in `KARTEN` mit `zettel=…`. Eine Seite aus einem Icon oder einer Mitteilung aufgehen lassen: Übergang `"oeffnen:<szene>/<element>"`.
Damit alles nahtlos bleibt: Zeichnet die App etwas schlagartig neu (z. B. nach dem Abhaken), in `app_film.mjs` den alten Inhalt als Kopie ausblenden und die Höhe fließen lassen (Beispiel: `WECHSEL` in `test6`, Szene `lernen`); `pruefen` meldet solche Stellen unter „Schnitte/Sprünge“. Listenzeilen ohne eigene runde Ecken bekommen beim Abheben `r: 16`. Abhebende Elemente in `app_film.mjs` mit `live: [von, bis]` aufnehmen und in `LEBENDIG` eintragen (sie lösen sich dann ohne Doppelbild aus dem laufenden Bild); Dinge, die ins Set kommen oder es verlassen, bekommen in `schattenkraft` einen weichen Schatten.
Nach einer Änderung nur die betroffenen Sekunden neu rechnen: `mach.py <projekt> neu <von> <bis>`, dann `bilder`. `pruefen` meldet auch kurze Blitzer (Helligkeitssprünge, die keine Bewegung sind).
Auslieferung: zwei Fassungen (`schnitt` = ohne, `schnitt text` = mit Sprechertext im Bild) und der Text als Word-Dokument (`sprechertext.py`).
Endkarte: `SCHRIFT` (Text über dem Bild), `STIMME` (Sprachaufnahme mit Startzeit), `daemmerung` (blaues Abendlicht, damit die Schrift gut lesbar ist).
```
bash   tools/einrichten.sh [ordner] [app|stimme]             # neue Sitzung startklar machen: Python-Umgebung, wahlweise echte App (Port 8766) oder Sprecher
python tools/film/mach.py <projekt> holen                    # Bildmaterial aus <projekt>/vorrat/ auspacken (danach reichen bilder + schnitt); "sichern" legt es dort ab. Gleiches Set wie ein anderes Projekt: VORRAT_VON = "../test5" in regie.py, dann wird nichts doppelt gespeichert
python tools/film/mach.py <projekt> zurueck                  # neue Sitzung, kleine Änderung: Einzelbilder aus dem fertigen MP4 zurückholen, dann nur "neu <von> <bis>" + "bilder" für die geänderten Sekunden statt 40 min alles
<app-venv>/bin/python tools/app_server.py <app>/assistant 2027-01-12T07:12 8766     # echte App von Hand starten, Demo-Konto „Mia“ (macht sonst einrichten.sh … app)
YPA_APP=<app> node tools/app_film.mjs <projekt> [szene …]    # App live filmen, Bild für Bild      -> build/app/   (--probe = nur jedes 15. Bild zum Ansehen, --sicher = langsamer, ohne fehlende Kacheln, --teil=6.2-7.1 = nur diese Sekunden der Szene neu)
python tools/app_pruefen.py <projekt>                        # Aufnahmen auf fehlende Kacheln prüfen
python tools/film/clips.py text|bild|video|dekod <projekt>   # Fotos -> echte Kurzvideos (lokal)     -> build/clips/
python tools/film/lebendig.py <projekt> <clip> [von] [bis]    # Bewegung des Clips auf das scharfe Originalfoto übertragen (Fotoqualität) -> build/clips/<clip>_foto/
python tools/film/platten.py <projekt> 128 648               # Set-Bilder (Blender, einmal je Set)   -> build/film/platten/
python tools/film/regie_pruefen.py <projekt>                 # Ruckler, Standbilder und beim Seitenwechsel noch abgehobene Elemente rechnerisch finden, 5 s, ohne Rendern
python tools/film/komp.py <projekt> t 6.7 aus.jpg            # ein Standbild      (KLEIN=.5 davor = schnelle Vorschau)
python tools/film/komp.py <projekt> blatt 3,3.1,3.2          # Kontaktbogen       -> build/film/blatt.jpg
python tools/film/mach.py <projekt> bilder                   # alle Bilder rechnen (setzt nach Abbruch fort; "neu <von> <bis>" verwirft einen Zeitraum); "bilder 0 73.2 4" = mit 4 Prozessen, etwa 1 s je Bild
python tools/stimme.py <projekt> [zeile …] [n=4]             # Sprecher: <projekt>/stimme/zeilen.json -> <projekt>/stimme/<zeile>.wav (Stimmen: stimme/README.md)
python tools/stimmen.py guthaben | suchen m young friendly | vorstellen <projekt>/stimme/auswahl.json <ziel>   # ElevenLabs-Stimmen ohne Verbrauch finden und vorstellen (numerierte MP3s + ein Video); erzeugt nie etwas
python tools/sprecher_el.py zeigen <projekt>                 # ElevenLabs, kostenlos: genauer Text, Zeichenzahl, Guthaben („aufnehmen … go=<zeichen>“ kostet und braucht das „Go“ des Nutzers)
python tools/sprecher_el.py schneiden <projekt> [p1:2 …]     # kostenlos, beliebig oft: aus dem gesicherten Original die Dateien stimme/<zeile>.wav + .json machen; welche Fassung je Absatz: "fassung" in stimme/elevenlabs.json
python tools/film/schrift.py <projekt> 29 aus.jpg            # Endkarte als Standbild ansehen
python tools/film/mach.py <projekt> schnitt && python tools/film/mach.py <projekt> pruefen   # Ton + MP4 -> ausgabe/<name>.mp4 ("schnitt ohne" = ohne Schrift); Tonspuren einzeln in ausgabe/<name>_spuren/
python tools/film/untertitel.py <projekt> liste|blatt        # mitlaufender Sprechertext: Seiten, Zeiten, Höhe ansehen (Text und Zeiten kommen aus der Aufnahme)
python tools/film/mach.py <projekt> schnitt text             # zweite Fassung mit Sprechertext im Bild (ca. 5 min) -> ausgabe/<name>_mit_text.mp4
python tools/film/sprechertext.py <projekt>                  # Sprechertext als Word-Dokument mit Startzeiten -> ausgabe/<name>_sprechertext.docx
python tools/film/mach.py <projekt> ton [SCHLUSS]            # nur neue Stimme/Geräusche: tauscht den Ton im fertigen Video in ca. 10 s, ohne neu zu rechnen; mit SCHLUSS: zweite Fassung nur mit dem Schlusssatz; mit OHNE_STIMME: nur Geräusche (für eigene Musik oder eigene Stimme), ca. 30 s -> ausgabe/<name>_ohne_stimme.mp4 und <name>_mit_text_ohne_stimme.mp4
```
| Datei | Zweck |
|---|---|
| `tools/film/gl.py`, `netze.npz` | eigener 3D-Renderer für iPhone und Logo-Kachel (Metall, Glas, Spiegelungen; ohne Grafikkarte) |
| `tools/film/iphone.py`, `netz.py` | iPhone-Modell (Blender); `netz.py` schreibt `netze.npz`, nur nach Modelländerung nötig |
| `tools/film/set.py`, `platten.py`, `<projekt>/set.json` | festes Set: Nische, Wand, Sonne von morgens bis abends |
| `tools/film/komp.py` | setzt alles zusammen: Schatten, Palmenlicht, Schärfentiefe, Bewegungsunschärfe, iOS-Übergänge, Farbe |
| `tools/film/clips.py`, `lebendig.py`, `<projekt>/clips.json` | Foto → kurzes Video (lokales Modell); `lebendig.py` nimmt daraus nur die Bewegung, die Pixel kommen vom Foto (`neu` = Augen/Mund, `gesicht`, `nur_farbe`) |
| `tools/film/klang.py` | dezente Geräusche und Umgebung, bildgenau aus `TON`/`AMB`, komplett hier erzeugt (lizenzfrei); mischt `STIMME` studioartig dazu und gleicht leise und laute Sätze behutsam an (`AUSGLEICH`) |
| `tools/film/schrift.py` | Endkarten-Schrift (Inter), weich eingeblendet |
| `tools/film/untertitel.py` | Sprechertext im Bild für stummes Ansehen: Milchglas-Fläche, Wörter leuchten beim Sprechen auf, weicht hervorgehobenen Karten von selbst aus und bleibt über dem Bereich, den TikTok/Instagram verdecken; Ausnahmen in `regie.py`: `UNTERTITEL`, `SCHREIBWEISE` |
| `tools/film/sprechertext.py` | Word-Dokument mit dem Sprechertext; Überschriften in `regie.py`: `KAPITEL` |
| `tools/stimmen.py`, `stimme/auswahl.json` | ElevenLabs-Stimmen vorstellen, nur kostenlose Leseabfragen; die Liste enthält Kennung, Name und Art der vorgestellten Stimmen |
| `tools/sprecher_el.py`, `stimme/elevenlabs.json` | Aufnahme bei ElevenLabs mit Sparschutz: `zeigen` (kostenlos: Text mit Regieanweisungen, Zeichenzahl), `aufnehmen … go=<zeichen>` (kostet, nur nach Freigabe, sichert das Original sofort, verweigert Wiederholungen), `schneiden` (kostenlos: Sprachdateien mit Wortzeiten für den Film) |
| `tools/stimme.py`, `stimme/` | Sprecher mit Selbstkontrolle (VoxCPM2 / Higgs TTS 2); Standard `mensch` (echte, gespendete Stimme als Vorlage) und `mensch_froh` (Schluss); misst selbst, wie natürlich eine Aufnahme ist |

## Kurz-Spots (15–20 s, je ein Thema)

Beispiele: `projekte/nacht` (zwei Worte, das Licht im Bild geht aus), `preis` (Preisschild klappt im Zeitraffer um), `klausur` (Bücherstapel fällt ins Regal und hebt wieder ab), `abos` (goldene 3D-Zahl). Gleiche Technik wie beim langen Film, aber alles, was sich wiederholt, steckt in einem Baukasten – ein neuer Spot ist fünf kleine Dateien:

| Datei im Projekt | Inhalt |
|---|---|
| `stimme/zeilen.json` | Sprechertext (`p1` Einstieg, `p2`/`p3` Mitte, `p9` = „Dein Assistent von YPA! … Jetzt im App Store!“) |
| `regie.py` | `from spot import *`; nur noch Zeiten `T`, Handy-Fahrt, Bildschirme `SCHIRM`, abhebende Elemente `HEBEN`, Licht `stimmung(…)`; am Ende `globals().update(bau(globals()))` |
| `app_film.mjs` | was die echte App zeigt, zusammengesetzt aus `tools/app_szenen.mjs` (`chat`, `sperrbild`, `zuhause`) |
| `set.json` | Farbe der Wand, Nische, Gegenstände (`tools/film/requisiten.py`: Hängelampe, Podest, Kopfhörer, Regalbrett, fallende Bücher) |
| `bilder/` | nur wenn der Spot eigene Karten braucht (Preisschild) |

```
python tools/sprechzeit_schaetzen.py <projekt>               # kostenlos: Sprechzeiten schätzen (Katjas Tempo), damit das Video ohne Aufnahme entsteht; überschreibt nie eine echte Aufnahme
python <projekt>/regie.py                                    # Ablauf ansehen, Zeiten für die App-Aufnahme schreiben
<bpy-python> tools/film/platten.py <projekt> 24 540 probe    # Vorschau des Sets in etwa 15 Sekunden (dahinter wahlweise eine Sekunde: Stand der bewegten Dinge); erst wenn sie überzeugt, ohne „probe“ richtig rechnen (96 810, 10–30 min)
YPA_APP=<app> node tools/app_film.mjs <projekt> --sicher     # App filmen; dann app_pruefen.py, regie_pruefen.py, komp.py … blatt, mach.py … bilder, schnitt, schnitt text, pruefen, untertitel.py … pruefen (wie oben)
python tools/film/sprechertext.py <projekt> <projekt> … aus.docx   # Sprechertexte mehrerer Spots in einem Word-Dokument
python tools/film/mach.py <projekt> folge                    # nur bei bewegten Gegenständen (klausur): welche Platten der Film zeigt; danach rechnet <bpy-python> tools/film/platten.py <projekt> 16 810 folge nur diese (130 Bilder, etwa 45 min; sie liegen nicht im Git)
python tools/film/mach.py <projekt> ansicht                  # 12 Bilder des fertigen Videos auf einem Blatt -> <projekt>/ansicht.jpg (liegt für jeden Spot im Git: zuerst dort nachsehen, wie er aussieht)
python tools/film/mach.py <projekt> sichern set              # nur die Set-Bilder ins Git legen (4–30 MB je Spot); App-Aufnahmen und Einzelbilder entstehen nach der Sprachaufnahme ohnehin neu
```
Solange die Sprechzeiten geschätzt sind, enthält das Video keine Stimme (nur Geräusche). Nach der Freigabe: `sprecher_el.py aufnehmen` + `schneiden`, dann `regie.py` → App filmen → Bilder rechnen; an den Dateien selbst ändert sich nichts.

Was der Baukasten kann (Muster in den vier Spots): `licht(t)` = freies Licht (Lampe an/aus, Mond, Sonnenaufgang, Zeitraffer über Tage), `fokus(t, nah)` = Schärfe wandert zwischen Gegenstand und Handy, `folge(t)` = bewegte Gegenstände aus Blender mit echter Bewegungsunschärfe (`"folge"` in `set.json`), `dinge(t)` = 3D-Zahlen in Echtzeit (`netze_ziffern.npz`, neu formen mit `ziffern.py`), `haengt(…)` = Karte am Faden, die pendelt und umklappt, `SCHLUSS_HOCH`/`SCHLUSS_FARBE`/`FUSSNOTE` = Schrift am Ende, `KANTEN` = saubere Umrisse scharfer Gegenstände, `"glanz": 1` in `set.json` = helle Lichtflächen nur im Spiegelbild, damit Goldfolie und Metall aufblitzen, wenn sich etwas bewegt. Verschwindet ein Gegenstand (`folge(t)` = (Bild, Anteil)), dann nur in dem Zeitfenster, in dem ihn das Handy ganz verdeckt.
Funktionen, die es nur in Pro/Premium gibt, bekommen eine `FUSSNOTE`.
Damit die weißen Zeilen am Ende lesbar sind, dimmt die letzte Stufe von `stimmung(…)` ab `T["home"]` das Licht; `pruefen` misst den Kontrast jeder Zeile und meldet „ZU SCHWACH“. Ragt eine Textfläche noch über etwas, das dahinter hochkommt: `UNTERTITEL = dict(…, halten={"p2.5": 0})` lässt sie gleich nach dem letzten Wort verschwinden.

Einrichtung: `tools/einrichten.sh`. Nur für neue Kurzvideos bzw. ein neues Set zusätzlich: `clips.py`: `torch diffusers transformers` und Modell FastWan2.2-TI2V-5B (Apache-2.0, ca. 24 GB, von Hugging Face,
Ordner in `WAN`), braucht ca. 11 GB RAM – dabei nichts anderes Großes laufen lassen (gilt auch für `stimme.py`); `platten.py`/`netz.py`: Python-Paket `bpy`.
