# Stimmen für die ypa-Videos
Alles hier läuft lokal und kostenlos. Werkzeug: `tools/stimme.py` (spricht jede Zeile mehrfach ein, hört sie ab, kürzt zu lange Pausen, schneidet sauber, behält die beste).

| Name | Klang | Modell | Vorlage |
|---|---|---|---|
| **`power`** | Stimme von `mann`, richtig begeistert und neugierig – **Standard für neue Videos** | VoxCPM2 | `mann_referenz.wav` + Regieanweisung + Anlauf-Satz |
| `motiviert` | dieselbe Stimme, freundlich motiviert (dem Nutzer zu energielos) | VoxCPM2 | `mann_referenz.wav` + Regieanweisung |
| `mann` | tiefer, ruhiger Mann | Higgs TTS 2 | `mann_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `frau` | warme, ruhige Frauenstimme, atmet hörbar | Higgs TTS 2 | `frau_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `lebhaft` | junger Mann, lebhaft | Higgs TTS 2 | `final_referenz.wav` (künstlich entworfen mit VoxCPM2) |

## Was der Nutzer will (gelernt aus seinem Urteil)
| Aufnahme | sein Urteil | Grundton | Umfang | Stimmkraft |
|---|---|---|---|---|
| `test3_ruhige_stimme` | „viel zu energielos“ | 124 Hz | 15 Halbtöne | -9 dB |
| `test4_stimme_emotional` | „als würde ich angeschrien werden“ (stark verdichtet, jedes Wort gleich laut) | 137 Hz | 20 | -5 |
| `mann` | „gute Stimme, aber unmotiviert“ | 125 Hz | 9 | -8 |
| `motiviert` | „noch viel zu energielos, da fehlt Power und Interesse“ | 149 Hz | 15 | -3 |
| `power` | Urteil steht noch aus | 210–225 Hz | 21 | -6 |

- **Der wichtigste Hebel ist der Text davor:** Der Anlauf-Satz („Ey, das ist so gut, das musst du unbedingt ausprobieren!“) bringt das Modell in Stimmung und wird danach weggeschnitten. Dazu eine Anweisung mit Gefühl („neugierig, voller Interesse, als würde er einem Freund seine neueste Entdeckung zeigen“) statt „laut“ oder „extrem“.
- **Zu viel ist es** bei Stimmkraft über 0 dB oder Grundton über etwa 250 Hz (Anweisungen wie „laut“, „gehypt“, „Sportmoderator“, oder gar keine Vorlage): dann schreit die Stimme. Und beim Mischen die Lautstärke-Unterschiede leben lassen (`druck` in `klang.py`).
- VoxCPM2 schwankt von Versuch zu Versuch stark: lieber `n=8` und die Übersicht `build/stimme/<zeile>.jpg` ansehen. Lange Texte in Sätze oder Absätze aufteilen, kurze Zeilen gelingen am besten.
- In `test5` spricht `power`; fertige Fassungen mit den anderen Stimmen liegen daneben (`projekte/test5/stimme/ende_motiviert.wav`, `ende_mann.wav`, `ende_frau.wav`, `ende_lebhaft.wav`): über `ende.wav` kopieren, dann `mach.py … ton`.
- Es wird keine echte Person nachgemacht. `mensch_referenz.wav` (Thorsten-Voice, CC0, Person hat zugestimmt) ist nur noch als Vergleich da: verhaspelt sich mit Higgs öfter.
- **Aussprache:** „YPA“ im Sprechtext als `Why P. A.` schreiben (vom Nutzer bestätigt). Englische Wörter normal schreiben.
- **Benennung:** Die App heißt im Sprechtext „Assistent“, YPA ist die Marke dahinter.
- Was gut klingt: gesprochene Sprache („ich schreib ihm einfach …“), kurze Sätze, Ausrufezeichen nur an der Stelle, die zünden soll.

## Lizenzen
- **VoxCPM2** (Apache-2.0): kostenlos, auch für Werbung, ohne Nutzergrenze.
- **Higgs TTS 2** (Boson AI, „Boson Higgs Audio 2 Community License“ + Meta Llama 3): kostenlos, auch für Werbung, solange ypa unter 100.000 aktiven Nutzern pro Jahr liegt; darüber eine Lizenz bei Boson AI anfragen. Die Ausgaben dürfen nicht zum Trainieren anderer Sprachmodelle benutzt werden. Voller Text: `LICENSE` im Modellordner. Gilt vorsichtshalber auch für `power` und `motiviert`, weil die Vorlage aus Higgs stammt.
- **WavLM** (Microsoft) vergleicht beim Aussuchen nur, ob die Stimme gleich geblieben ist; es steckt nicht im Ergebnis.

## Ältere Dateien
`referenz.wav`, `finale_stimme_hoerprobe.mp3`, `test3_…`, `test4_…`, `test5_stimme_mensch.mp3`: Hörproben früherer Runden (`tools/sprecher.py`).
