# Mehrere Nutzer – Konzept

Ziel: Andere Personen können die App „Your Personal Assistant“ nutzen, ohne dass
irgendwelche Daten zwischen Konten sichtbar werden.

## Grundprinzip: ein Datentresor pro Konto

| Was | Wo |
|-----|----|
| Konten (Name, E-Mail, Passwort-Hash, Ordnername), Sitzungen, Einladungen | zentrale Datenbank des Besitzers (`app_users`, `app_sessions`) |
| Chat, To-dos, Erinnerungen, Notizen, Gedächtnis, Profilbild, Dateien | **eigener Ordner** `data/users/<zufällige 24 Hex-Zeichen>/` mit **eigener SQLite-Datenbank** |

- Jede Anfrage wird über die Sitzung einem Konto zugeordnet (`webapp.ctx`). Danach
  arbeitet der Server nur mit dem Tresor dieses Kontos: eigene `Store`, eigene
  `Services` und eigene KI-Instanz (`app/tenants.py`).
- Es gibt keine Abfrage über mehrere Tresore. Eine Datenbank enthält immer nur
  die Daten genau eines Kontos, deshalb kann ein vergessenes `WHERE user_id = …`
  keine fremden Daten zeigen.
- Ordnernamen sind zufällig und werden gegen `^[0-9a-f]{24}$` geprüft, damit kein
  Zugriff auf andere Pfade möglich ist.
- Der Besitzer (Konto ohne Ordner) nutzt weiter die bisherige Datenbank. An seinen
  Daten ändert sich nichts.

## Was Gäste nicht bekommen

- Keine Schlüssel des Besitzers: Telegram, Gmail, iCloud, Govee, Untis, GitHub und
  Kurzbefehl-Token sind im Gast-Tresor leer.
- Keine KI-Werkzeuge für fremde Geräte oder Konten (`GUEST_DENY`): Kalender,
  E-Mail, Licht, Stundenplan, Wecker, Bildschirmzeit, Code ausführen,
  Hintergrundaufgaben, Webseiten bauen.
- Kein Telegram, keine Kurzbefehle und kein Status-Bericht. Benachrichtigungen
  kommen nur in den eigenen App-Chat und per Push.
- Höchstens 150 KI-Nachrichten pro Tag, damit der Server nicht überlastet wird.

## Registrierung und Anmeldung

- Beim ersten Öffnen der App erscheint ein Start-Bildschirm mit **Anmelden** und
  **Konto erstellen**.
- Zum Konto erstellen braucht man Vorname, E-Mail, Passwort (mindestens 8 Zeichen)
  und die Zustimmung zur Datenschutzerklärung. Ein **Einladungscode ist optional**.
- **Ohne Code:** Das Konto wartet auf die **Freigabe durch den Besitzer**. Er bekommt
  eine Telegram-Nachricht und bestätigt oder lehnt ab unter Admin → „Anfragen“.
  Bis dahin sieht der Nutzer nur eine Warte-Seite (prüft alle 15 Sekunden), und es
  wird noch kein Datentresor angelegt. Abgelehnte Konten werden sofort gelöscht.
  Höchstens 30 offene Anfragen gleichzeitig (Schutz vor Spam).
- **Mit Code:** Das Konto ist sofort aktiv. Codes erzeugt nur der Besitzer, entweder
  in der App unter Einstellungen → Konto → „Jemanden einladen“ oder mit `/einladen`
  im Chat. Ein Code gilt 7 Tage für genau ein Konto und wird nur gehasht gespeichert.
- Mit `APP_OPEN_SIGNUP=1` sind neue Konten ohne Freigabe sofort aktiv. Das ist
  standardmäßig aus.
- Gesetzte Schutzmaßnahmen:
  - Passwörter mit scrypt gehasht;
  - Fehlversuch-Sperre pro E-Mail;
  - gleiche Antwortzeit bei unbekannter E-Mail (Dummy-Hash);
  - Rate-Limit pro IP.
