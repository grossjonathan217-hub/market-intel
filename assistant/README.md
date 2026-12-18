# Persönlicher Assistent (Telegram oder WhatsApp)

Ein Assistent, mit dem du per WhatsApp schreibst. Er läuft rund um die Uhr auf einem kostenlosen
Oracle-Cloud-Server und nutzt Google Gemini, um deine Nachrichten zu verstehen.

## Was er kann

| Funktion | Wie |
|---|---|
| Fragen beantworten | einfach schreiben |
| Termine eintragen, z. B. *„Am 20.12. schreibe ich eine Mathe-Arbeit“* | landet im **iCloud-Kalender**, automatisch mit Erinnerungen **1 Woche und 2 Tage vorher** |
| Termine abfragen | *„Was steht diese Woche an?“* |
| **Jeden Morgen (06:45)** | Termine der nächsten 3 Tage, Stundenplan heute, Küchendienst-Hinweis, Anzahl offener To-dos |
| Erinnerung vor Terminen | ca. 60 Minuten vorher per WhatsApp |
| **Küchendienst Mo + Di** | 15:00 Frage „Schon erledigt?“ → **Ja**: Ruhe bis 20:00, dann Abend-Erinnerung · **Nein** (oder keine Antwort): Erinnerung alle 45 Min., bis du Ja sagst · ab 22:30 ist Ruhe |
| To-dos | *„Neues To-do: Buch zurückgeben“*, *„Welche To-dos sind offen?“*, *„To-do 3 ist erledigt“* |
| Gmail | *„Hab ich neue Mails?“*, *„Mails von der Schule diese Woche“* (nur lesen) |
| Bus/Bahn (Fahrplan der Deutschen Bahn) | *„Wann fährt der nächste Bus zum Hauptbahnhof?“*, *„Ich muss um 8 in der Schule sein“* |
| **Börsenstart New York** | jeden Handelstag zur Öffnung (15:30 Uhr deutscher Zeit, bei Zeitumstellung automatisch richtig, US-Feiertage werden übersprungen) |
| Noten | *„Trag eine 2 in Englisch ein“*, *„Wie ist mein Schnitt?“* (gewichtet) |
| Govee-Licht | **jeden Tag 08:00 aus**, *„Licht an“*, *„Mach das Licht blau“*, *„Bett-Lampe 30 %“* |
| Untis-Stundenplan | *„Was hab ich morgen?“*; im Morgen-Überblick inkl. Ausfällen |
| **GW-Tage** | wenn du laut Untis GW hast, erzählt er dir morgens die 5 wichtigsten Nachrichten (Tagesschau) |
| Nicht-stören-Modus | während der Schulzeit (laut Untis) an, sonst aus, über einen iPhone-Kurzbefehl (Anleitung unten) |

### Neu dazugekommen

