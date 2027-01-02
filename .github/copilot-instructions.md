# Anleitung für KI-Helfer (GitHub Copilot und Claude)

Diese Datei ist die **gemeinsame Arbeitsanleitung** für alle KI-Helfer an diesem Projekt.
Claude liest zusätzlich `CLAUDE.md`, Copilot liest diese Datei. Beide arbeiten **parallel** am selben Code –
deshalb gelten hier dieselben Regeln. Ändert sich eine Regel, hier **und** in `CLAUDE.md` anpassen.

<!-- STAND:START – wird von assistant/dev/stand.py automatisch geschrieben, nicht von Hand ändern -->
## Aktueller Stand (automatisch)
- App-Version: **v2.72** (`assistant/app/web/sw.js`)
- Tests: 468 grün
- Arbeits-Branch (läuft auf dem Server): `claude/busy-feynman-xxgifi`
- Letzte Änderungen (neueste zuerst):
  - 02.01.2027 – v2.72 Nur noch ein Pro
  - 02.01.2027 – v2.71 Neue Symbole überall + alles sofort da
  - 02.01.2027 – v2.70 Tarif-Auswahl nach der Anmeldung
  - 02.01.2027 – v2.69 Spenden-Knopf führt wieder zur Spendenseite
  - 02.01.2027 – v2.68 Standort aktualisiert sich selbst
- Ganze Liste: `assistant/log/AENDERUNGEN.md` · Offene Punkte: `assistant/OFFEN.md`
<!-- STAND:END -->

## 1. Mit wem du arbeitest
- Der Nutzer ist **kein Programmierer** und arbeitet vom iPhone/iPad. **Immer auf Deutsch**, einfach, kurz, Schritt für Schritt.
- Fachbegriffe vermeiden oder in einem halben Satz erklären. Am Ende kurz sagen: was ist neu, was muss der Nutzer tun.
- Er beschreibt Wünsche oft in einem langen Satz mit mehreren Punkten: **jeden Punkt** umsetzen und in der Antwort nummeriert abhaken.

## 2. Das Projekt
- **YPA** („Your Personal Assistant“): eine Web-App (PWA) für iPhone, Server in Python (FastAPI) mit Docker.
- Alles liegt im Ordner `assistant/`. Der Ordner `src/` und die Dateien im Hauptordner gehören zu einem älteren Projekt – nicht anfassen.
- Überblick, wo was liegt: `assistant/log/VERZEICHNIS.md`. Wichtigste Dateien:
  - `assistant/app/web/index.html` – die **ganze** Oberfläche in einer Datei (sehr groß, nicht ganz lesen, sondern suchen).
  - `assistant/app/web/sw.js` – App-Version (`CACHE = "ypa-v2.72"`).
  - `assistant/app/webapp.py` – alle Endpunkte `/app/api/...` (in `create_app`, Hilfsfunktion `ctx(request)` → `(uid, svc, assistant)`).
  - `assistant/app/tools.py` – Werkzeuge der KI (`t_<name>`), `assistant/app/tenants.py` – Konten und Funktionen pro Konto.
- Konten: Admin (Besitzer) und Nutzer („Gäste“) mit Stufen Kostenlos / Pro / Premium. Jedes Konto hat einen eigenen verschlüsselten Speicher (`svc.store`).

- **Newsletter führen:** Nach größeren Updates (für Nutzer sichtbare Neuerungen) einen Entwurf `assistant/app/newsletter/JJJJ-MM-thema.md` anlegen: 1. Zeile `Betreff: …`, 2. Zeile `Vorschau: …`, dann kurzer Text auf Deutsch (Du-Form, `{name}` = Vorname, `{adresse}` = App-Adresse – die Domain nie selbst ins Repo schreiben), Zeile `[Knopf: YPA öffnen]`. Keine Mail-Adressen, keine persönlichen Daten. Verschicken tut nur der Besitzer (Admin → Newsletter).

## 3. Zu Beginn jeder Aufgabe
1. `cd assistant && python dev/start.py` – holt den neuesten Stand, zeigt Branch (voraus/hinter), Version, Tests,
   letzte Änderungen und „In Arbeit“ in wenigen Zeilen und installiert fehlende Test-Pakete.
2. Nur bei Bedarf mehr lesen, und dann abschnittsweise: `python dev/lies.py log/VERZEICHNIS.md`.
3. Fragt der Nutzer „Was ist noch zu tun?“: `assistant/OFFEN.md` lesen und die Punkte nennen.