- Der Besitzer kann sich weiterhin mit dem Telegram-Code anmelden. Diese
  Möglichkeit gibt es nur für ihn.

## Datenschutzrechte (DSGVO)

- **Auskunft und Übertragbarkeit:** „Meine Daten herunterladen“ liefert alle Daten
  des Kontos als JSON.
- **Löschung:** „Konto und alle Daten löschen“ (Passwort nötig) entfernt Sitzungen,
  Konto und den ganzen Ordner sofort.
- **Push:** Ein Gerät ist immer nur bei einem Konto für Push angemeldet. Bei einem
  Kontowechsel wird es bei allen anderen Konten entfernt.
- **Gerät:** Nach einer Anmeldung werden der Offline-Speicher der App und die
  Warteschlange geleert, damit nie Daten eines vorherigen Kontos sichtbar sind.
- **Fehlermeldungen** an GitHub enthalten keine persönlichen Inhalte (sie werden
  vorher bereinigt).

## Funktionen selbst freischalten (Einrichtung)

Neue Konten haben in der App unter **Einrichtung** eine eigene Seite. Für jede
Funktion gibt es eine Anleitung und einen Knopf zum Freischalten.

| Funktion | Was man braucht | Wie |
|---|---|---|
| Wecker, Bildschirmzeit, Siri | iPhone-Kurzbefehl | Eigener, geheimer Link. Im Konto des Besitzers liegt nur sein Hash (`app_tokens`). Der Link funktioniert nur für diese drei Funktionen und nur, solange sie freigeschaltet sind. |
| Wohnort (Wetter & Bahn) | Ort, optional Haltestelle | Wird über die Wetter-Geocodierung geprüft. |
| Kalender (iCloud) | Apple-ID und App-spezifisches Passwort | Die Verbindung wird vor dem Speichern getestet. |
| E-Mails (Gmail) | Gmail-Adresse und App-Passwort | Die Verbindung wird vor dem Speichern getestet. |
| Stundenplan (WebUntis) | Server, Schule, Benutzer, Passwort | Die Verbindung wird vor dem Speichern getestet. |

- Passwörter werden mit Fernet verschlüsselt im eigenen Tresor gespeichert. Der
  Schlüssel `vault.key` liegt nur im Server-Ordner, nicht im Tresor. Die App
  zeigt Passwörter nie wieder an.
- Falsche Zugangsdaten werden gar nicht erst gespeichert.
- Ausschalten löscht die Zugangsdaten sofort. Ist keine Kurzbefehl-Funktion mehr
  an, wird auch der Link ungültig. Über „Neuer Link“ macht man den alten Link
  ungültig.
- Der Assistent bekommt die passenden Werkzeuge erst nach dem Freischalten
  (`guest_denied`). Er weist auf die Einrichtung hin und fragt nie nach
  Passwörtern im Chat.
- Persönliche Einstellungen des Besitzers erben Gäste nicht, also weder
  Haltestellen noch Telegram- oder WhatsApp-Daten.

## Nachrichten an das Entwickler-Team

- Nutzer finden unter Einstellungen → **Feedback & Hilfe** den Punkt
  „Nachricht ans Entwickler-Team“. Sie wählen eine Art (Idee, Fehler, Frage oder
  Sonstiges), schreiben einen Text und hängen **mindestens einen Screenshot** an,
  höchstens 5.
- Die Bilder werden schon auf dem Handy verkleinert (JPEG, max. 1600 px). Der
  Server prüft, ob es wirklich Bilder sind (Magic Bytes, max. 8 MB). Pro Tag
  sind höchstens 10 Nachrichten möglich.
- Die Nachrichten liegen zentral (`app_feedback`, `data/feedback/<id>/`), weil
  sie bewusst an den Admin gehen. Andere Nutzer kommen nicht heran (403).
- Der Admin bekommt bei jeder neuen Nachricht eine Mitteilung (Telegram und
  Push). Im Admin-Fach gibt es einen **Posteingang** mit Bildern, „Antworten“
  (landet im Chat genau dieses Nutzers) und „Als erledigt markieren“.
