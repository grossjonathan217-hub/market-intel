# Stimmen für die ypa-Videos
Alles hier läuft lokal und kostenlos. Werkzeug: `tools/stimme.py` (spricht jede Zeile mehrfach ein, hört sie ab, kürzt zu lange Pausen, schneidet sauber, behält die beste).

| Name | Klang | Modell | Vorlage |
|---|---|---|---|
| **`mensch`** | echter Mensch als Vorlage, warm, locker erzählt – **Standard** | VoxCPM2 | `thorsten_natur.wav` (Thorsten-Voice, gespendete Stimme) + Regieanweisung |
| **`mensch_froh`** | derselbe Mensch, lächelnd, begeistert – **Standard für den Schlusssatz** | VoxCPM2 | `thorsten_froh.wav` + Regieanweisung + Anlauf-Satz |
| `freundlich` | Stimme von `mann`, herzlich, einladend (dem Nutzer „immer noch etwas nach Computer“) | VoxCPM2 | `mann_referenz.wav` + Regieanweisung |
| `power` | dieselbe Stimme, begeistert | VoxCPM2 | `mann_referenz.wav` + Regieanweisung + Anlauf-Satz |
| `motiviert` | dieselbe Stimme, freundlich motiviert (dem Nutzer zu energielos) | VoxCPM2 | `mann_referenz.wav` + Regieanweisung |
| `mann` | tiefer, ruhiger Mann | Higgs TTS 2 | `mann_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `frau` | warme, ruhige Frauenstimme, atmet hörbar | Higgs TTS 2 | `frau_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `lebhaft` | junger Mann, lebhaft | Higgs TTS 2 | `final_referenz.wav` (künstlich entworfen mit VoxCPM2) |

## Was der Nutzer will (gelernt aus seinem Urteil)
**Ein Bogen über das ganze Video: am Anfang einladend, nett, freundlich – zum Schluss begeistert, aber nicht zu krass betont. Und immer saubere Qualität.**

| Aufnahme | sein Urteil | Grundton | Umfang | Güte | Klarheit |
|---|---|---|---|---|---|
| `mann` | „gute Stimme, aber unmotiviert“ | 125 Hz | 9 Halbtöne | 3,5 | 9 dB |
| `motiviert` | „noch viel zu energielos, da fehlt Power und Interesse“ | 149 Hz | 15 | 3,3 | 8 |
| `test4_stimme_emotional` | „als würde ich angeschrien werden“ (stark verdichtet, jedes Wort gleich laut) | 137 Hz | 20 | – | – |
| erster `power`-Schluss | „das braucht man am Ende, aber etwas weniger, und die Qualität ist schlecht“ | 210 Hz | 22 | **2,8** | **6** |
| test5-Fassung (`freundlich` + `power`) | „hört sich immer noch etwas nach Computer an“ | 130–190 Hz | 11–17 | 3,3–3,6 | 8–12 |
| test6 (`mensch`, `mensch_froh`) | noch offen | siehe Ausgabe von `stimme.py` | | 3,2 | 12 |

Güte = Microsoft DNSMOS (1–5), Klarheit = Abstand Stimmton zu Rauschen.