## 4. Werkzeuge (in `assistant/`, immer zuerst nutzen – spart Zeit)
- **Arbeitsweise bei großen Aufgaben: erst Werkzeuge, dann Arbeit.** Bevor eine Aufgabe angefangen wird, die viele Token kosten würde (viele Dateien lesen, viel suchen, lange Ausgaben, Schritte, die sich wiederholen), zuerst überlegen, welche Schritte teuer sind, und dafür zuerst ein sparsames Werkzeug in `assistant/dev/` bauen oder ein bestehendes erweitern (kurze Ausgabe, Test, hier eintragen). Erst dann die Aufgabe mit den Werkzeugen erledigen. Dem Nutzer kurz sagen, welches Werkzeug gebaut wurde.
- **Grundregel: Werkzeuge statt normaler Befehle.** Für alles, was öfter vorkommt, ein sparsames Werkzeug in `assistant/dev/`
  nutzen – und wenn es keins gibt, **eins bauen** (kurze Ausgabe, mit Test in `tests/test_dev_tools.py`, hier und in
  `CLAUDE.md` eintragen). Normale Befehle (`cat`, `grep`, `git …`) nur, wenn kein Werkzeug passt.
- `python dev/start.py [--tests]` Sitzungsbeginn in einem Schritt (siehe 3.).
- `python dev/lies.py <datei>` nur Überschriften/Funktionen mit Zeilennummern · `<datei> "<Abschnitt>"` nur dieser Abschnitt ·
  `<datei> 120-160` bzw. `120 +40` nur diese Zeilen – statt ganze Dateien zu lesen.
- `python dev/hoch.py "Commit-Nachricht"` sicher hochladen: prüft auf persönliche Daten (IP, E-Mail, Zugangsdaten),
  Tests, Commit, mischt den neuesten Stand ein, Push ohne `--force` (nie auf `main`);
  `--einbauen` lädt zusätzlich in den Arbeits-Branch `claude/busy-feynman-xxgifi` (dann hat ihn auch der Besitzer).
- `python dev/wo.py <muster>` Fundstellen · `python dev/wo.py -s <name>` nur diese Funktion · `python dev/wo.py -e [muster]` API-Endpunkte · `python dev/wo.py -k [muster]` Grenzen/Einstellwerte.
- `python dev/test.py` passende Tests (`alle` = alle) · voll: `python -m pytest -q`.
- `python dev/server.py &` Test-App mit Beispieldaten auf `http://127.0.0.1:8765/app/` (Konten: owner, guest = Premium-Schüler, free, pro),
  dann `node dev/shot.js owner|guest "<JS>" <name> [dark]` → Screenshot + JS-Fehler (Bilder in `dev/shots/`, nicht ins Repo).