- Nutzer sehen unter „Meine Nachrichten & Antworten“ den Status und die Antwort.
- Beim Löschen des Kontos werden Nachrichten und Bilder mitgelöscht.

## Tageslimit

- Nutzer können den Chat genauso verwenden wie der Besitzer. Für sie gilt aber
  ein Tageslimit für Chat-Nachrichten, das der Admin einstellt (Standard 150).
  Der Besitzer hat kein Limit.
- Hinweise an den Nutzer:
  - in der Begrüßung;
  - in den Einstellungen unter „Dein Kontingent“ mit Balken;
  - im Chat, wenn noch 20 oder 5 Nachrichten übrig sind;
  - eine Abschlussnachricht beim Erreichen des Limits.
- To-dos, Erinnerungen und Notizen in der App zählen nicht zum Limit.

## Überlastung

- **Warnung:** Jede App-Antwort trägt den Header `X-YPA-Load` (`ok`, `busy` oder
  `hoch`). Er berechnet sich aus CPU-Last, Warteschlange und
  Google-Überlastung (429/5xx in den letzten 3 Minuten). Ist er nicht `ok`,
  zeigt die App oben einen orangen Hinweis.
- **Vorrang für den Besitzer:** Nutzerkonten teilen sich 3 KI-Plätze
  (`load.GuestGate`). Der Besitzer muss nie auf einen Platz warten.
- **Nichts geht verloren:** Ist 20 Sekunden lang kein Platz frei (oder die
  Warteschlange voll, auch beim Besitzer), wird die Nachricht angenommen und im
  Hintergrund beantwortet. Die Antwort kommt mit Mitteilung in den Chat, man
  muss nichts nochmal schicken.
- **Sparsam für Nutzerkonten** (es werden nur Rechenaufwand und KI-Aufrufe
  gespart, gespeichert wird alles):
  - immer das schnelle Modell, auch für Hintergrund-Aufgaben;
  - 20 statt 30 letzte Nachrichten als Gesprächskontext, Gemerktes kommt immer mit;
  - E-Mail-Sortierung alle 30 statt 10 Minuten;
  - bei Überlastung keine zweite Prüf-Anfrage (Selbstkontrolle).

## Automatische Einrichtung

- Wecker, Bildschirmzeit und Siri sind von Anfang an an. Der eigene Link
  existiert sofort.
- **Kurzbefehl-Vorlagen:** Der Admin hinterlegt iCloud-Links. Nutzer tippen auf
  „Kurzbefehl hinzufügen“, der eigene Link ist dann schon kopiert und wird bei der
  Importfrage eingefügt.
- **Wohnort:** Ein Knopf erkennt ihn per GPS. Gespeichert werden nur Ort und
  nächste Haltestelle, nie der genaue Standort. Alternativ speichert der
  Assistent den Wohnort selbst, wenn man ihn im Chat nennt (`set_home_location`).
- **Stundenplan:** Man sucht die Schule per Namen über die WebUntis-Schulsuche.
  Server und Schule werden automatisch eingetragen.
- **Kalender und E-Mail:** Ein Knopf öffnet direkt die richtige Apple- bzw.
  Google-Seite für App-Passwörter.
- **„Erste Schritte“** auf Heute zeigen den Fortschritt: Mitteilungen,
  Wohnort und Wecker-Kurzbefehl.

## Administrator (nur Besitzer)

- In der App unter Einstellungen → **Administrator**. Gäste haben dieses Fach nicht
  und bekommen bei allen Admin-Schnittstellen den Fehler 403.
- Das Fach zeigt:
  - Anzahl der Konten und wie viele in den letzten 7 Tagen aktiv waren;
  - pro Konto Name, E-Mail, Erstellungsdatum, wie es erstellt wurde (z. B.
    „Einladung für Max vom …“), zuletzt aktiv und Anzahl der Geräte.
  - Inhalte aus den Tresoren zeigt es nie.