- **Warum es nach Computer klang (gemessen an 160 Aufnahmen eines echten Menschen):** Ein Mensch betont etwa 1,5-mal je Sekunde deutlich, die alte Stimme nur 0,5-mal; und ein Mensch hat kleine Unregelmäßigkeiten (Shimmer 12 %, Jitter 3 %), die alte Stimme war zu glatt. `stimme.py` misst das jetzt als **`natur`** (0 = Mensch, ab 2 Computer; alte Stimme 3–6, neue um 1). **Nichts über 2 ausliefern.**
- **Nicht auf höchste Güte jagen:** Der echte Mensch selbst erreicht nur Güte 3,2. Wer 3,5 und mehr aussucht, bekommt die glatte Computerstimme. Unter 3,0 klingt es aber wirklich schlecht.
- **Den ganzen Absatz am Stück sprechen lassen** und das Bild an die Stimme anpassen, nie umgekehrt (`Sprechzeit` in `regie.py`): Nur so entstehen echte Satzmelodie und Atempausen. Künstliche Atmer nie einbauen.
- **Keine nachträgliche Verformung** (`formen`, `melodie`, `hoeher`) bei `mensch`: Sie glättet genau das weg, was menschlich klingt.
- **Qualität kommt aus drei Dingen:** genug Rechenschritte (Standard 26–30; erst mit 14 aussuchen, dann dieselbe Nummer mit 30 neu rechnen: der Anfang bleibt gleich, danach kann sie abweichen – beide abhören, die bessere nehmen), lockere Führung (`cfg` 1,7–1,8 statt 2) und sanftes Mischen (`klang.py` regelt über ganze Silben). **Kein Hall auf der Stimme** (`RAUM` in `regie.py` bleibt 0): Er kostet 0,2 Güte und macht sie fern.
- **Betonung nachregeln (nur künstliche Stimmen wie `freundlich`):** `stimme.py` holt jede Aufnahme von selbst in den Zielbereich der Stimme (`umfang` = Tonumfang in Halbtönen, `ton` = Halbtöne über der Vorlage). Von Hand geht es je Zeile in `zeilen.json`: `melodie` (0,9 = ruhiger, 1,15 = lebendiger) und `hoeher` (Halbtöne). Mehr als ±25 % bzw. ±2 hört man.
- **Tonfall am Satzende ansehen:** Geht die grüne Linie in `build/stimme/<zeile>.jpg` am Schluss nach oben, klingt der Satz wie eine Frage; solche Aufnahmen nicht nehmen.
- **Der wichtigste Hebel für Stimmung ist der Text davor:** Der Anlauf-Satz („Ey, das ist so gut, das musst du unbedingt ausprobieren!“) bringt das Modell in Stimmung und wird danach weggeschnitten. Dazu eine Anweisung mit Gefühl („neugierig, voller Interesse, als würde er einem Freund seine neueste Entdeckung zeigen“) statt „laut“ oder „extrem“.
- **Zu viel ist es** bei Stimmkraft über 0 dB oder Grundton über etwa 200 Hz: dann wird die Stimme rau oder schreit.
- VoxCPM2 schwankt von Versuch zu Versuch stark: `n=4…8` schnelle Entwürfe, die Übersicht `build/stimme/<zeile>.jpg` ansehen; der beste wird von selbst noch einmal in voller Qualität gerechnet, die bessere Fassung bleibt. Gelingt in zwei Versuchen je eine andere Hälfte: `stimme.py <projekt> mische <zeile> 1:1-2 2:3-8` setzt die besten Stücke zusammen (wie im Tonstudio). Am besten gelingen Absätze aus zwei bis vier kurzen Sätzen; mit `|` im Text werden sie danach auf die Bilder verteilt.
- Fertige Schluss-Fassungen mit anderen Stimmen liegen in `projekte/test5/stimme/` (`ende_motiviert.wav`, `ende_mann.wav`, `ende_frau.wav`, `ende_lebhaft.wav`): in `regie.py` `SCHLUSS = [(T["logo"] + .85, "stimme/ende_frau.wav", {})]` setzen, dann `mach.py … ton`.
- **Echte Menschen nur mit ausdrücklicher Zustimmung als Vorlage.** Thorsten Müller hat seine Stimme genau dafür gespendet (CC0, `thorsten_LIZENZ.txt`). Nie fremde Aufnahmen nehmen. `mensch_referenz.wav` (`mensch_higgs`) ist die ältere Aufnahme von ihm und nur noch zum Vergleich da.
- **Aussprache:** „YPA“ im Sprechtext als `Why P. A.` schreiben (vom Nutzer bestätigt). Englische Wörter normal schreiben.
- **Benennung:** Die App heißt im Sprechtext „Assistent“, YPA ist die Marke dahinter.
- Was gut klingt: gesprochene Sprache („ich schreib ihm einfach …“), kurze Sätze, Ausrufezeichen nur an der Stelle, die zünden soll.

## Lizenzen
- **`mensch` und `mensch_froh`** = VoxCPM2 (Apache-2.0) + Thorsten-Voice (CC0): kostenlos, auch für Werbung, **ohne Nutzergrenze**.
- **Higgs TTS 2** (Boson AI, „Boson Higgs Audio 2 Community License“ + Meta Llama 3): kostenlos, auch für Werbung, solange ypa unter 100.000 aktiven Nutzern pro Jahr liegt; darüber eine Lizenz bei Boson AI anfragen. Die Ausgaben dürfen nicht zum Trainieren anderer Sprachmodelle benutzt werden. Voller Text: `LICENSE` im Modellordner. Gilt vorsichtshalber auch für `freundlich`, `power` und `motiviert`, weil die Vorlage aus Higgs stammt.
- **WavLM** (vergleicht, ob die Stimme gleich geblieben ist) und **DNSMOS** (bewertet die Hörqualität, MIT-Lizenz), beide von Microsoft, helfen nur beim Aussuchen; sie stecken nicht im Ergebnis.

## Ältere Dateien
`referenz.wav`, `finale_stimme_hoerprobe.mp3`, `test3_…`, `test4_…`, `test5_stimme_mensch.mp3`: Hörproben früherer Runden (`tools/sprecher.py`).