- `python dev/design.py pruef [seiten] --beide` findet Darstellungsfehler (hell + dunkel; auch durchsichtige Kopfleiste, Lücke über der Leiste, Überlappungen, Kästen ohne Abstand, An/Aus ohne Schalter, Zahl nicht mittig, leerer Platz (Reihe/Raster nicht voll, große Lücken); `SHOT_W=375` = schmales iPhone) – **nach jeder Design-Änderung**.
- `python dev/design.py gliederung <seite|"<JS>"> [--wer guest]` zeigt den Aufbau einer Seite als kurze Gliederung (Abschnitte, ▸ zu / ▾ offen) statt Bild – für Reihenfolge und Unterordnung.
- `python dev/fertig.py "Titel" "Punkt" … [--ui] [--tests N]` – Version erhöhen, Protokoll-Eintrag und Stand in dieser Datei in einem Schritt.
- `python dev/kapazitaet.py [--sek N]` Wie viele Leute die App gleichzeitig nutzen können: liest Plätze, Schlange und Tageslimits aus dem Code (ohne Start, ohne KI).
- `python dev/erreichbar.py <start> ziel…` Kommt man von einer Seite zu einer Funktion? (Weg oder „NICHT erreichbar“; `~text` = Code mit diesem Text) · `-v name` wer ruft das auf · `-z zeile` in welcher Funktion. Seiten: Einrichtung (Gast) = `renderGuestSetup,aboutBar,loadMyLinks`, Profil = `renderMore`, Heute = `renderToday`.
  - `python dev/premium_rest.py` Findet sichtbare Texte mit dem alten Tarif-Modell („Premium“, „Pro & Pro“). Es gibt nur **Kostenlos** und **Pro** (intern heißt Pro im Code weiter `premium`), ein Schild `<span class="pill tf-pro">Pro</span>`, immer App-Blau.
  - `python dev/tarife.py` Was darf welcher Tarif (kostenlos/Pro/Premium) in welchem Modul (Schüler/Beruf/Privat)? Tabelle aus der echten Server-Logik · `python dev/tarife.py app [wort]` = alle Stellen in der App, die nach Tarif sperren oder „Premium“ zeigen.
  - `python dev/zurueck.py [guest|owner|free|pro] [muster | heute|einrichtung|cockpit|profil|listen]` Prüft alle Zurück-Pfeile: öffnet jede Seite/jedes Blatt (bzw. alles, was man auf einem Tab antippen kann), tippt auf ‹ und meldet nur, was nicht zugeht oder verdeckt ist. Startet den Test-Server selbst.
  - `python dev/tempo.py [guest|owner|free|pro] [seite …] [--kalender 1.5] [--netz 120]` Wie schnell sind die Seiten da? Misst in Millisekunden bis zum echten Inhalt, mit langsamem Netz und langsamer iCloud (startet den Test-Server selbst). Regel: neue Seiten laden über `api()`; Adressen in `FAST_LS`/`FAST_MEM` (index.html) zeigen sofort den letzten Stand – wer auf ein Ergebnis wartet, nimmt `{net: 1}`.
  - `python dev/farben.py [alle|hellblau] [datei] [-z]` Farben im Code nach Farbton (z. B. alles Apple-Hellblau finden) · `python dev/design.py symbole [seiten] [--beide]` = alle Symbole prüfen (Emoji statt Linien-Symbol, zu klein, zu dünn, zu blass) · `python dev/design.py knoepfe [seiten]` Knöpfe nach Aussehen gruppiert + hellblaue Stellen als Text – für einheitliches Design.
  - `python dev/entwurf.py <datei.html> [--pro-tafel N] [--liste]` Entwürfe ohne Test-Server: statische Mockups mit `<section class="screen" data-name="…">` (390×844) → Tafeln in `dev/shots/` (`_klein.png` zum Ansehen). Entwürfe liegen in `dev/entwuerfe/` (nicht im Repo, Symbole: `icons.js`). `python dev/entwurf.py vergleich a.html b.html c.html` = je Seite eine Tafel mit A, B, C nebeneinander (`dev/shots/vergleich_NN.png`). `python dev/entwurf.py auswahl dev/entwuerfe/auswahl.txt` = bestätigte Seiten aus verschiedenen Entwürfen zusammen (Zeile: `datei.html N Name`); `--css gemeinsam.css` = dieselben Stile (z. B. einheitliche Kopfleiste) in jede Seite.

## 5. So wird gearbeitet
- **Design/Aussehen:** erst ein Entwurf, den der Nutzer sieht, dann einbauen.
  - Bei Copilot ist der **Pull Request der Entwurf**: Screenshots (hell und dunkel, Handy-Größe 390×844) in die PR-Beschreibung,
    kurz auf Deutsch erklären. Der Nutzer führt den PR zusammen = „einbauen“.
  - Bei Claude: Entwurf auf lokalem Zweig, Bilder im Chat, nach „Ja“ hochladen.
- **Fehlerbehebungen und klare Aufträge** („bau ein“, „ändere“, „man soll jetzt …“) dürfen direkt umgesetzt werden.
- Gewohnte Symbole beibehalten. Farben der Stufen (Kostenlos/Pro/Premium) nicht ändern, wenn nicht ausdrücklich gewünscht. Zoomen bleibt gesperrt.
- Jede Änderung an `index.html` oder `sw.js` → Version um 0.01 erhöhen (`fertig.py --ui`): v1.91 → v1.92 → … → v1.99 → v2.00.
- Neue Funktionen bekommen Tests in `assistant/tests/`. Vor dem Abschluss: `python -m pytest -q` muss grün sein.
- Server schonen: Zwischenspeichern, keine unnötigen Abrufe. Die KI auf dem Server darf **nie** selbst neuen Code schreiben oder ausführen.

## 6. Abschluss jeder Aufgabe
1. `cd assistant && python dev/fertig.py "Kurzer Titel" "Punkt 1" "Punkt 2" [--ui] --tests <Zahl grüner Tests>`
   (schreibt Version, `log/AENDERUNGEN.md` und den Block „Aktueller Stand“ oben in dieser Datei).