- **Mitteilung an alle:** Der Text landet einzeln im Chat jedes Nutzers (mit Push).
  Kein Nutzer sieht, wer die Mitteilung sonst noch bekommt.
- **Konto entfernen:** löscht das Konto mit allen Daten.
- **Fehler:** Liste mit Zeit, Ort im Code, bereinigter Meldung, betroffenen
  Nutzern (nur Name) und Status (gemeldet als GitHub-Issue oder vorübergehend).
  Die Zuordnung zum Nutzer läuft über `errors.CURRENT_USER`. Pro Konto steht
  außerdem die Fehlerzahl der letzten 7 Tage.
- **Eine App, ein Link:** `/app/installieren`, bzw. mit `?code=…` direkt mit
  Einladungscode: Installationsanleitung und Datenschutzhinweis. Es gibt keine
  eigene Admin-App mehr (alte `?admin=1`-Links öffnen dieselbe App).
- **Zwei Kontoarten in derselben App:**
  - Nutzer: „Anmelden“ / „Konto erstellen“ (E-Mail und Passwort).
  - Admin: kleiner blauer Banner oben links „Als Admin anmelden“ → „Code
    anfordern“. Der Code geht nur per Telegram an den Besitzer, gilt 10 Minuten,
    höchstens 5 Versuche, neuer Code frühestens nach 45 Sekunden. Das
    Admin-Konto kann sich nicht mit E-Mail und Passwort anmelden.
  - Das Fach Administrator erscheint nur nach der Admin-Anmeldung.

## Mögliche nächste Schritte

- Tresore zusätzlich verschlüsseln (z. B. SQLCipher mit einem Schlüssel aus dem
  Passwort).
- Eigene Integrationen für Gäste, also deren eigener Kalender oder deren eigene
  E-Mail, mit eigenen Zugangsdaten im eigenen Tresor.
- Nächtliches Lernen (Gedächtnis-Pflege) auch für Gast-Tresore.

## Nutzung (Schüler / Berufstätig / Privatperson)

- Nach der Registrierung (bzw. nach der Freigabe) fragt die App einmal, wie das
  Konto genutzt wird. Jede Variante zeigt ihre passenden Funktionen.
- Die Auswahl liegt im Tresor des Kontos (`usage`) und ist danach fest:
  `POST /app/api/usage` antwortet beim zweiten Mal mit 409. Ändern geht nur
  mit einem neuen Konto (Konto löschen oder andere E-Mail-Adresse).
- Welche Funktionen eine Variante nicht hat, steht in `tenants.USAGES[...]["hide"]`
  (Server) und `USAGES` in `index.html` (Anzeige). Bisher: Stundenplan
  (WebUntis) nur für Schüler. Ausgeblendete Funktionen lassen sich weder
  freischalten noch vom Assistenten benutzen.

## Premium (kostenpflichtig)

- Vierte Auswahl nach der Registrierung, jederzeit auch später unter
  Einstellungen → „Premium holen“. Preis in der App: 20 € / Monat (keine Einrichtungsgebühr mehr)
  (`PREMIUM_PRICE` in `index.html` und `tenants.PREMIUM_PRICE`).
- Premium: alle Funktionen (nichts ausgeblendet), kein Tageslimit, kein
  Gemini-Sparmodus.
- Bezahlung läuft noch nicht über die App: Der Nutzer fragt an, der Admin bekommt
  eine Telegram- und Push-Nachricht und schaltet nach der Zahlung frei
  (Administrator → Konto → „1 Monat freischalten“ / „+1 Monat verlängern“ /
  „Beenden“). Gespeichert im Besitzer-Speicher (`premium_accounts`), nicht im
  Tresor des Nutzers. Läuft automatisch ab, wenn nicht verlängert wird.