| Funktion | Wie |
|---|---|
| 🎤 Sprachnachrichten | einfach eine Sprachnachricht schicken – er versteht sie wie Text |
| 🔊 Antwort als Sprachnachricht | Standard: auf Sprachnachrichten antwortet er zusätzlich per Sprache. *„Antworte immer per Sprache“*, *„Lies mir den Morgenbrief vor“*, *„Keine Sprachantworten mehr“* |
| 📸 Fotos & PDFs | Klausurplan, Elternbrief, Arbeitsblatt → Termine werden eingetragen, Inhalte erklärt, Vokabeln als Abfrage-Set gespeichert |
| 🧑 Persönlichkeit | sachlich, aber locker. *„Du heißt ab jetzt Max“* |
| ✅ To-dos mit Nachhaken | To-dos ohne Datum gelten für heute. Ab der Uhrzeit (sonst 30 Min nach dem Anlegen) erinnert er **alle 30 Min**, bis du *„erledigt“* sagst. *„Keine Zeit“* → **1 Stunde** Ruhe. Nicht während der Schule, eines Fokus-Timers und zwischen 22 und 7 Uhr |
| 🩺 `/status` | zeigt, welche Verbindungen laufen. Jeden Morgen 06:15 Selbsttest, bei Problemen schreibt er dir |
| ⏰ Erinnerungen | *„Erinnere mich in 2 Stunden …“*, *„Morgen 15 Uhr: Mama anrufen“*, *„Jeden Sonntag 18 Uhr: Tasche packen“* |
| ⚠️ Terminkonflikte | überschneidet sich ein neuer Termin mit einem anderen oder mit der Schule, sagt er es sofort |
| 🗓️ Wochenvorschau | sonntags 18:00 |
| 🌙 Abendcheck | täglich 21:00: Termine morgen, Stundenplan, Einpack-Liste, Bus, offene Hausaufgaben, Wetter |
| ⏳ Countdowns | *„Countdown bis zu meinem Geburtstag am 3.5.“*; die nächsten Ferien aus dem Kalender automatisch |
| 📚 Lernplan | bei jeder eingetragenen Arbeit: Lerneinheiten an den Tagen davor (16:00, mit Nachhaken) |
| 🧠 Abfrage-Modus | *„Frag mich Englisch Unit 3 ab“* – unsichere Karten kommen öfter dran |
| 📝 Hausaufgaben | *„Hausaufgabe Mathe S. 45 Nr. 3“* – Abgabe = nächste Mathestunde (Untis), Erinnerung am Vortag |
| 🏫 Untis-Alarm | Nachricht bei Ausfall, Vertretung, Raumänderung (heute + morgen) |
| 💡 Erklär-Modus | erklärt Aufgaben Schritt für Schritt, statt die Lösung vorzusagen |
| 🧮 Notenrechner | *„Was brauche ich in Mathe für eine 2?“* |
| 🌦️ Wetter | im Morgenbrief + Tipps (Schirm, Jacke, Glätte …), braucht `HOME_CITY` |
| 🚌 Bus-Alarm | morgens wird dein Schulbus überwacht (braucht `HOME_STOP` + `SCHOOL_STOP`): Ausfall/Verspätung → Nachricht mit Alternative |
| 🚶 Wann muss ich los? | für Termine mit Ort automatisch, sonst *„Wann muss ich los, um 15 Uhr am Bahnhof zu sein?“* |
| ⏰ Wecker | *„Ich muss morgen um 10 am Hbf sein“* → er sucht die Verbindung, zieht deine Fertigmachzeit (Standard 60 Min) ab und stellt den Wecker per iPhone-Kurzbefehl. *„Weck mich um 7“*, *„Morgen kein Wecker“*, *„Stell meinen Wecker an Schultagen automatisch“*, *„Ich brauche morgens 45 Minuten“* |
| 🛠️ Selbstverbesserung | sonntags 19 Uhr prüft er die letzte Woche (Chat, Fehler, was er nicht konnte) und schlägt bis zu 3 Verbesserungen vor. *„#4 ja“* → wird feste Regel · *„nein“* → nie wieder vorgeschlagen. Neue Funktionen sammelt er für den Entwickler: `/verbesserungen` |
| 🔄 Auto-Updates | `deploy/einrichten.sh autoupdate` → jede Nacht 4:30 neue Versionen holen, sonntags Sicherheits-Updates; danach sagt er im Chat, was neu ist |
| 🌅 Wecklicht | *„Wecklicht um 6:30“* oder *„Wecklicht automatisch 75 Min vor der ersten Stunde“* |
| 🎨 Licht-Szenen | *Lernmodus, Lesen, Chillen, Film, Party, Gute Nacht* (Gute Nacht: nach 15 Min aus) |
| 🍅 Fokus-Timer | *„Starte einen Fokus-Timer“* – 4× 25 Min mit Pausen, Lernlicht, Nicht-stören |
| 🏠 Zuhause ankommen | iPhone-Automation (Anleitung unten): Licht an + offene To-dos |
| 📈 Watchlist & Kursalarm | *„Sag Bescheid, wenn Apple unter 200 fällt“* |
| 📊 Börsenbericht | jeden Handelstag ca. 22:10: Indizes, deine Aktien, Nachrichten |
| 🎂 Geburtstage | 3 Tage vorher Geschenkideen, am Tag ein Glückwunsch-Vorschlag |
| 🔥 Gewohnheiten | *„Neue Gewohnheit: Lesen, Erinnerung 20 Uhr“*, *„Hab heute gelesen“* |
| 💪 Trainings-Tagebuch | nach jedem Training im Kalender fragt er, wie es war |
| 🗒️ Notizen | *„Notiz: …“*, *„Was hatte ich mir zu Filmen notiert?“* |
| 🛒 Einkaufs- & Wunschliste | *„Milch auf die Einkaufsliste“*, *„Kopfhörer auf die Wunschliste, Preisalarm bei 80 €“* |

