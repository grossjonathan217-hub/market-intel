# Startnachricht für den Kollegen (zum Einfügen in eine neue Claude-Sitzung)

Enthält keine Zugangsdaten und keine persönlichen Daten. Der Besitzer kopiert den Block unten und fügt ihn
als **erste Nachricht** in eine neue Claude-Code-Sitzung auf dem Konto des Kollegen ein (Repo `market-intel`
vorher in der Sitzung auswählen). Jede neue Sitzung beginnt mit derselben Nachricht – dann ist immer der neueste Stand da.

```
Du arbeitest zusammen mit dem Besitzer und mir (Kollege) an der App YPA im Repo market-intel (Ordner assistant/).
Wir sind zu zweit, jeder mit eigenem Claude-Konto. Mach bitte genau Folgendes, bevor du irgendetwas änderst:

1. Hole den neuesten Stand: git fetch origin und wechsle auf den Branch claude/busy-feynman-xxgifi (git pull).
   Gibt dir die Sitzung einen anderen Arbeits-Branch vor, arbeite dort, aber starte ihn vom neuesten
   claude/busy-feynman-xxgifi und sag mir am Ende, wie er eingemischt wird.
2. Lies vollständig: .github/copilot-instructions.md (gemeinsame Regeln und „Aktueller Stand“ oben), CLAUDE.md,
   assistant/log/AENDERUNGEN.md (oben) und assistant/log/VERZEICHNIS.md. Danach assistant/OFFEN.md (Abschnitt „In Arbeit“:
   dort nichts anfassen, was schon jemand bearbeitet).
3. Halte dich an diese Regeln in .github/copilot-instructions.md, ohne Ausnahme: Antworten auf Deutsch, einfach und
   Schritt für Schritt; bei Design erst Entwurf mit Bildern zeigen; Tests müssen grün sein; Abschluss mit
   python dev/fertig.py; keine persönlichen Daten, keine Server-Adresse, keine Passwörter im Repo.
4. Nutze immer die Werkzeuge in assistant/dev/ (start.py, lies.py, wo.py, test.py, server.py, shot.js, design.py,
   fertig.py, hoch.py) statt normaler Befehle. Fehlt ein Werkzeug, bau ein sparsames neues.
5. Vor jedem Hochladen erneut git pull. Nie push --force. Nie fremde Änderungen überschreiben.
6. Server aktualisieren, Zahlungen, E-Mails senden und Zugangsdaten bleiben beim Besitzer – nicht selbst tun.

Bestätige kurz auf Deutsch: aktuelle Version, Zahl der Tests und was zuletzt geändert wurde. Dann warte auf meine Aufgabe.
```

## Einmalig einzurichten (macht der Besitzer)
1. Kollege braucht ein eigenes GitHub-Konto.
2. GitHub → Repo **market-intel** → Settings → Collaborators → **Add people** → Benutzername des Kollegen, Rolle **Write**.
3. Kollege nimmt die Einladung per E-Mail oder unter github.com/notifications an.
4. Kollege: Claude Code (claude.ai/code) → GitHub verbinden → Repo **market-intel** auswählen → neue Sitzung → Startnachricht einfügen.
