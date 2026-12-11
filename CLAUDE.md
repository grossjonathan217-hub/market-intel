# Hinweise für Claude

- Offene Punkte stehen in `assistant/OFFEN.md`. Fragt der Nutzer „Was ist noch zu tun?“, diese Datei lesen und die Punkte nennen; Erledigtes dort abhaken, Neues ergänzen.
- Antworten auf Deutsch, einfach und Schritt für Schritt.
- App-Version steht in `assistant/app/web/sw.js` (`CACHE = "ypa-v1.00"`). Bei jeder Änderung an der App-Oberfläche um 0.01 erhöhen: v1.00 → v1.01 → … → v1.99 → v2.00. Prüf-Befehl für den Server: `grep -o 'ypa-v[0-9.]*' /srv/app/web/sw.js`.