2. Erledigtes in `assistant/OFFEN.md` abhaken, Neues ergänzen.
3. Hochladen mit `python dev/hoch.py "Verständliche deutsche Nachricht"`. **Kein** KI-Modellname in Commits oder Code.
4. **Ziel-Branch ist `claude/busy-feynman-xxgifi`** (nicht `main`!). Copilot: PR mit Basis `claude/busy-feynman-xxgifi`.
   Vorher den neuesten Stand dieses Branches einmischen; bei Konflikten in `sw.js`/`AENDERUNGEN.md`: neueste Version nehmen und
   `fertig.py` erneut ausführen, damit die Version nicht doppelt vergeben wird.
5. Dem Nutzer am Ende sagen: Version, was neu ist, und dass er den Server aktualisieren soll (Befehl siehe unten).

## 7. Server aktualisieren (Befehl für den Nutzer)
Der Nutzer kennt die Server-Adresse – sie steht **nie** im Repo. Im Chat mit Platzhalter nennen, er setzt sie selbst ein:
```
ssh -i ssh.key ubuntu@<SERVER> "cd ~/market-intel/assistant && git pull && (nohup sh -c 'sudo docker compose up -d --build && sudo docker image prune -f && sudo docker builder prune -f --keep-storage 1GB' > build.log 2>&1 &)"
```
Version prüfen (soll die neue Version zeigen):
```
ssh -i ssh.key ubuntu@<SERVER> "cd ~/market-intel/assistant && sudo docker compose exec -T assistant grep -o 'ypa-v[0-9.]*' /srv/app/web/sw.js"
```

## 8. Datenschutz und Sicherheit (sehr wichtig – das Repo ist öffentlich)
- **Keine persönlichen Daten** in Code, Commits, Logs, `OFFEN.md` oder dieser Datei: keine Namen, E-Mails, Wohnorte, Geburtsdaten,
  Server-Adressen/Domains, Links mit Codes, Spenden-Links. In Beispielen neutrale Orte („Musterstadt“) verwenden.
- Nie nach Passwörtern, Schlüsseln oder Tokens fragen und sie nie in Code oder Chat schreiben. Zugangsdaten trägt der Nutzer nur
  in die Admin-Felder der App oder im Server-Skript ein. Inhalte von `vault.key`, `ssh.key` oder Sicherungen nie anzeigen.
- Der Admin darf keine Dienste von Nutzern mit deren Passwörtern einrichten.
- Nichts bezahlen, abschließen oder E-Mails verschicken lassen ohne ausdrückliches OK des Nutzers (Verträge nur mit Eltern).
- Keine Nachbauten bekannter Spiele, kein Auslesen fremder Rezeptseiten, keine Stimmen-Kopien.
- Neue Datenflüsse (z. B. Standort, neuer Dienst) → Datenschutztext in `assistant/app/legal.py` ergänzen.

## 9. Parallel arbeiten (Claude + Copilot)
- Beide arbeiten auf demselben Branch `claude/busy-feynman-xxgifi`. Immer zuerst `git pull`, nie fremde Commits überschreiben,
  nie `push --force`.
- Der Block „Aktueller Stand“ oben wird nach jeder Aufgabe von `fertig.py` aktualisiert; zusätzlich prüft die GitHub-Aktion
  `stand.yml` bei jedem Push, ob er stimmt, und korrigiert ihn sonst selbst.
- Wenn du an einer großen Sache arbeitest, kurz in `assistant/OFFEN.md` unter „In Arbeit“ eintragen, damit der andere Helfer
  nicht dieselbe Stelle ändert; danach wieder austragen.

## 10. Zwei Personen, zwei Konten
- Am Projekt arbeiten der **Besitzer** und ein **Kollege**, jeder mit eigenem Claude- bzw. Copilot-Konto (manchmal am selben Gerät).
  Beide haben Schreibrechte im Repo. Sie sind gleichberechtigt beim Bauen von Funktionen und Fehlerbehebungen.
- Nur der **Besitzer** entscheidet über: Server aktualisieren, Zugangsdaten und Schlüssel, Zahlungen und Abos, E-Mails senden,
  Rechtstexte und Löschen von Konten oder Daten. Der Kollege bekommt dafür nie Zugangsdaten; Helfer fragen im Zweifel nach.
- **Neue Sitzung = immer zuerst** `git pull`, dann diese Datei, `CLAUDE.md`, `assistant/log/AENDERUNGEN.md` lesen.
  Chat-Verläufe wandern nicht zwischen Konten; alles Wichtige steht im Repo (Protokoll, `OFFEN.md`, dieser Stand).
- Die Startnachricht für neue Sitzungen steht in `assistant/docs/KOLLEGE-START.md`.