- **7 Tage kostenlos testen:** Wer Premium wählt (oder unter Einstellungen auf
  „7 Tage kostenlos testen“ tippt), bekommt Premium sofort für 7 Tage. Danach
  endet es von selbst, nichts wird abgebucht. Den Test gibt es einmal pro Konto
  und pro E-Mail-Adresse (auch nach Löschen und Neuanmeldung). Zum Weiternutzen
  tippt der Nutzer auf „Weiter nutzen“ – das ist die Anfrage an den Admin.
- Gratis-Nutzer sehen unter Einstellungen direkt unter dem Profil eine
  Werbekarte für Premium.
- **Premium ohne Zahlung ist gesperrt:** Wer bei der Auswahl Premium genommen
  hat und nach dem Test (oder ohne Test) nicht bezahlt hat, sieht nur noch
  „Warte auf Zahlungsbestätigung zum Freischalten“. Chat, Kurzbefehle/Siri und
  alle Einstellungen sind gesperrt (Server antwortet 402); erlaubt bleiben nur
  Status, Abmelden, Zahlungsinfos anfordern, Daten herunterladen und Konto
  löschen. Nach der Freischaltung durch den Admin geht es automatisch weiter.
  Wer eine kostenlose Nutzung gewählt und Premium nur getestet hat, fällt nach
  dem Test einfach auf seine kostenlose Nutzung zurück.

## Bezahlung über PayPal (Abo in der App)

- **Einrichten (Admin):** Einstellungen → Administrator → *Bezahlung & KI*.
  1. *PayPal-Konto*: Client-ID und Secret einer REST-App aus developer.paypal.com (PayPal-Geschäftskonto).
     Erst *Testmodus (Sandbox)*, nach erfolgreichem Testkauf *Live*. Der Server legt den Abo-Plan
     (20 € / Monat, ohne Einrichtungsgebühr) selbst an. Das Secret liegt nur verschlüsselt auf dem Server.
  2. *Anbieter-Angaben*: Name, ladungsfähige Anschrift, E-Mail, Kleinunternehmer ja/nein. Daraus entstehen
     `/impressum`, `/agb` und `/widerruf`. Ohne vollständige Angaben bietet die App keine Bezahlung an.
- **Kaufen (Kunde):** Premium-Fenster bzw. Sperrbildschirm → Preisübersicht (heute 70 €, danach 20 €/Monat)
  → drei Häkchen (AGB gelesen; sofortiger Beginn mit Kenntnis vom Erlöschen des Widerrufsrechts; volljährig
  oder Eltern einverstanden) → „Zahlungspflichtig abonnieren“ → PayPal oder Kredit-/Debitkarte.
  Die Zustimmungen werden mit Zeitpunkt und genauem Wortlaut gespeichert (`pay_consents`).
  Der Server prüft das Abo direkt bei PayPal (Status, Plan, Konto) – ein fremdes Abo lässt sich nicht übernehmen.
- **Verlängerung:** Ist der bezahlte Zeitraum vorbei, fragt der Server PayPal beim nächsten Öffnen der App.
  Bezahlt → verlängert; gekündigt oder Zahlung fehlgeschlagen → Premium endet.
- **Kündigen:** „Verträge hier kündigen“ im Premium-Fenster → Bestätigungsseite → „Jetzt kündigen“. Beendet
  das Abo bei PayPal; Premium bleibt bis zum Ende des bezahlten Monats. Bestätigung kommt im Chat.
- **Grenzen:** Girocard geht über PayPal nicht direkt (nur PayPal-Konto, Visa/Mastercard inkl. Debit).
  Im Apple App Store wäre für digitale Abos Apples In-App-Kauf Pflicht – PayPal gilt nur für die Web-App.
  AGB/Widerruf/Impressum sind Vorlagen und müssen vor dem echten Verkauf rechtlich geprüft werden.

## Gemini kostenlos / kostenpflichtig

Admin → *Gemini-Tarif*. Kostenpflichtig geht erst, wenn ein Schlüssel aus einem Google-Projekt **mit
Abrechnung (Karte bei Google hinterlegt)** eingetragen, von Google bestätigt und die Abrechnung angehakt ist.
Die Karte bleibt bei Google; die App sieht sie nie. Zurückschalten auf kostenlos geht jederzeit.