Schreib **„hilfe“**, um Beispiele zu sehen.

## Kosten

| Teil | Kosten |
|---|---|
| Oracle-Cloud-Server („Always Free“) | 0 € |
| DuckDNS-Adresse + HTTPS-Zertifikat | 0 € |
| Gemini (Gratis-Kontingent) | 0 €. Hinweis: Im Gratis-Tarif darf Google die Nachrichten zur Verbesserung nutzen |
| WhatsApp: Antworten, nachdem du geschrieben hast (24-Stunden-Fenster) | 0 € |
| WhatsApp: Nachrichten, die der Bot von sich aus schickt, wenn du seit über 24 h nichts geschrieben hast | ca. 2–5 Cent pro Stück (Vorlage nötig, siehe Schritt 4) |

**Spartipp:** Einmal am Tag antworten (z. B. auf die Morgennachricht oder die Küchendienst-Frage). Dann
bleibt alles kostenlos.

---

## Einrichtung Schritt für Schritt

Zeitbedarf: ca. 1–2 Stunden. Alle Passwörter kommen am Ende in die Datei `.env` auf dem Server.

### 1. Oracle-Cloud-Server (kostenlos)

1. Auf <https://www.oracle.com/cloud/free/> ein Konto anlegen. Eine Kreditkarte wird nur zur
   Prüfung verlangt; „Always Free“-Ressourcen werden nicht berechnet. Als Region (Home Region) eine
   in Deutschland wählen, z. B. **Germany Central (Frankfurt)**.
2. **Compute → Instances → Create instance**
   - Image: **Ubuntu 24.04**
   - Shape: **VM.Standard.A1.Flex** (1 OCPU, 6 GB), falls „Out of capacity“: **VM.Standard.E2.1.Micro**
     (beide „Always Free“)
   - SSH-Schlüssel herunterladen und gut aufheben
3. Netzwerk öffnen: Instanz → Subnetz → **Security List → Add Ingress Rules**:
   Quelle `0.0.0.0/0`, TCP, Zielport **80** und noch einmal für **443**.
4. Per SSH verbinden (`ssh -i schluessel.key ubuntu@<öffentliche-IP>`) und einrichten:
   ```bash
   # Ubuntu-Images bei Oracle blockieren Ports zusätzlich per Firewall:
   sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   # Docker installieren
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker ubuntu && exit   # danach neu verbinden
   ```

### 2. Kostenlose Internet-Adresse (DuckDNS)

WhatsApp braucht eine HTTPS-Adresse. Auf <https://www.duckdns.org> anmelden, eine Subdomain anlegen
(z. B. `meinassistent.duckdns.org`) und bei **current ip** die öffentliche IP deines Oracle-Servers
eintragen. Das HTTPS-Zertifikat holt sich der Server später automatisch.

### 3. Assistent auf den Server bringen

**Einfachster Weg:** Auf dem Server diesen einen Befehl einfügen. Er richtet alles automatisch ein
(Firewall, Speicher, Docker, Assistent) und fragt nach deiner DuckDNS-Adresse:
```bash
curl -fsSL https://raw.githubusercontent.com/grossjonathan217-hub/market-intel/claude/busy-feynman-xxgifi/assistant/deploy/install.sh | bash
```
Zugangsdaten (WhatsApp, Gemini, iCloud …) trägst du danach bequem per Frage-Antwort ein:
```bash
~/market-intel/assistant/deploy/einrichten.sh
```

