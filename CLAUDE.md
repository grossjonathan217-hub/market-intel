# Hinweise für Claude

- **Parallel mit GitHub Copilot:** Gemeinsame Regeln stehen in `.github/copilot-instructions.md` (Copilot liest nur diese). Regeln dort und hier gleich halten. Vor jeder Aufgabe `git pull` – Copilot kann inzwischen etwas geändert haben (seine PRs gehen auf denselben Branch). Den Block „Aktueller Stand“ dort schreibt `dev/fertig.py` (bzw. `dev/stand.py`) automatisch; zusätzlich korrigiert ihn die Aktion `.github/workflows/stand.yml` nach jedem Push.

- Zu Beginn jeder Sitzung zuerst `assistant/log/AENDERUNGEN.md` und `assistant/log/VERZEICHNIS.md` lesen statt Git-Verlauf und viele Dateien. Am Ende der Sitzung dort einen kurzen Eintrag ergänzen (keine persönlichen Daten).
- Offene Punkte stehen in `assistant/OFFEN.md`. Fragt der Nutzer „Was ist noch zu tun?“, diese Datei lesen und die Punkte nennen; Erledigtes dort abhaken, Neues ergänzen.
- Antworten auf Deutsch, einfach und Schritt für Schritt.
- App-Version steht in `assistant/app/web/sw.js` (`CACHE = "ypa-v1.00"`). Bei jeder Änderung an der App-Oberfläche um 0.01 erhöhen: v1.00 → v1.01 → … → v1.99 → v2.00. Prüf-Befehl für den Server: `grep -o 'ypa-v[0-9.]*' /srv/app/web/sw.js`.
- Update-Befehl für den Nutzer (Server-Adresse nur im Chat nennen, nie ins Repo): `cd ~/market-intel/assistant && git pull && (nohup sh -c 'sudo docker compose up -d --build && sudo docker image prune -f && sudo docker builder prune -f --keep-storage 1GB' > build.log 2>&1 &)` – löscht nach jedem Update das vorherige Abbild und hält den Bau-Zwischenspeicher unter 1 GB.
- Werkzeuge zum Token-Sparen (in `assistant/dev/`, immer zuerst nutzen):
  - `python dev/wo.py <muster>` Fundstellen · `python dev/wo.py -s <name>` nur diese Funktion zeigen · `python dev/wo.py -e [muster]` API-Endpunkte – statt große Dateien (`index.html`, `webapp.py`) zu lesen.
  - `python dev/test.py` nur passende Tests, kurze Ausgabe (`alle` = alle, `lists ai` = bestimmte).
  - `python dev/server.py &` Test-App mit Beispieldaten, dann `node dev/shot.js owner|guest "<JS>" <name> [dark]` → Screenshot + JS-Fehler (Bilder in `dev/shots/`, nicht im Repo).
  - `python dev/design.py <seiten…> [--css datei] [--klasse a,b] [--vergleich] [--beide|--dark] [--nur-klein]` Design ausprobieren: startet Test-Server selbst, Tafel mit Seiten (heute, chat, listen, einrichtung, profil, liste, personen, bearbeiten, planung, admin; `heute:400` = gescrollt). Zum Ansehen immer `_klein.png` lesen (spart Token). `python dev/design.py stil "<selektor>" <seite>` = Stile als Text statt Bild. `python dev/design.py pruef [seiten] [--beide]` = Darstellungsfehler automatisch finden (Streifen oben, zu breit, abgeschnitten, kleine Tippflächen, unter Leiste versteckt, Kontrast) mit Lösung – nach jeder Design-Änderung laufen lassen. Test-CSS in `dev/design.css` (nicht im Repo).
  - `python dev/fertig.py "Titel" "Punkt" … [--ui] [--tests N]` Version erhöhen + Protokoll-Eintrag in einem Schritt.