## Rechtliches (Stand Dezember 2026)

- **Datenschutzerklärung** (`/datenschutz`) wird aus den Anbieter-Angaben erzeugt: Verantwortlicher, Server in
  Frankfurt (Oracle), Gemini, PayPal, Push, Telegram (ohne Namen), GitHub-Fehlerberichte, Speicherdauer, Rechte.
- **Alter:** Registrierung ab 13 mit Geburtsdatum. 13–15: Konto gesperrt, bis ein Elternteil über einen Link
  (`/eltern?t=…`, einmal nutzbar) zustimmt – Name, E-Mail, Zeitpunkt werden gespeichert. Premium kaufen ab 18.
  Ältere Konten werden einmal nach dem Geburtsdatum gefragt.
- **Kündigen ohne Login:** `/kuendigen` (Name, E-Mail, optional Abo-Nummer, ordentlich/außerordentlich).
  Zuordenbar → sofort bei PayPal gekündigt; sonst Eingang bestätigt und Admin per Telegram informiert.
  Alle Kündigungen werden als Nachweis gespeichert (`cancel_requests`).
- **Widerruf/Erstattung:** Admin → Konto → „Widerruf / Erstattung“: Vorschlag (innerhalb 14 Tagen: alles außer
  anteiligem Wertersatz), Erstattung über PayPal, Abo und Premium enden.
- **Inaktive Konten:** nach 11 Monaten Hinweis, nach 12 Monaten automatische Löschung (Premium-Konten ausgenommen).
- **Rechtliches** in den Einstellungen und auf der Anmeldeseite: Impressum, Datenschutz, AGB, Widerruf, Kündigen.
- KI-Hinweis unter dem Chat-Eingabefeld; keine fremden Marken-Logos mehr; Telegram-Meldungen ohne Namen.

## Zahlungsmittel und eigene Abbuchung (ersetzt das PayPal-Abo für neue Käufe)

- **Konto → Zahlungsmittel** (nur Nutzerkonten ab 18): PayPal-Konto oder Visa/Mastercard hinterlegen
  (PayPal Vault). Die App speichert nur Token, Marke, letzte 4 Ziffern, Ablauf bzw. PayPal-E-Mail.
- **Belastbarkeit:** beim Hinterlegen und per „Jetzt prüfen“ wird 1 € reserviert und sofort freigegeben.
  Anzeige „belastbar ✓“ / „nicht belastbar“ (auch nach einer abgelehnten Abbuchung oder abgelaufener Karte).
- **Kauf:** Zustimmungen → Zahlungsmittel wählen → „Zahlungspflichtig abonnieren“ → 70 € sofort, Vertragsnummer
  `YPA-…`. Danach bucht die App täglich um 6:15 fällige 20 € vom Standard-Zahlungsmittel ab.
- **Abgelehnt:** Premium pausiert, Nachricht + Push an den Kunden, Zahlungsmittel „nicht belastbar“. Neues
  Zahlungsmittel → sofort neuer Versuch. Nach 3 Fehlversuchen endet das Abo.
- **Ohne Gratis-Test** geht Premium nur mit einem *belastbaren* Zahlungsmittel – sonst führt die App direkt zu
  Konto → Zahlungsmittel.
- **Während des Gratis-Tests** zeigt ein rotes „!“ (Zahlungsmittel-Balken, Konto-Zeile, Einstellungen-Tab), dass der
  Test sonst einfach endet. Wer im Test bestellt, wird erst am letzten Testtag mit 70 € belastet, danach monatlich
  20 €. Kündigen vor dem Testende kostet nichts.
- **Kündigen** stoppt die Abbuchungen; **Erstattung** im Admin erstattet die Abbuchungen über PayPal.
- Für Karten muss beim PayPal-Geschäftskonto die Kartenzahlung („Advanced Credit and Debit Card Payments“) und
  das Speichern von Zahlungsmitteln („Vault“) freigeschaltet sein (in der Sandbox meist schon aktiv).