**Oder von Hand:**

```bash
git clone https://github.com/grossjonathan217-hub/market-intel.git
cd market-intel/assistant
cp .env.example .env
nano .env          # Werte aus den folgenden Schritten eintragen (DOMAIN=meinassistent.duckdns.org)
docker compose up -d --build
docker compose logs -f assistant   # Protokoll ansehen (Strg+C beendet nur die Anzeige)
```
Ist dein GitHub-Projekt privat, fragt `git clone` nach Benutzername und Passwort. Als Passwort dann
einen GitHub-Zugangsschlüssel verwenden (GitHub → Settings → Developer settings → Personal access tokens,
nur Leserechte für dieses Projekt).

Nach jeder Änderung an `.env`: `docker compose up -d`.
Updates holen: `git pull && docker compose up -d --build`.

### 4. Telegram (empfohlen)

Meta verlangt für WhatsApp inzwischen eine **Unternehmensverifizierung** (Firmenunterlagen),
sogar für die Testnummer. Telegram ist kostenlos, braucht keine Verifizierung und kennt keine
24-Stunden-Regel – der Assistent darf dir jederzeit schreiben.

1. Telegram installieren, Chat mit **@BotFather** öffnen, `/newbot` senden, Namen und
   Benutzernamen (muss auf `bot` enden) vergeben. BotFather schickt einen **Token**.
2. Auf dem Server: `~/market-intel/assistant/deploy/einrichten.sh telegram` → Token einfügen
   (die Eingabe bleibt unsichtbar).
3. Das Skript zeigt am Ende einen Link `https://t.me/<dein_bot>?start=<code>`. Auf dem Handy
   öffnen und **Starten** tippen. Damit ist der Bot mit dir gekoppelt und antwortet nur noch dir.

Ist `TELEGRAM_BOT_TOKEN` gesetzt, wird Telegram benutzt, sonst WhatsApp.

### 4b. WhatsApp (offizielle Meta-Schnittstelle, braucht Unternehmensverifizierung)

1. Auf <https://developers.facebook.com> → **Meine Apps → App erstellen** → Anwendungsfall
   **„Mit Kunden über WhatsApp in Kontakt treten“** (Typ *Business*).
2. **WhatsApp → API-Setup**: Meta gibt dir eine kostenlose **Testnummer**. Unter „An“ deine eigene
   Handynummer hinzufügen und mit dem Code bestätigen. Die Testnummer darf an bis zu 5 Nummern schreiben,
   für dich allein reicht das.
   - **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID`
   - Deine Nummer (z. B. `4917612345678`) → `OWNER_WHATSAPP_NUMBER`
3. **Dauerhafter Zugangsschlüssel** (der Test-Schlüssel läuft nach 24 h ab):
   <https://business.facebook.com/settings> → **Systembenutzer** → Hinzufügen (Rolle Admin) →
   **Assets zuweisen**: deine App (volle Kontrolle) → **Token generieren** mit den Berechtigungen
   `whatsapp_business_messaging` und `whatsapp_business_management`, Ablauf **nie** → `WHATSAPP_TOKEN`
4. **App-Einstellungen → Allgemein → App-Geheimcode** → `WHATSAPP_APP_SECRET`
5. **WhatsApp → Konfiguration → Webhook**:
   - Callback-URL: `https://meinassistent.duckdns.org/webhook`
   - Verifizierungstoken: dasselbe Passwort wie `WHATSAPP_VERIFY_TOKEN` (selbst ausdenken)
   - **Verifizieren und speichern** (der Server muss dafür schon laufen), danach beim Feld
     **messages** auf **Abonnieren** klicken.
