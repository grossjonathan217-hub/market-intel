# Stimmen für die ypa-Videos
Alles hier läuft lokal und kostenlos. Werkzeug: `tools/stimme.py` (spricht jede Zeile mehrfach ein, hört sie ab, kürzt zu lange Pausen, schneidet sauber, behält die beste).

| Name | Klang | Modell | Vorlage |
|---|---|---|---|
| **`motiviert`** | Stimme von `mann`, aber mit Schwung und klarer Betonung – **Standard für neue Videos** | VoxCPM2 | `mann_referenz.wav` + Regieanweisung |
| `mann` | tiefer, ruhiger Mann | Higgs TTS 2 | `mann_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `frau` | warme, ruhige Frauenstimme, atmet hörbar | Higgs TTS 2 | `frau_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `lebhaft` | junger Mann, lebhaft | Higgs TTS 2 | `final_referenz.wav` (künstlich entworfen mit VoxCPM2) |

- **Urteil des Nutzers:** `mann` hat die gute Stimme, wirkt aber unmotiviert; `lebhaft` ist motiviert, hat aber die schlechtere Stimme. Daraus entstand `motiviert`. Frühere Kritik, die weiter gilt: nicht schreien, nicht eintönig, nicht wie ein Computer.
- **Was „motiviert“ messbar heißt** (`stimme.py` prüft das): Tonumfang 11–19 Halbtöne (`mann` 9, `lebhaft` 14), Grundton höchstens 4 Halbtöne über der Vorlage (sonst klingt es überdreht), Klangähnlichkeit zur Vorlage ab etwa 0,93.
- VoxCPM2 schwankt von Versuch zu Versuch stark: lieber `n=8` und die Übersicht `build/stimme/<zeile>.jpg` ansehen. Lange Texte in Sätze oder Absätze aufteilen, kurze Zeilen gelingen am besten.
- In `test5` spricht `motiviert`; fertige Fassungen mit den anderen Stimmen liegen daneben (`projekte/test5/stimme/ende_mann.wav`, `ende_frau.wav`, `ende_lebhaft.wav`): in `regie.py` bei `STIMME` eintragen, dann `mach.py … schnitt`.
- Es wird keine echte Person nachgemacht. `mensch_referenz.wav` (Thorsten-Voice, CC0, Person hat zugestimmt) ist nur noch als Vergleich da: verhaspelt sich mit Higgs öfter.
- **Aussprache:** „YPA“ im Sprechtext als `Why P. A.` schreiben (vom Nutzer bestätigt). Englische Wörter normal schreiben.
- **Benennung:** Die App heißt im Sprechtext „Assistent“, YPA ist die Marke dahinter.
- Was gut klingt: gesprochene Sprache („ich schreib ihm einfach …“), kurze Sätze, Ausrufezeichen nur an der Stelle, die zünden soll.

## Lizenzen
- **VoxCPM2** (Apache-2.0): kostenlos, auch für Werbung, ohne Nutzergrenze.
- **Higgs TTS 2** (Boson AI, „Boson Higgs Audio 2 Community License“ + Meta Llama 3): kostenlos, auch für Werbung, solange ypa unter 100.000 aktiven Nutzern pro Jahr liegt; darüber eine Lizenz bei Boson AI anfragen. Die Ausgaben dürfen nicht zum Trainieren anderer Sprachmodelle benutzt werden. Voller Text: `LICENSE` im Modellordner. Gilt vorsichtshalber auch für `motiviert`, weil die Vorlage aus Higgs stammt.
- **WavLM** (Microsoft) vergleicht beim Aussuchen nur, ob die Stimme gleich geblieben ist; es steckt nicht im Ergebnis.

## Ältere Dateien
`referenz.wav`, `finale_stimme_hoerprobe.mp3`, `test3_…`, `test4_…`, `test5_stimme_mensch.mp3`: Hörproben früherer Runden (`tools/sprecher.py`).