## Pro-Erweiterungen (10 € / Monat)

Für die drei kostenlosen Module gibt es je ein Pro-Paket: unbegrenzter Chat, bessere KI
(Gemini-Pro-Modell), Support-Vorrang nach Premium und vor kostenlosen Nutzern, plus drei Extras:

| Modul | Pro-Name | Extras |
|---|---|---|
| Schüler | Schüler-Pro | Eigene KI-Routinen, gründliche Aufträge im Hintergrund, Morgenbrief |
| Berufstätig | Berufstätig-Pro | Morgenbrief, Aufträge im Hintergrund, Webseiten & Preise beobachten |
| Privatperson | Privat-Pro | Eigene KI-Routinen, Webseiten & Preise beobachten, Morgenbrief |

- Gekauft wird unter Einstellungen (Werbekarte, solange kein Pro aktiv ist).
- Wechsel von Pro zu Premium: der ungenutzte Teil des Pro-Monats wird angerechnet.
- Wer im Premium-Testmonat Pro kauft, beendet damit den Test.
- Premium enthält alle Pro-Extras.

## Weitere Neuerungen

- **Heute**: Geburtstagsgruß (aus dem Geburtsdatum der Registrierung, einmal pro Jahr auch
  im Chat/Push) und wichtige, noch nicht abgehakte E-Mails zum Abhaken.
- **Mehrere Chats**: neuer Chat über das Stift-Symbol, im Verlauf wechseln oder per Wischen löschen.
  Die KI sieht nur den aktuellen Chat.
- **Sicherheit**: Webseiten-Abrufe (z. B. Beobachten) dürfen keine internen Adressen des Servers
  erreichen; jede Weiterleitung wird geprüft.

## Verschlüsselung der Zugangsdaten (ab ypa-v62)

- Ein Hauptschlüssel `vault.key` liegt im Ordner `keys/` neben `data/` (Docker-Mount `/keys`),
  getrennt von den Daten und ihren Sicherungen. Beim ersten Start wird er automatisch aus `data/` dorthin verschoben.
- Aus ihm wird für jedes Konto ein eigener Schlüssel abgeleitet (HKDF). Alte Einträge werden beim Öffnen
  eines Kontos einmalig umgestellt.
- `keys/` getrennt sichern. Ohne den Schlüssel müssen alle Nutzer ihre Passwörter neu eingeben.
  `deploy/umzug.sh` nimmt den Ordner mit.

## Admin-Dienste in der App

Unter Einrichtung → „Meine Dienste“ verbindet der Besitzer Gmail, iCloud-Kalender, WebUntis, Govee und
Wohnort/Haltestellen selbst. Die Angaben werden einmal geprüft und haben Vorrang vor der `.env`.
Server-Grundlagen (Domain, Telegram, Gemini-Grundschlüssel) bleiben in `einrichten.sh`.

## Automatische Themen-Chats und „ungelesen“ (ab ypa-v64)

- Was der Bot von sich aus schickt, landet in einem eigenen Chat je Thema; der Nutzer muss nichts tun:
  ☀️ Tagesupdate, 🗓️ Planung, ✅ To-dos & Erinnerungen, 📅 Termine, 📈 Börse & Finanzen, 👀 Beobachtet,
  🧠 Aufträge, 📚 Lernen, 💳 Konto & Abo, 🔔 Mitteilungen, 📱 Bildschirmzeit, 💡 Licht, 🚌 Unterwegs, 🛠️ System (Admin).
- Jede eigene KI-Routine (z. B. „Börse am Abend“) bekommt ihren eigenen Chat „🔁 Name“.
- Antworten auf eigene Fragen bleiben im offenen Chat. Die KI sieht trotzdem die automatischen Nachrichten
  der letzten 6 Stunden, damit Rückfragen dazu funktionieren.