6. **Vorlage für Erinnerungen** anlegen (für Nachrichten außerhalb der 24 Stunden):
   WhatsApp Manager → **Nachrichtenvorlagen → Vorlage erstellen**
   - Kategorie: **Dienstprogramm (Utility)**, Name: `erinnerung`, Sprache: **Deutsch**
   - Text: `Hallo! Hier ist deine Erinnerung: {{1}}`
   - Beispiel für {{1}}: `Heute hast du Küchendienst. Hast du ihn schon erledigt?`
   - Absenden; die Freigabe dauert meist nur Minuten.
7. Bei der Testnummer muss unter Umständen eine Zahlungsmethode hinterlegt sein, damit Vorlagen
   versendet werden können (WhatsApp Manager → Abrechnung).
8. **Wichtig:** Schreib dem Bot zum Start einmal „hallo“, damit das kostenlose 24-Stunden-Fenster
   geöffnet wird.

### 5. Gemini

<https://aistudio.google.com/apikey> → **API-Schlüssel erstellen** → `GEMINI_API_KEY`.
Falls Google das Modell `gemini-3.5-flash-lite` irgendwann abschaltet, in `GEMINI_MODEL` das aktuelle
„Flash“-Modell eintragen (Liste in AI Studio).

### 6. iCloud-Kalender

<https://account.apple.com> → **Anmeldung und Sicherheit → App-spezifische Passwörter** → neues
Passwort „Assistent“ → `ICLOUD_APP_PASSWORD`. `ICLOUD_USER` = deine Apple-ID-E-Mail.
In `ICLOUD_CALENDAR` den Namen des Kalenders eintragen, in den neue Termine sollen (z. B. `Privat`).

### 7. Gmail

Voraussetzung: Bestätigung in zwei Schritten ist aktiv.
<https://myaccount.google.com/apppasswords> → App-Passwort „Assistent“ erstellen →
`GMAIL_APP_PASSWORD` (ohne Leerzeichen), `GMAIL_USER` = deine Gmail-Adresse.
Der Assistent liest nur und markiert nichts als gelesen.

### 8. Govee

Govee-Home-App → **Profil → Einstellungen (Zahnrad) → Apply for API Key** → der Schlüssel kommt per
E-Mail → `GOVEE_API_KEY`. Die Lampennamen sind die Namen aus der Govee-App.

### 9. Untis

WebUntis im Browser öffnen und einloggen. Die Adresse sieht z. B. so aus:
`https://nessa.webuntis.com/WebUntis/?school=gym-musterstadt#/basic/login`
→ `UNTIS_SERVER=nessa.webuntis.com`, `UNTIS_SCHOOL=gym-musterstadt`, dazu Benutzername und Passwort.
Das Fach-Kürzel für GW (wie im Stundenplan angezeigt) in `GW_SUBJECTS` eintragen.

### 10. Nicht-stören-Modus auf dem iPhone

Apple erlaubt keinem Server, den Fokus direkt zu schalten. Das erledigt ein Kurzbefehl auf dem iPhone,
der beim Server nachfragt, ob gerade Schulzeit ist.

1. In `.env` ein langes Zufallspasswort für `FOCUS_TOKEN` setzen (z. B. Ausgabe von `openssl rand -hex 16`).
2. Zwei Kurzbefehle (funktionieren auch ohne Internet: erst schalten, dann beim Server nachfragen;
   ohne Netz bricht „Inhalte von URL abrufen“ ab und das Geschaltete bleibt):
   - **„Fokus-An“**: „Fokus festlegen“ *Nicht stören* **ein** → „Inhalte von URL abrufen“
     `https://meinassistent.duckdns.org/api/focus/state?token=DEIN_FOCUS_TOKEN` → „Wenn“ *Inhalte der URL*
     **ist** `aus` → „Fokus festlegen“ *Nicht stören* **aus**.
   - **„Fokus-Aus“**: genauso, nur umgekehrt (erst **aus**, bei `an` wieder **ein**).
3. Welche Uhrzeiten du brauchst, zeigt dir:
   `https://meinassistent.duckdns.org/api/focus/times?token=DEIN_FOCUS_TOKEN`
   (z. B. `an_um: ["07:50"]`, `aus_um: ["11:15","13:00","15:20"]`)
