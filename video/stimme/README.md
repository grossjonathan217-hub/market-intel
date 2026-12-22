# Stimmen für die ypa-Videos
Alles hier läuft lokal und kostenlos. Werkzeug: `tools/stimme.py` (spricht jede Zeile mehrfach ein, hört sie ab, schneidet sauber, behält die natürlichste).

| Name | Klang | Vorlage |
|---|---|---|
| `lebhaft` | junger Mann, Lieblingsstimme des Nutzers | `final_referenz.wav` (künstlich entworfen mit VoxCPM2, Probe „vx_22_lebhaft“) |
| `frau` | warme, ruhige Frauenstimme, atmet hörbar | `frau_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |
| `mann` | tiefer, ruhiger Mann | `mann_referenz.wav` (künstlich entworfen mit Higgs TTS 2) |

- In `test5` spricht `mann`; fertige Fassungen mit den anderen Stimmen liegen daneben (`projekte/test5/stimme/ende_frau.wav`, `ende_lebhaft.wav`): in `regie.py` bei `STIMME` eintragen, dann `mach.py … schnitt`.
- Die Hauptstimme für künftige Videos wählt der Nutzer aus Hörprobe 1 (`mann`), 2 (`frau`), 3 (`lebhaft`) – Antwort steht noch aus.
- Es wird keine echte Person nachgemacht. `mensch_referenz.wav` (Thorsten-Voice, CC0, Person hat zugestimmt) ist nur noch als Vergleich da: verhaspelt sich mit Higgs öfter.
- **Aussprache:** „YPA“ im Sprechtext als `Why P. A.` schreiben (vom Nutzer bestätigt). Englische Wörter normal schreiben.
- **Benennung:** Die App heißt im Sprechtext „Assistent“, YPA ist die Marke dahinter.
- Was gut klingt: gesprochene Sprache („ich schreib ihm einfach …“), kurze Sätze, Punkt statt Ausrufezeichen.

## Lizenzen
- **Higgs TTS 2** (Boson AI, „Boson Higgs Audio 2 Community License“ + Meta Llama 3): kostenlos, auch für Werbung, solange ypa unter 100.000 aktiven Nutzern pro Jahr liegt; darüber eine Lizenz bei Boson AI anfragen. Die Ausgaben dürfen nicht zum Trainieren anderer Sprachmodelle benutzt werden. Voller Text: `LICENSE` im Modellordner.
- **VoxCPM2** (Apache-2.0): ohne Nutzergrenze kostenlos; Ausweichmöglichkeit, klingt bei kurzen Sätzen etwas künstlicher.

## Ältere Dateien
`referenz.wav`, `finale_stimme_hoerprobe.mp3`, `test3_…`, `test4_…`, `test5_stimme_mensch.mp3`: Hörproben früherer Runden (`tools/sprecher.py`).