- Ungelesene Bot-Nachrichten: rote Zahl unten bei „Chat“ und im Verlauf je Chat; ein Chat gilt als gelesen,
  sobald er sichtbar geöffnet ist. Das kostet eine kleine Abfrage alle 30 Sekunden, und nur bei offener App.
- Gilt für alle Konten: Admin, kostenlos, Pro und Premium.

## Entlastung, Stabilität und Sicherheit (ab ypa-v71)

- **Minutentakt**: Nutzerkonten, in denen nichts fällig ist, werden übersprungen und nicht einmal geöffnet.
  Der Server merkt sich je Konto den nächsten Zeitpunkt (Erinnerung, To-do-Nachfrage, Gewohnheit, Routine,
  Beobachtung, Morgenbrief, Geburtstag), spätestens nach 10 Minuten wird trotzdem geprüft. Jede Aktion in der App
  weckt das Konto sofort. Bis zu 60 Konten bleiben gleichzeitig geöffnet (passend zu 1 GB Arbeitsspeicher).
- **Chat-Abfrage**: aktiv alle 4 s, nach 1 Minute ohne Aktivität alle 15 s. „Gelesen“ wird nur gespeichert, wenn
  wirklich etwas Neues kam; die Ungelesen-Zahl wird zwischengespeichert; „zuletzt aktiv“ höchstens einmal pro Minute.
- **Hintergrund-KI der Nutzerkonten** (Routinen, Beobachten, Aufträge) nutzt dieselben 3 KI-Plätze wie der Chat,
  Routinen starten über 2 Minuten verteilt, Morgenbriefe über 0–5 Minuten. Der Admin wartet nie.
- **Webseiten lesen**: höchstens 5 MB je Seite (normale Seiten haben 0,1–2 MB und bleiben vollständig lesbar).
  Die Verbindung geht nur an die geprüfte öffentliche IP (Schutz vor DNS-Rebinding).
- **Sicherungen**: jede Nacht auch alle Nutzerkonten einzeln unter `data/backups/users/`, 7 Tage. Wird ein
  Konto gelöscht, verschwinden auch seine Sicherungen. `keys/` weiterhin getrennt sichern.
- **Wächter**: reagiert die App 3 Minuten nicht, beendet sie sich selbst und Docker startet sie neu.
- **Container**: läuft als eingeschränkter Benutzer `app`, Speichergrenzen für 1 GB Arbeitsspeicher: App 640 MB, Fahrplan-Dienst 384 MB, Caddy 128 MB;
  zusätzlich 2 GB Auslagerungsdatei (Swap) auf dem Server empfohlen,
  keine Rechte-Ausweitung.
- **Caddy**: HSTS, nosniff, kein Einbetten in fremde Seiten, Referrer nur intern.
- **Geräte**: „Auf allen anderen Geräten abmelden“ unter Konto → Geräte; 90 Tage unbenutzte Geräte werden
  abgemeldet. Jede neue Anmeldung meldet Gerät und Uhrzeit (Admin: Telegram, App-Chat „Konto & Abo“ und Mitteilung).

## Updates aus der App (ab ypa-v74)

- Einmalig auf dem Server: `./deploy/einrichten.sh autoupdate` (systemd-Timer, jede Minute; GitHub wird nur
  alle 10 Minuten gefragt). Der Container bekommt bewusst keinen Zugriff auf Docker – gebaut wird vom Skript.
- Einstellungen → Administrator → **Updates**: „Neue Version bereit“ mit Liste der Änderungen und
  „Jetzt installieren“; optional „Automatisch installieren“.
- Während des Updates dreht sich bei allen Konten oben das Logo und leuchtet blau. Jede API-Antwort trägt
  `X-YPA-Version`; ändert sie sich, lädt sich die App von selbst neu (nicht beim Tippen oder in offenen Fenstern).
- Schlägt ein Update fehl, läuft die bisherige Version weiter; der Admin sieht einen Hinweis und kann es erneut
  versuchen. Details in `build.log` bzw. `journalctl -u assistent-update`.