4. Kurzbefehle → **Automation → + → Tageszeit**, Wochentage Mo–Fr, **„Sofort ausführen“**:
   für jede `an_um`-Zeit **Fokus-An**, für jede `aus_um`-Zeit **Fokus-Aus**.
   Fällt eine Stunde aus oder endet die Schule an dem Tag später, korrigiert die Nachfrage beim Server den Fokus.

### 10b. „Zuhause angekommen“ auf dem iPhone

Kurzbefehle → **Automation → + → Ankommen** → Ort: dein Zuhause → **„Sofort ausführen“** →
Aktion **„Inhalte von URL abrufen“**:
`https://meinassistent.duckdns.org/api/arrived?token=DEIN_FOCUS_TOKEN`

Abends schaltet er dann das Licht warm an und schickt dir deine offenen Sachen.

### 10c. Wecker-Sync auf dem iPhone

Der Bot plant die Weckzeit (*„Ich muss morgen um 10 am Hauptbahnhof sein“*, *„Weck mich um 7“*,
*„Morgen kein Wecker“*). Apple lässt keinen Server direkt an den Wecker – ein Kurzbefehl holt die Zeit ab:

1. Kurzbefehle → **+** → Name genau **„Wecker-Sync“**:
   1. **„Inhalte von URL abrufen“**: `https://meinassistent.duckdns.org/api/alarm?token=DEIN_FOCUS_TOKEN`
   2. **„Wecker suchen“** (Uhr): Filter *Beschriftung* **ist** `Assistent`
   3. **„Wecker löschen“** → *Wecker* = Ergebnis von „Wecker suchen“
   4. **„Wenn“** *Inhalte der URL* **ist nicht** `aus`
      → **„Wecker erstellen“**: Zeit = *Inhalte der URL*, Beschriftung `Assistent`
2. Automationen (jeweils **„Sofort ausführen“**, Aktion: Kurzbefehl *Wecker-Sync*):
   **Tageszeit 21:05** täglich und **„Ladegerät → ist verbunden“**.
3. Schickt der Bot einen Link `…/wecker`, öffnet ein Tipp darauf den Kurzbefehl sofort.

### 11. Testen

Schreib dem Bot auf WhatsApp:
- `hilfe`
- `Am 20.12. schreibe ich eine Mathe-Arbeit` → im iPhone-Kalender prüfen (mit 2 Erinnerungen)
- `Was hab ich morgen in der Schule?`
- `Licht blau`

---

## Noch offen

- **Bus/Bahn:** nutzt die kostenlose Schnittstelle `db.transport.rest` (gleiche Fahrplandaten wie der
  DB Navigator). Es ist kein offizieller DB-Dienst. Fällt er aus, lässt sich `DB_API_BASE` umstellen.

## Für Entwickler

```bash
cd assistant
pip install -r requirements.txt pytest pytest-asyncio
python -m pytest -q
```
Aufbau: `app/main.py` (Webhook), `app/llm.py` (Gemini + Function Calling), `app/tools.py` (alle
Funktionen), `app/jobs.py` (Zeitplan), `app/kitchen.py` (Küchendienst), `app/integrations/*`.

## 11. KI-Fähigkeiten („wie ein großer Assistent“)
- **Links lesen** – Link schicken, er liest und fasst zusammen.
- **Exakt rechnen** – echter Rechner statt Kopfrechnen.
- **Chatverlauf durchsuchen** – „Was hab ich dir über … erzählt?“
- **Lernt nachts selbst** (23:40) dauerhafte Fakten über dich; steht morgens im Briefing. Aus: „Hör auf, selbst dazuzulernen“.
- **Großes Modell** (`GEMINI_PRO_MODEL`) für schwere Aufgaben; ist dessen Limit voll, nimmt er das normale.
- **Recherche** – mehrere Suchen + Auswertung mit Empfehlung.
- **Dokument-Gedächtnis** – jedes Foto/PDF wird gelesen und ist später durchsuchbar.
- **Text-Korrektur** – Fehler mit Begründung, Stil-Tipps, verbesserte Fassung.
- **Rückfragen** – fragt nach Prüfungen/Terminen abends (18:30), wie es lief; auch für Dinge, die du im Chat erzählst.
- **Tagesstimmung** – im Abendcheck „Wie war dein Tag (1–10)?“; „Wann geht's mir am besten?“ wertet Muster aus.

