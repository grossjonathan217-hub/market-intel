# Stimmen für die ypa-Videos
Alles hier läuft lokal und kostenlos. Werkzeug: `tools/stimme.py` (spricht jede Zeile mehrfach ein, hört sie ab, kürzt zu lange Pausen, schneidet sauber, behält die beste).

| Name | Klang | Modell | Vorlage |
|---|---|---|---|
| **`freundlich`** | Stimme von `mann`, herzlich, einladend, lebendig – **Standard für Anfang und Mitte** | VoxCPM2 | `mann_referenz.wav` + Regieanweisung |
| **`power`** | dieselbe Stimme, begeistert – **Standard für den Schlusssatz** | VoxCPM2 | `mann_referenz.wav` + Regieanweisung + Anlauf-Satz |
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
| jetziger Schluss (`ende.wav`) | noch offen | 192 Hz | 17 | 3,3 | 8 |
| jetziger Anfang / Mitte / Abend | noch offen | 132 / 143 / 130 Hz | 15 / 11 / 12 | 3,5 / 3,6 / 3,4 | 12 / 10 / 11 |

Güte = Microsoft DNSMOS (1–5), Klarheit = Abstand Stimmton zu Rauschen; beides misst `tools/stimme.py` bei jedem Versuch mit. **Nichts unter Güte 3,2 (Schluss) bzw. 3,35 (ruhige Zeilen) ausliefern.**

- **Qualität kommt aus drei Dingen:** genug Rechenschritte (12 → 30 Schritte: Güte 2,9 → 3,2 bei derselben Aufnahme; Standard jetzt 26), lockere Führung (`cfg` 1,7 statt 2) und sanftes Mischen (`klang.py` regelt über ganze Silben; die alte, schnelle Verdichtung hat die Stimme aufgeraut). **Kein Hall auf der Stimme** (`RAUM` in `regie.py` bleibt 0): Er kostet 0,2 Güte und macht sie fern.
- **Betonung nachregeln statt neu würfeln:** `stimme.py` holt jede Aufnahme von selbst in den Zielbereich der Stimme (`umfang` = Tonumfang in Halbtönen, `ton` = Halbtöne über der Vorlage). Von Hand geht es je Zeile in `zeilen.json`: `melodie` (0,9 = ruhiger, 1,15 = lebendiger) und `hoeher` (Halbtöne). Mehr als ±25 % bzw. ±2 hört man.
- **Tonfall am Satzende ansehen:** Geht die grüne Linie in `build/stimme/<zeile>.jpg` am Schluss nach oben, klingt der Satz wie eine Frage; solche Aufnahmen nicht nehmen.
- **Der wichtigste Hebel für Stimmung ist der Text davor:** Der Anlauf-Satz („Ey, das ist so gut, das musst du unbedingt ausprobieren!“) bringt das Modell in Stimmung und wird danach weggeschnitten. Dazu eine Anweisung mit Gefühl („neugierig, voller Interesse, als würde er einem Freund seine neueste Entdeckung zeigen“) statt „laut“ oder „extrem“.
- **Zu viel ist es** bei Stimmkraft über 0 dB oder Grundton über etwa 200 Hz: dann wird die Stimme rau oder schreit.
- VoxCPM2 schwankt von Versuch zu Versuch stark: lieber `n=6…8` und die Übersicht `build/stimme/<zeile>.jpg` ansehen. Am besten gelingen Absätze aus zwei bis vier kurzen Sätzen; mit `|` im Text werden sie danach auf die Bilder verteilt.
- Fertige Schluss-Fassungen mit anderen Stimmen liegen in `projekte/test5/stimme/` (`ende_motiviert.wav`, `ende_mann.wav`, `ende_frau.wav`, `ende_lebhaft.wav`): in `regie.py` `SCHLUSS = [(T["logo"] + .85, "stimme/ende_frau.wav", {})]` setzen, dann `mach.py … ton`.
- Es wird keine echte Person nachgemacht. `mensch_referenz.wav` (Thorsten-Voice, CC0, Person hat zugestimmt) ist nur noch als Vergleich da: verhaspelt sich mit Higgs öfter.
- **Aussprache:** „YPA“ im Sprechtext als `Why P. A.` schreiben (vom Nutzer bestätigt). Englische Wörter normal schreiben.
- **Benennung:** Die App heißt im Sprechtext „Assistent“, YPA ist die Marke dahinter.
- Was gut klingt: gesprochene Sprache („ich schreib ihm einfach …“), kurze Sätze, Ausrufezeichen nur an der Stelle, die zünden soll.

## Lizenzen
- **VoxCPM2** (Apache-2.0): kostenlos, auch für Werbung, ohne Nutzergrenze.
- **Higgs TTS 2** (Boson AI, „Boson Higgs Audio 2 Community License“ + Meta Llama 3): kostenlos, auch für Werbung, solange ypa unter 100.000 aktiven Nutzern pro Jahr liegt; darüber eine Lizenz bei Boson AI anfragen. Die Ausgaben dürfen nicht zum Trainieren anderer Sprachmodelle benutzt werden. Voller Text: `LICENSE` im Modellordner. Gilt vorsichtshalber auch für `freundlich`, `power` und `motiviert`, weil die Vorlage aus Higgs stammt.
- **WavLM** (vergleicht, ob die Stimme gleich geblieben ist) und **DNSMOS** (bewertet die Hörqualität, MIT-Lizenz), beide von Microsoft, helfen nur beim Aussuchen; sie stecken nicht im Ergebnis.

## Ältere Dateien
`referenz.wav`, `finale_stimme_hoerprobe.mp3`, `test3_…`, `test4_…`, `test5_stimme_mensch.mp3`: Hörproben früherer Runden (`tools/sprecher.py`).