## 12. Coach, Lernen & Profi-KI
- **Selbstkontrolle** – Antworten mit Zahlen/Fakten/Terminen prüft ein zweiter Durchgang (aus: „Selbstkontrolle aus“).
- **Python & Diagramme** – „Löse das Gleichungssystem …“ (echtes Python bei Google), „Zeig meine Noten/Stimmung als Diagramm“.
- **Bilder erstellen** – „Mach ein Bild von …“ (Google-Bildmodell; braucht evtl. Abrechnung bei Google).
- **Lernmodus** – „Lernmodus an“: Tipps statt fertiger Lösungen.
- **Karteikarten** – „Mach Karteikarten zu …“ / „Karten abfragen“; Wiederholung nach Lernkurve, Erinnerung um 16:30.
- **Probeklausur** – „Probeklausur Mathe Brüche“, danach Lösungen (Text/Foto) schicken → Korrektur + Note.
- **Hausaufgaben-Check** – Foto der Lösung schicken.
- **Wochenrückblick** sonntags 17:30, **Ziele-Coach** („Mein Ziel ist …“), **Stimmungs-Frühwarnung**.
- **Knöpfe** – unter passenden Nachrichten und bei To-do-Erinnerungen.
- **Anruf** – „Ruf mich an“ → Link öffnen → live sprechen (Gemini Live). Das Gespräch landet im Chat-Gedächtnis.
- **KI-Modell** – „Nutze Claude“ / „stärkeres Modell“ / „zurück zu gratis“. Claude braucht `./deploy/einrichten.sh claude` und Guthaben auf platform.claude.com; ohne Guthaben übernimmt automatisch Gemini.

## 13. Was sonst nur große KI-Assistenten können
- **Dateien erstellen** – PDF, Word, PowerPoint (Referate inkl. Sprechtext), Excel, Code-/Text-Dateien – kommen direkt in den Chat.
- **Dateien lesen** – Word, PowerPoint, Excel, CSV, Text/Code, außerdem Videos und Audio-Dateien. Alles landet auch im Dokument-Archiv.
- **YouTube** – Link schicken → Zusammenfassung mit Zeitstempeln oder Antwort auf deine Frage.
- **KI-Routinen** – „Jeden Morgen um 7: …“ – der Bot *führt* den Auftrag selbst aus (nicht nur Erinnerung). „Welche Routinen habe ich?“ / löschen.
- **Hintergrund-Aufträge** – große Aufgaben laufen im Hintergrund, er meldet sich, wenn sie fertig sind.
- **Webseiten beobachten** – meldet Änderungen oder wenn eine Bedingung erfüllt ist (z. B. Tickets verfügbar), Prüfung alle 15–60 Min.
- **Eigene Webseiten/Mini-Apps** – Quiz, Lernseite, Rechner, Spiel … unter `https://DEINE-ADRESSE/p/<zufälliger-name>` (nicht auffindbar, aber jeder mit Link kann sie öffnen).
- **Mindmaps & Diagramme** (Graphviz), **Formeln** als Bild (LaTeX), **QR-Codes**.
- **Währungen** (EZB-Kurse), **freie Zeit finden** (Kalender + Stundenplan).
- **E-Mails** über dein Gmail – nur als Entwurf; verschickt wird erst, wenn du „senden“ schreibst (Entwurf verfällt nach 2 Std.).
- **Langzeit-Gesprächsgedächtnis** – nachts werden ältere Chats zusammengefasst, damit er sich auch an lange zurückliegende Gespräche erinnert.
