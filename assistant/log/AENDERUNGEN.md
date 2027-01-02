# YPA – Änderungsprotokoll

Zu Beginn einer Sitzung zuerst diese Datei und `VERZEICHNIS.md` lesen, nicht den ganzen Git-Verlauf.
Am Ende jeder Sitzung oben unter „Sitzungen“ einen kurzen Eintrag ergänzen (Datum, Version, 3–6 Stichpunkte).
Kurz halten: Mehr als 10 Sitzungen → die ältesten nach `ARCHIV.md` verschieben.
Öffentliches Repo: keine Namen, E-Mails, Server-Adressen, Links mit Codes oder Zugangsdaten eintragen.

## Aktueller Stand
- App-Version: **v2.72** (`app/web/sw.js`). Tests: 468 grün (`python -m pytest -q`).
- Arbeits-Branch: `claude/busy-feynman-xxgifi`.
- Fehlerprüfung: 3× täglich automatisch (offene Issues mit Label `auto-fehler`).

## Sitzungen

### 02.01.2027 – v2.72 Nur noch ein Pro
- Überall nur noch Kostenlos und Pro: „Pro & Pro“, „Premium“ und „Schüler-Pro“ sind weg (App, Mails, Chat, AGB)
- Ein Schild und eine Farbe: alles App-Blau statt Gold und Silber
- App-Symbol: Gold und Silber gehören beide zu Pro
- Chat nennt den richtigen Preis (20 €, Schüler 14 €) statt 10 €

### 02.01.2027 – v2.71 Neue Symbole überall + alles sofort da
- Flächen-Symbole in der ganzen App (eine zentrale Liste, Emojis in Knöpfen/Zeilen werden automatisch ersetzt, aktiver Tab gefüllt)
- Kalender sofort: Monate werden auf Server und Handy gemerkt und im Hintergrund aufgefrischt; iCloud-Kalender gleichzeitig abgefragt
- Fast alle Seiten zeigen sofort den letzten Stand, laden still nach und werden vorgeladen (FAST_LS/FAST_MEM)
- Heute, Postfach und Geschenke warten nicht mehr auf iCloud/Gmail
- Datenschutz-Text: Zwischenspeicher auf dem Gerät; Werkzeug dev/tempo.py misst Ladezeiten

### 02.01.2027 – v2.70 Tarif-Auswahl nach der Anmeldung
- Neue Seite: Kostenlos und Pro nebeneinander, monatlich oder jährlich; erscheint, bis man sich entschieden hat
- Jahresabo 213,60 € (Schüler 149,52 €) = 11 % gespart; AGB und Zustimmung angepasst, laufende Abos behalten ihren Preis
- Umfrage und Modul-Wahl ohne das alte „Schüler-Pro“
- Wetter-Symbole: klare Flächen ohne Verlauf, Tipps ohne Emojis
- Heute: letzte Reihe bei „Für dich“ füllt die Breite

### 02.01.2027 – v2.69 Spenden-Knopf führt wieder zur Spendenseite
- „Teil des Traums werden“: Bestätigen direkt auf der Unterstützer-Seite, dann öffnet ein echter Link die Spendenseite (vorher passierte nichts)
- Unterstützer-Seite: Linien-Symbol statt Emoji, dezente Trennlinien im dunklen Design

### 02.01.2027 – v2.68 Standort aktualisiert sich selbst
- Wetter, Heute und „A nach B“: Standort wird beim Öffnen, beim Zurückkehren und alle 2 Minuten neu bestimmt; eine bis zu 6 Stunden alte Position wird nicht mehr verwendet
- Wetter stündlich: nachts Mond statt Sonne
- Wetter: Regen-Prozente und Texte bei Nachthimmel lesbar, Temperatur-Balken auf einer Linie

### 02.01.2027 – v2.67 Ich: Pro und Tarife in einer Karte
- „Alles freischalten“ und „Alle Tarife vergleichen“ sind jetzt eine schmale Karte (links Pro, rechts „Tarife“)
- Bei Pro-Nutzern steht „Tarife vergleichen“ in der blauen Karte statt darunter

### 02.01.2027 – v2.66 A nach B startet am echten Standort
- Start = aktueller Standort (gleiche Erlaubnis wie beim Wetter), neu gemessen; klappt er nicht, bleibt „Von“ leer mit Grund und Knopf „Meinen Standort verwenden“ – nie mehr still „Zuhause“
- Fällt der Bahn-Dienst aus, findet Transitous die Haltestelle; gesucht wird mit Koordinaten statt mit Namen wie „Zuhause“
- Datenschutz-Text ergänzt; der Standort wird auf dem Server nicht gespeichert

### 01.01.2027 – v2.65 Admin aufgeräumt, kein leerer Platz
- Heute beim Admin: „✦ ADMIN“ statt „✦ PRO“ in der Wetter-Blase
- Administrator: Nutzeranzeige gleichmäßig (2 × 3 Felder, neu: Fehler), „Als Nutzer ansehen“ über die volle Breite, „Braucht dich“ wieder oben
- Fehler behoben: „Fehler in 7 Tagen“ öffnete die Nutzernachrichten – jetzt ein Fenster mit Fehlern und Nachrichten
- Leerer Platz in Ich, Monatsbericht entfernt; neue Prüfung „Leerer Platz“ in design.py pruef

### 01.01.2027 – v2.64 Admin sieht aus wie Pro
- Heute beim Admin genau wie bei Pro: kein „Mein Tag / Admin“-Umschalter, keine Titan-Farben mehr
- Admin-Bereich jetzt über Ich → „✦ Pro · Administrator“ → Admin (öffnet die Admin-Seite)
- Admin-Überblick-Karte in Pro-Blau statt Titan-Schwarz

### 01.01.2027 – v2.63 Admin-Konto im Pro-Design
- Ich (Admin): gleiche Kacheln wie Pro + dunkelblaue Karte „✦ Pro · Administrator“ mit Knopf zum Admin
- Admin-Überblick auf Heute: Kostenlos / Pro (kein doppeltes „Pro“ mehr)
- Admin-Unterseiten (Kostenlos upgraden, Tageslimit, Sparmodus, Vorlagen, Werkzeug-Auswahl) laden ihre Daten selbst – kein Fehler mehr, wenn die Admin-Seite noch nicht offen war

### 01.01.2027 – v2.62 Komet-Logo, Zahlen mittig, Geburtstag
- Komet-Logo ohne Hintergrund oben rechts in Cockpit und Ich: Stern blinkt, Funken funkeln, Ende läuft spitz zu
- Zahlen blau und exakt mittig; in Listen Zahl + Pfeil in einer Kapsel
- Geburtstag: einmal am Tag beim ersten Öffnen ein ganzer Bildschirm mit Konfetti, danach nur 🎂 neben dem Datum
- Prüfung „Zahl nicht mittig“ misst jetzt die echte Ziffern-Tinte

### 01.01.2027 – v2.61 An/Aus-Schalter wie beim iPhone
- Alle An/Aus-Stellen sind jetzt Schalter mit iPhone-Animation: grau = aus, grün = an
- Betrifft: Sternenhimmel, Sterne-Kachel, Code bei neuen Geräten, Abendcheck/Wochenrückblick, Vorlesen, Admin (Automatisch installieren, OpenAI, Kostenlos upgraden, Sparmodus, Module)
- Prüfung meldet künftig „An/Aus ohne Schalter“

### 01.01.2027 – v2.60 Wetter-Himmel auf Heute, Symbole geprüft
- Heute-Blase zeigt das Wetter als Himmel: Regen fällt, Sonne strahlt (Strahlen drehen sich), Wolken ziehen, Schnee, Gewitter, Nebel, Nacht mit Sternen
- Beim Standort-Wetter wechselt der Himmel mit
- Alle Symbole geprüft: letzte Emoji durch Linien-Symbole ersetzt (Glas, Verbindungen, Auslastung, Support, Mitschrift, Familie, App-Tour, Monatsbericht …)
- Werkzeug: design.py symbole (Emoji/zu klein/zu dünn/zu blass) · pruef ignoriert Wetter-Animation

### 01.01.2027 – v2.59 Glas-Kopfleiste, Farben B, Kostenlos/Pro
- Kopfleiste auf jeder Seite aus echtem Glas, eckig; Stärke unter Ich › Anpassen › Glas (Regler + Wenig/Mittel/Stark)
- Nur noch 3 Blautöne für alle Symbole (aus der App-Farbe), Symbole kräftiger
- Heute „Für dich“ als Symbol-Raster mit Zahl-Punkten + „Weitere“
- Pro: dunkelblauer Kopf mit Sternen und Schild ✦ PRO; Kostenlos: hell mit Schild KOSTENLOS
- Werkzeug: shot.js SHOT_MAX für lange Text-Ausgabe; pruef erlaubt gewolltes Glas

### 01.01.2027 – v2.58 Standort nur einmal erlauben
- Beim ersten Mal: „Immer erlauben“, „Nur dieses Mal“ oder „Nicht erlauben“ – gilt für Wetter, Bahn (A nach B) und Chat
- Letzte Position bleibt auf dem Gerät kurz gemerkt (bis 6 Std.), damit das iPhone nicht bei jeder Funktion neu fragt
- Ich › Datenschutz: neue Zeile „Standort“ zum Ändern · Datenschutzerklärung angepasst

### 01.01.2027 – v2.57 Abstände, Heute anpassen, Admin als Pro
- Kästen haben überall mind. 12 px Abstand (Geburtstag/Begrüßung, Zahlen/Monatsbericht, Admin-Umschalter)
- Heute: „＋ Anpassen“ – Funktionen unter „Für dich“ hinzufügen, entfernen, sortieren; Hilfe-„?“ wieder da; kein Spendenlink
- Admin/Besitzer: sieht aus wie Pro, hat alle Pro-Funktionen, Zahlen und „Als Nutzer ansehen“ nur Kostenlos/Pro
- Pro-Karte blau statt gold, bessere Lesbarkeit im Dunkeln
- Werkzeug: design.py pruef findet Kästen ohne Abstand; 13 weitere Seiten prüfbar

### 01.01.2027 – v2.56 Korrekturen neues Design
- Kopfleiste bleibt beim Scrollen fest oben (keine Lücke, Inhalt scheint nicht durch) – auch auf Unterseiten
- Heute unten aufgeräumt: nur Monatsbericht; Spenden, Pro-Werbung, Anpassen und ? entfernt; Erste Schritte unten
- Ich wie Entwurf: Name, Pro-Karte mit Tagesverbrauch, 4 Kacheln, Anpassen (Hell/Dunkel, Farben, Sterne, Installieren), 3 Zeilen, Abmelden
- Farben: neue Teile folgen der gewählten App-Farbe, Sterne auch mit eigener Farbe
- Einrichtung: Fortschritt + großer „Nächster Schritt“ wie Entwurf
- Kalender sauber abgeschnitten, Listen-Farben kontrastreicher, Chat aus der Einrichtung mit Zurück-Pfeil
- Werkzeuge: design.py pruef findet durchsichtige/lückige Kopfleiste und Überlappungen, SHOT_W=375; zurueck.py kennt neuen Zurück-Knopf

### 01.01.2027 – v2.55 Neues Design + Tarife Kostenlos/Pro (Schritte 3–9)
- Heute: Wetter im Himmel, Zeitleiste „Dein Tag“, Zahlen Termine/To-dos/Hausaufgaben
- Assistent: Startseite mit Vorschlägen, Gesprächs-Knopf oben rechts, blaue Sprechblasen, Verlauf mit „Neuer Chat“-Knopf
- Gesprächsmodus hell mit Balken-Kreis, Stumm/Unterbrechen/Beenden
- Unterseiten: gleiche Kopfleiste wie oben, Stundenplan zeigt vorbei/läuft, Mitschrift-Knopf blau, Symbole blau
- Tarife: nur noch Kostenlos und Pro (früher Premium), altes Pro wird nicht mehr verkauft, Pro in Blau
- Gummi-Effekt beim Scrollen, Newsletter-Entwurf 2027-01-neues-design

### 01.01.2027 – v2.54 Neues Design Schritt 2: Cockpit
- Tabs unten: Heute · Assistent · Cockpit · Ich
- Neue Seite Cockpit: 6 Kacheln mit Stand, Schnell erreichbar, unten 12 weitere Funktionen mit Pro (Pro-Nutzer sehen ihre Pro-Kacheln)
- Einrichtung jetzt unter Ich (mit Zurück)

### 01.01.2027 – v2.53 Neues Design Schritt 1: einheitliche Kopfleiste
- Links runder Knopf (Profilbild, Zurück oder Verlauf), Titel links, rechts runder Knopf
- App-Logo in der App ausgeblendet
- Zurück oben links statt im Inhalt; Tab „Profil“ heißt jetzt „Ich“
- Glocke auf Heute öffnet die Mitteilungen

### 29.12.2026 – v2.52 Tastatur bleibt offen
- Tastatur schloss sich manchmal direkt beim Öffnen – jetzt gilt sie erst als zu, wenn sie vorher wirklich offen war

### 28.12.2026 – Gespräch: echte Google-Suche
- Live-Gespräch nutzt Googles eigene Suche direkt
- Falls Google das ablehnt: automatisch eigene Suche
- Termine, To-dos und letzter Chat sind beim Start bekannt

### 25.12.2026 – v2.51 Aktueller Standort
- Heute: Wetter zeigt den aktuellen Ort, wenn der Standort erlaubt ist
- Chat: bei Orts-Fragen geht der Standort (ca. 1 km gerundet) nur für diese Nachricht mit, nicht gespeichert
- Wetter-Seite rundet jetzt auch auf ca. 1 km; neue Erlaubnis-Frage
- Datenschutzerklärung ergänzt (Stand 2026-12-25)

### 25.12.2026 – v2.50 Schnellere Antworten im Chat
- Antwort erscheint Stück für Stück, während sie geschrieben wird (OpenAI und Gemini)
- Statt „Assisting…“ steht da, was die KI gerade tut (Wetter, Suche, Kalender …)
- Pro/Premium: bei normalen Fragen kürzer nachdenken, bei schweren gründlich
- Leerer Chat: erste Nachricht rutscht nicht mehr unter die Kopfleiste

### 25.12.2026 – v2.49 Warteliste für wartende Anmeldungen
- Anmeldung ohne Code wartet auf Freigabe → steht automatisch auf der Warteliste und sieht ihren Platz (aktualisiert sich selbst)
- Admin › Warteliste: Konten mit „Zulassen“/„Ablehnen“; „Nächste Person“ lässt Konten direkt zu, sonst Einladungscode
- Knöpfe: kleine Knöpfe wieder klein, Zweitknöpfe sehen überall wie Knöpfe aus

### 25.12.2026 – v2.48 Vorlesen repariert, schnellere Antworten
- Vorlesen: Ton wird beim Antippen freigeschaltet (iPhone blockierte das Abspielen), erster Satz sofort, Rest lädt währenddessen, Ersatz mit Gerätestimme
- Antworten schneller: mehrere Infos (z. B. Wetter + Termine) werden gleichzeitig geholt; Selbstkontrolle nur noch bei Rechnungen
- Admin › Auslastung: Antwortzeit im Chat (Durchschnitt + die 5 langsamsten mit Grund)

### 22.12.2026 – v2.47 Chat: Tab-Leiste kommt zuverlässig zurück
- iPhone: Tastatur weggewischt → Tab-Leiste wieder sichtbar (blieb vorher manchmal versteckt, man kam schwer aus dem Chat)
- Tipp auf die Nachrichten oder Wischen nach unten schließt die Tastatur
- Beim Tab-Wechsel und Zurückkehren in die App wird die Leiste immer zurückgesetzt

### 22.12.2026 – v2.46 Bessere KI für Pro und Premium
- Chat-Modell je Tarif: Kostenlos Flash-Lite, Pro Flash (OpenAI: mehr Nachdenken), Premium Flash + bei schweren Fragen das starke Modell (Gemini Pro bzw. GPT-5)
- Kostenbremse: KI-Budget je Premium-Konto (Standard 8 €/Monat), danach Flash – im Admin unter KI-Kosten einstellbar
- Kostenzählung rechnet mit dem wirklich genutzten OpenAI-Modell

### 22.12.2026 – v2.45 Kaufbeleg per E-Mail, „Mitschriften“ auf Heute
- Nach jedem Abo-Abschluss Kaufbeleg per E-Mail (Text + HTML): Abo-ID zum Kündigen hervorgehoben, Beleg-Nr., Datum, Leistung, Betrag, Zahlungsart, Steuerhinweis, Anbieter
- Auch beim Abschluss über ein PayPal-Abo (fehlte bisher) und beim kostenlosen Upgrade
- Heute: Schnellknopf „Aufnehmen“ heißt jetzt „Mitschriften“

### 22.12.2026 – KI versteht Fragen besser
- Neue Regeln „Verstehen, was ich meine“: Rückbezüge aus dem Chat ergänzen, Tippfehler/Abkürzungen/Spracheingabe richtig deuten, wahrscheinlichste Bedeutung wählen statt „verstehe nicht“
- Nur reine Plauderei mit kleinster Denkstufe – kurze Rückfragen wie „das zweite“ werden durchdacht
- Mehr Gesprächsverlauf: Kostenlos 12, Pro 20, Premium 24 Nachrichten

### 22.12.2026 – v2.44 Einheitliches YPA-Dunkelblau, alle Knöpfe gleich
- 143 Apple-Hellblau-Stellen durch YPA-Dunkelblau ersetzt (Dunkel-Modus: helles YPA-Blau für Schrift)
- Hauptknopf, Zweitknopf, Textknopf überall gleich gebaut
- Alle Zurück-Knöpfe mit demselben Pfeil, gleicher Größe und Farbe

### 22.12.2026 – v2.43 Support nach Tarif, Kauf-Fenster zeigt Funktionen
- Kostenlos & Pro: Support per E-Mail (Pro mit Vorrang, Betreff [Pro]); Premium: direkt in der App mit Vorrang + E-Mail
- Server lehnt In-App-Nachrichten von Kostenlos/Pro ab (Hinweis auf E-Mail); AGB §2/§2a angepasst
- Kauf-Fenster nach der Anmeldung: „Das ist drin“ – die wichtigsten Funktionen sichtbar, alle aufklappbar
- Tarif-Vergleich: neue Zeile „Support“

### 22.12.2026 – v2.42 Newsletter
- Häkchen bei der Registrierung (nie vorausgefüllt), Schalter im Profil, einmaliger Hinweis nach 7 Tagen bzw. für bisherige Nutzer
- Bestätigungs-Link per Mail, Abmelden mit einem Klick (auch direkt in Gmail/iPhone-Mail), Nachweis der Zustimmung
- Admin → Newsletter: Abonnenten, Entwürfe von Claude (app/newsletter/), Vorschau, Test an mich, langsamer Versand im Hintergrund (60/Std.)
- Erster Entwurf: Dezember-Neuerungen; Datenschutzerklärung Abschnitt 10a

### 22.12.2026 – v2.41 Privat-Konten umgestellt, Support-Mail in der App
- Alte Privat-Konten werden beim Öffnen automatisch zu „Berufstätig“; Privat-Pro behält „Eigene KI-Routinen“
- Profil → Hilfe & Kontakt: Zeile „Per E-Mail“ mit der Adresse aus den Anbieter-Angaben
- App-Mails: Leerzeichen im Server-Namen werden ignoriert

### 22.12.2026 – v2.40 Fehler aus der App-Prüfung behoben
- Verlauf: bei Störung Meldung mit „Nochmal versuchen“ statt endlosem Laden
- Wetter-Zeile auf Heute leichter antippbar (44 px)
- „aktiv“-Schild in der Einrichtung besser lesbar
- Gelöschtes Konto: Sicherungen werden sicher mitgelöscht, auch wenn gerade eine Sicherung läuft; Eltern-Mail-Test wartet länger

### 22.12.2026 – Eigene Domain möglich, alte Adresse leitet weiter
- Caddy: OLD_DOMAIN in der .env leitet die alte Adresse (z. B. DuckDNS) auf die neue Domain weiter
- Geprüft mit caddy adapt (mit und ohne alte Adresse)

### 22.12.2026 – App-Mails: weniger Spam-verdächtig
- App-Mails haben jetzt Datum, Absendername YPA, Message-ID und Kennzeichen „automatisch“

### 22.12.2026 – Passwort-Grenzen wieder wie vorher
- Anmelden mit Passwort: wieder 5 Versuche, dann 15 Minuten warten (Mail-Codes bleiben gelockert)

### 22.12.2026 – v2.39 Anmelden und Bestätigungs-Mails gelockert
- Anmelden: 10 falsche Passwörter, dann nur 5 Minuten warten (vorher 5 / 15 Min.)
- Codes per E-Mail: 10 pro Stunde (vorher 3–5), gelten 15 Minuten (vorher 5), 8 Eingabeversuche
- Bestätigungs-E-Mail erneut senden nach 30 Sekunden (vorher 2 Minuten), Eltern-Links 5 pro Stunde

### 22.12.2026 – v2.38 Modul Privatperson entfernt
- Fragen am Anfang: nur noch Schule, Ausbildung/Studium, Beruf
- Neue Konten wählen nur Schüler oder Berufstätig (plus Premium/Familie); Privat nicht mehr wählbar oder wechselbar
- Bestehende Privat-Konten laufen unverändert weiter

### 22.12.2026 – v2.37 Tour und Hilfe-Fragezeichen
- Neue Konten: Frage nach einer App-Tour (12 Schritte, Weiter oben rechts oder Tippen, Zurück oben links)
- App-Tour jederzeit unter Profil → Hilfe & Kontakt
- Verstecktes ? (Variante A) ganz unten auf Heute, Einrichtung, Profil, Admin und in den Fenstern – erklärt den Bereich

### 22.12.2026 – v2.36 Anmeldung: 4 Fragen, Empfehlung, Kauf am Schluss
- Nur noch 4 Fragen (Tätigkeit, Wobei helfen, Wunsch-Umfang, Herkunft)
- Vor der Anmeldung: Unsere Empfehlung + Anderes Modul wählen
- Nach der Anmeldung: Modul gesetzt, Gewähltes oben auf Heute, letzter Schritt nur Kaufen (unter 18: Link an Eltern)
- Zurück überall; Modul in den ersten 24 h vor dem Kauf noch änderbar

### 22.12.2026 – v2.35 Einrichtung und Profil als Pyramide mit Fenstern
- Einrichtung: 4 Zeilen öffnen Fenster, Anleitungen öffnen eigene Fenster (nichts klappt mehr auf)
- Profil: Dein Assistent, Hilfe & Kontakt, Über YPA & Rechtliches als Fenster
- Suche im Profil findet auch Einträge in Fenstern

### 22.12.2026 – v2.34 Admin-Heute: Umschalter Mein Tag | Admin
- Heute im Admin-Konto: Umschalter Mein Tag / Admin (merkt sich die Wahl)
- Admin: Übersicht, Braucht dich (nur was zu tun ist), alle Bereiche als Fenster – Updates ganz oben
- Profil → Administrator führt zur Admin-Seite auf Heute

### 21.12.2026 – v2.33 Listen löschen per Wischen + Werkzeug für Zurück-Pfeile
- Listen-Übersicht: nach links wischen → Löschen (Ersteller) bzw. Verlassen (Mitglied)
- Fehlertext Umbenennen/Einladen: mit Pro oder Premium
- Neues Werkzeug dev/zurueck.py prüft alle Zurück-Pfeile automatisch

### 21.12.2026 – v2.32 Upgrade-Wege und kürzere Tarif-Listen
- Heute bei Pro: eigener Balken Mehr mit Premium; Finanzen/Mitschrift öffnen direkt Premium
- Preise erst beim Bestellen (Heute, Einrichtung, Profil, Tarife vergleichen, Modul erweitern, Empfehlung)
- Premium-Liste 8 statt 22 Punkte, Pro-Liste je Modul 5–6 Punkte (neue Pro-Funktionen erscheinen automatisch)

### 21.12.2026 – v2.31 Tarife je Modul: Kostenlos · Pro · Premium
- Server-Sperren nach Tarif und Modul (Pro-Pakete erweitert, Licht kostenlos, Geräte Pro, Zeitpläne Premium)
- Heute: Pro-Hinweis für Kostenlos, Läuft für dich nur mit Pro-Teilen, Aufnehmen-Knopf nur Premium
- Einrichtung: Bereich Pro & Premium mit Schildern ab Pro/Premium
- Neue Seite Tarife vergleichen (Daten vom Server), Links in Profil, Pro, Premium, Erweitern
- Neu-Markierung nach Upgrade bis zum ersten Antippen
- Profil: Kontingent 30 ausführliche Antworten

### 21.12.2026 – Tarife Punkt 2: Sperren im Server
- Pro-Pakete je Modul erweitert: Schüler-Pro + Tagesplan, Ziele, Schulweg-Wächter; Beruf-Pro + Tagesplan, Abos & Fristen; Privat-Pro + Abos & Fristen; alle Pro + gemeinsame Listen, Monatsbericht, alle Home-Geräte
- Apple Home: kostenlos Licht (alle Module), Pro alle Geräte, Zeitpläne nur Premium; Admin-Schalter gilt weiter
- Neu: premium.feature(), feature_only(); Werkzeug dev/tarife.py prüft Pro-Extras direkt

### 21.12.2026 – v2.30 Schülerpreise −30 % + Premium-Jahresabo
- Schüler (Modul Schüler) zahlen 30 % weniger: Pro 7 €, Premium 14 €/Monat oder 126 €/Jahr; Eltern-Zahlung ebenso
- Premium-Jahresabo 180 € (15 € × 12): endet nach 12 Monaten von selbst, Erinnerung 14 Tage vorher, in den letzten 30 Tagen nahtlos verlängern
- Kasse: Umschalter Monatlich/Jährlich, Schülerpreis-Hinweis, Jahresabo-Text im Widerrufs-Häkchen (wird als Nachweis gespeichert)
- Wertersatz beim Widerruf rechnet beim Jahresabo mit 365 Tagen; AGB §5/§6 ergänzt (Stand 21.12.2026)

### 21.12.2026 – v2.29 Heute: Ziele in „Läuft für dich“, E-Mails als letzter Balken
- Ziele als erste Zeile in „Läuft für dich“ (nicht mehr unter „Mehr“)
- E-Mails steht immer als unterster Balken in „Dein Tag“, direkt über „Mehr“

### 21.12.2026 – v2.28 Heute: Balken „Läuft für dich“
- Ganz unten auf Heute ein aufklappbarer Balken mit Abos & Fristen, Routinen & Beobachtungen, YPA meldet sich von selbst (Zeit gespart bleibt nur in der Einrichtung)
- Heute-Daten zählen Routinen/Beobachtungen und liefern die Melde-Einstellungen mit (ohne KI)

### 21.12.2026 – v2.27 Morgenbrief in „Heute steht an“
- Heute: Balken „Heute steht an“ zeigt „☀️ Morgenbrief“, wenn er heute kam
- Seite „Heute steht an“: Morgenbrief ganz oben (eingeklappt, „Ganz lesen“), sonst wann er kommt + „Jetzt ansehen“
- Neu: /app/api/premium/brief/now, gesendeter Brief wird gespeichert

### 21.12.2026 – v2.26 Licht: Szenen direkt entfernen
- Seite „Licht“: rotes ✕ neben jeder Szene, mit Rückfrage

### 21.12.2026 – v2.25 Nicht stören: Zeiten erklärt + Banner im Testkonto
- Automationen-Liste zeigt bei jeder Uhrzeit wofür (Schlafen gehen, Aufstehen, Schule beginnt/aus)
- Schlafenszeit geändert: gelber Hinweis, welche iPhone-Automation umzustellen ist, neue Zeile markiert
- Erinnerung im Testkonto: Banner auf die Geräte des Besitzers, wenn das Testkonto selbst keins hat

### 21.12.2026 – v2.24 Licht für Premium + Erinnerungen im Testkonto
- Gäste mit Apple Home: Kachel „💡 Licht“ auf Heute, Seite „Licht“ mit Szenen, Einrichtung › Premium › Zuhause
- Admin-Testkonten bekommen ihre selbst angelegten Erinnerungen (vorher übersprungen)
- Erinnerungen-Seite: vergangene, noch offene Erinnerung als „überfällig“ markiert

### 21.12.2026 – v2.23 Uhrzeit-Rad: drehen durch Wischen
- Rad folgt dem Finger direkt – langsam wischen = Zahl für Zahl, schnell wischen = mit Schwung weiter, rastet immer ein
- Antippen dreht zur Zahl; Mausrad/Trackpad am Computer geht auch
- Gilt für alle Uhrzeit-Räder (Nicht stören, Bus & Bahn)

### 21.12.2026 – v2.22 Uhrzeit-Rad rastet zuverlässig ein
- Rad für Uhrzeiten (Nicht stören, Bus & Bahn) springt nach dem Loslassen immer auf die nächste Zahl – auch auf dem iPhone
- Gespeichert wird genau die Zahl in der Mitte; Antippen einer Zahl dreht das Rad dorthin
- Schritt-Nummern auf „Nicht stören“ im dunklen Design besser lesbar

### 21.12.2026 – v2.21 Einrichtung nach Pyramiden-Prinzip
- Oben „Als Nächstes“: Fortschritt + die 3 wichtigsten offenen Schritte (Tippen klappt den passenden Block auf)
- Darunter aufklappbare Balken: Verbindungen, iPhone & Kurzbefehle, Premium (Persönlich/Automatisch/Übersichten), Apple Home & Wünsche
- Neu: Morgenbrief-Einstellungen (an/aus, Weckzeit, Uhrzeit, Tage, Inhalte) und Seite Routinen & Beobachtungen
- Abos & Fristen und Zeit gespart sind jetzt erreichbar

### 21.12.2026 – design.py gliederung
- Neuer Modus: Seite als kurze Text-Gliederung (Abschnitte, Klapp-Balken, Zeilen) statt Bild

### 21.12.2026 – Prüfung Premium-Einrichtung + Werkzeug erreichbar.py
- dev/erreichbar.py: zeigt, ob man von einer Seite zu einer Funktion kommt (Weg, Aufrufer, Zeile → Funktion)
- Lücken der Premium-Einrichtung in OFFEN.md eingetragen

### 21.12.2026 – v2.20 Erinnerungen direkt in der App
- Neue Seite „Erinnerungen“: anlegen (Heute/Morgen/Datum/In 1 Std., Uhrzeit, Wiederholen), kommende ansehen und löschen
- Eintrag „Erinnerungen“ auf Heute mit der nächsten Erinnerung
- Ohne KI – kostet keine Nachricht; sieht in jeder Stufe (Kostenlos, Pro, Premium) und hell/dunkel wie der Rest der App aus

### 21.12.2026 – Arbeitsweise: erst Werkzeuge, dann Arbeit
- Feste Regel in CLAUDE.md und Copilot-Regeln: vor teuren Aufgaben zuerst sparsame Werkzeuge bauen
- wo.py -k [muster]: Grenzen und Einstellwerte mit Kommentar finden statt grep

### 21.12.2026 – Bundesliga & Suche: vergangene Spieltage ohne KI
- Fußball-Ergebnisse, Tabelle und nächste Spiele direkt von OpenLigaDB (kostenlos, ohne KI, auch im Sprachmodus)
- Internetsuche kennt das heutige Datum: „letzte/gestern“ wird richtig gesucht
- Ausweich-Suche sucht mit Stichworten statt dem ganzen Satz
- Neues Werkzeug dev/kapazitaet.py: Wie viele Leute die App gleichzeitig nutzen können

### 21.12.2026 – v2.19 Erinnerungen ohne KI, Knöpfe unter Erinnerungen
- „Erinnere mich morgen um 8 an Mathe“, „in 20 Minuten …“, „jeden Montag um 7 …“ werden ohne KI angelegt
- Antworten ohne KI (Erinnerung, erledigt, Wecker, Uhrzeit …) zählen nicht mehr als Nachricht – auch nach dem Tageslimit
- Unter jeder Erinnerung Knöpfe „✅ Erledigt“ und „⏰ In 10 Min nochmal“; Knöpfe von YPA-Nachrichten erscheinen jetzt auch in der App
- Admin: größere Tippfläche bei „Testkonto neu starten“
- Test-App (dev/server.py) beantwortet Sätze ohne KI wie der echte Server

### 21.12.2026 – design.py: Admin-Seite ohne 403
- design.py öffnet die Admin-Seite automatisch als Besitzer, alle anderen Seiten als Gast (--wer ändert das)
- pruef ohne Seiten prüft jetzt auch die Admin-Seite

### 19.12.2026 – v2.18 Weniger Last bei der Sprachfunktion, Auslastung im Admin
- Admin → Auslastung: warum der Server als ausgelastet galt (KI-Limit, Prozessor, Warteschlange) mit Uhrzeit und Anzahl
- Google-Limit beim Abschreiben, bei der Stimme und der Suche löst keinen ausgelastet-Hinweis mehr aus; Hinweis nur noch 60 statt 180 Sekunden
- Live-Gespräch: Ton alle 40 ms und als Bytes statt Text (halb so viele Nachrichten, ein Drittel weniger Daten)
- Kostenlose Konten: Mikrofon im Chat schreibt auf dem Gerät ab statt über Google (sonst wie bisher Aufnahme)

### 19.12.2026 – Internetsuche immer über Google
- Auch wenn OpenAI antwortet, sucht YPA über Google (nur die Suchfrage, mit Gemini-Schlüssel)
- Bei Überlastung Ersatzmodelle, danach Wikipedia/News wie bisher
- Datenschutz: Empfänger Google (Internetsuche) im OpenAI-Betrieb
- Tests: OpenAI-Einstellung bleibt nicht mehr für spätere Tests an (Ursache der zufällig roten Tests)
- test.py meldet Testdateien, die es nicht gibt

### 19.12.2026 – Gespräch: Internetsuche und Wissen
- Live-Gespräch hat eigene Funktion internet (Google-Suche, schnell)
- YPA kennt beim Start Termine der letzten 2 und nächsten 6 Wochen, offene To-dos und den letzten Chat

### 19.12.2026 – v2.17 Gespräch: kleinere Tonpakete + Messung der Antwortzeit
- Mikrofon schickt alle 20 ms statt 100 ms (spart bis zu 80 ms)
- Server misst die Zeit vom letzten gesprochenen Ton bis zur ersten Antwort-Stimme (im Log)

### 19.12.2026 – v2.16 Gespräch in Echtzeit (Gemini Live), nur Premium; Aufnehmen-Knopf klarer
- Stimme wird live gestreamt – Antwort ohne Aufnehmen/Abschreiben/Vorlesen nacheinander, Unterbrechen möglich
- Lange Gespräche: Sitzung wird bei Google-Zeitlimit nahtlos erneuert, Antworten dürfen lang sein
- YPA kann im Gespräch To-dos, Termine, Wetter usw. über den normalen Assistenten erledigen
- Gesprächs-Knopf nur bei Premium; 90 Min/Tag für Nutzerkonten
- Ersatzweg ohne Hänger: Mikrofon bleibt an, Warteschlange geht weiter, längere Sätze
- Mitschrift: Mikrofon-Symbol und „Aufnahme starten“ im roten Knopf

### 19.12.2026 – v2.15 Listen für alle: Einkaufs- und Wunschliste, Ideen vom Assistenten
- Kostenlos und Pro: eine Einkaufsliste geschenkt, eine Wunschliste dazu – nicht umbenennen, nicht einladen
- Premium: beliebige eigene Listen, umbenennen und einladen
- Wunschliste: Ideen passend zu Interessen und Hobbys (höchstens 1x pro Woche von selbst)
- Gerichte nur bei der Einkaufsliste

### 19.12.2026 – v2.14 Gespräch: echte Stimme schneller, laut ohne Lautstärke-Taste, kein falsches „ausgelastet“
- Erste Stimme kommt direkt mit der Antwort (eine Runde weniger)
- Google-Stimme: ein Versuch ohne Wartepausen (vorher bis 17 s), Fehler gelten nicht mehr als Server-Überlastung
- Mikrofon wird beim Sprechen freigegeben -> iPhone spielt laut über den Lautsprecher
- Zeitmessung im Server-Log (Antwort/Stimme)

### 19.12.2026 – v2.13 Gespräch: YPA antwortet mit Stimme, Gespräche im Verlauf
- Stimme: erster Satz sofort, Rest wird nebenbei geholt; bei Fehler/Stille spricht die Gerätestimme
- Ton wird beim Tippen freigeschaltet und nach der Mikrofon-Freigabe wieder angestoßen
- Vorlesen zählt nur einmal pro Antwort und nur, wenn es geklappt hat (Limit 80/Tag)
- Jedes Gespräch ist ein eigener Chat, im Verlauf unter „Gespräche“; danach zurück in den Hauptchat

### 19.12.2026 – v2.12 v2.12: App öffnet nur auf Heute – Wecker-Frage im Chat
- Kein automatisches Fenster „Dein Schulwecker“ mehr beim Öffnen
- Assistent fragt einmal im Chat (tagsüber) mit Knöpfen 20/30/45 Minuten
- Antwort wird sofort gespeichert und für jeden Schulwecker genutzt

### 18.12.2026 – v2.11 v2.11: Heute schlicht und übersichtlich
- Große Zahlen-Kacheln, Schnellzugriff (To-do, Termin, Aufnehmen, A nach B)
- Als Nächstes, Dein Tag, Mehr als Kacheln; ruhige natürliche Farben; Wecker aus = grau
- Anpassen (Ausblenden/Sortieren) bleibt erhalten; Mitschrift-Symbol behoben

### 18.12.2026 – v2.10 v2.10: Finanzen im minimalen Design (Blau)
- Große Zahl, runde Knöpfe, schlichte Listen im App-Blau
- Geld eintragen, Sparen (mit Fortschrittskreisen) und Abos im gleichen Stil, auch dunkel

### 18.12.2026 – v2.09 v2.09: Mitschrift (Premium)
- In der App aufnehmen, Stücke werden sofort abgeschrieben (Ton nicht gespeichert)
- Zusammenfassung + To-dos zum Übernehmen, Abfragen im Chat, ganzer Text
- Heute-Balken Mitschrift

### 18.12.2026 – v2.08 v2.08: Geschenke-Helfer mit Wischen (Premium)
- Bald Geburtstag aus dem Kalender, Budget pro Person
- Ideen vom Assistenten, → wischen = auf die Geschenkliste, ← wischen = weg
- 14 Tage vorher Mitteilung mit Ideen, Heute-Balken

### 18.12.2026 – v2.07 Schulweg-Wächter
- A nach B: „Meine Wege“ mit Schulweg (Premium) – Status, Tage, Prüfen ab, Melden ab, Rückweg
- Meldet sich nur bei Ausfall/Verspätung mit Alternative; plant abends den Weg für morgen
- Heute: A-nach-B-Balken zeigt den Schulweg (kein eigener Balken)

### 18.12.2026 – v2.06 Taschengeld & Gehalt
- Finanzen: regelmäßiges Geld (Taschengeld, Gehalt, Nebenjob) wöchentlich oder monatlich eintragen
- YPA bucht es am Zahltag automatisch auf den Kontostand und rechnet die Monats-Einnahmen selbst aus
- Auch im Chat: „50 € Taschengeld am 1.“

### 18.12.2026 – v2.05 Wecker-Kontrolle
- Neu geplanter Schulwecker klingelt frühestens 5 Min. nach der Kontrolle
- Fällt die 1. Stunde erst nach der Kontrolle aus: Mitteilung 5 Min. vor dem Wecker

### 18.12.2026 – v2.04 Schulwecker automatisch
- Schulwecker für alle Konten an: rückwärts geplant (1. Stunde → Schulweg → Fertigmachen)
- Ab 20:00 am Vorabend steht der Wecker fest; spätere Abfrage prüft Untis frisch und plant nur bei Ausfall der 1. Stunde neu (mit Nachricht)
- Einmalige Frage nach der Fertigmachzeit auf Heute
- Kurzbefehl-Anleitung: Automation 20:00 + zweite Automation 10 Min. vor dem Wecker

### 18.12.2026 – v2.03 Code-Feld robuster
- Hinweis „Ohne Einladungscode …“ entfernt
- Code-Feld bleibt beim Zurückkommen aus der Mail-App oben (auch ohne Neuladen)
- Passwort vergessen: Code-Feld kommt nach dem Neuladen wieder und schließt sich nach 5 Minuten

### 18.12.2026 – v2.02 Code-Eingabe bleibt offen
- Nach Wechsel in die Mail-App: zurück direkt ins Code-Feld (Anmelden und Registrieren), ohne neu auszufüllen
- E-Mail-Codes gelten 5 Minuten; nach 5 Minuten schließt sich das Code-Feld
- Registrieren: klarer Hinweis, dass der Einladungscode optional ist und nur vom Admin kommt

### 18.12.2026 – v2.01 Kurzwege zur Einrichtung
- Hinweise auf Heute springen direkt zur passenden Stelle (Wohnort, Wecker, E-Mails, Untis, Mitteilungen)
- „Neuer Link“ steht nur noch einmal in der Einrichtung

### 18.12.2026 – v2.00 A nach B: Standort
- Start wird bei jedem Öffnen neu per Standort bestimmt (nicht mehr dauerhaft Zuhause)
- Mehr Zeit für die Standort-Abfrage, Anzeige „Standort wird gesucht“

### 18.12.2026 – v1.99 Siri entfernt
- Siri-Funktion, Anleitung und Admin-Vorlage aus der App genommen
- Siri-Endpunkt entfernt, Punkt in OFFEN.md

### 18.12.2026 – v1.98 Musik wieder entfernt
- Musik-Balken, Mini-Player und Musik-Endpunkte wieder aus der App gelöscht (Verbindung zu Spotify/Apple Music nicht umgesetzt)

### 18.12.2026 – v1.97 Musik nur Premium
- Musik-Balken, Dienste und Steuerung nur mit Premium; kostenlose Konten sehen das Premium-Fenster

### 18.12.2026 – v1.96 Musik-Leiste und Musik-Balken
- Mini-Player aus Glas: zu nur Cover unten links, Tippen rollt aus, Tippen daneben schließt nur die Leiste; überall außer im Assistenten-Chat
- Einrichtung: Balken Musik mit eigenem Fenster für Spotify/Apple Music und aufklappender Anleitung (Verbinden folgt)

### 18.12.2026 – v1.95 A nach B neu
- Neues Layout: Von/Wohin-Karten, Verbindung als Linie mit Stationen, Nehmen/Teilen
- Schnellwahl (Zuhause, Schule, Favoriten) nur als Leiste über der Tastatur, wischbar
- Uhrzeit-Zeile mit aktueller Zeit, Abfahrt/Ankunft/Jetzt, Glas-Fenster zum Einstellen
- Start automatisch = nächste Haltestelle am Standort (sonst Zuhause); Abfahrtstafel einer Haltestelle

### 18.12.2026 – v1.94 Heute aufgeräumt
- Heute steht an: nur noch Anzeige (Tag nach Uhrzeit, nichts hinzufügen)
- Termine und To-dos als zwei getrennte Balken
- Listen ohne Meine To-dos
- Abos & Fristen von Heute entfernt (Abos weiter über Finanzen)

### 18.12.2026 – v1.93 Preise schätzen statt Links
- Wunsch-/Geschenklisten: Button Assistent fragen – Preise und günstigster Shop per Internet-Recherche im Hintergrund, keine Portal-Links mehr
- Einkaufsliste: geschätzte Preise aus gescannten Belegen (Artikel, Markt, Preis), Angebots-Hinweis, grobe Startwerte
- Chat-Werkzeug fin_buchen merkt sich Beleg-Positionen

### 18.12.2026 – v1.92 Finanzen und Wünsche
- Neuer Balken Finanzen (Premium): Kontostand, Monatsplan, Beleg/Überweisung per Foto im Chat, Sparkonten + ein Investment-Konto, Sonstiges, Abos
- Listen: Wunschlisten und Geschenklisten mit Preisen, Budget und Preisportal-Links, Einkaufsliste mit Tipp-Karte
- Neue Datei finanzen.py, Chat-Werkzeug fin_buchen, Datenschutztext erweitert

### 18.12.2026 – Sparsame Werkzeuge: start.py, lies.py, hoch.py
- start.py: Sitzungsbeginn in einem Schritt (Branch, Version, Tests, In Arbeit)
- lies.py: nur Überschriften, einen Abschnitt oder Zeilen einer Datei zeigen
- hoch.py: sicher hochladen mit Datenschutz-Prüfung, Tests, Einmischen, ohne force
- Regel: Werkzeuge statt normaler Befehle, fehlende Werkzeuge selbst bauen

### 18.12.2026 – Zusammenarbeit mit Kollegen
- Startnachricht für neue Sitzungen auf dem zweiten Konto (docs/KOLLEGE-START.md)
- Gemeinsame Anleitung: Regeln für zwei Personen, Besitzer entscheidet über Server, Zugangsdaten, Zahlungen

### 18.12.2026 – Copilot-Anleitung: gemeinsam mit Claude arbeiten
- Gemeinsame Regeln in .github/copilot-instructions.md
- Stand (Version, Tests, letzte Änderungen) wird automatisch eingetragen (fertig.py + Aktion stand.yml)
- Copilot-Umgebung mit Tests, Test-App und Screenshots (copilot-setup-steps.yml)

### 18.12.2026 – v1.91 Wetter: Orte suchen, wischen, Standort
- Lupe oben im Wetter: Orte suchen, hinzufügen, entfernen (bis 10)
- Wischen zwischen Orten wie beim Kalender, Punkte zeigen die Seite
- Erste Seite ist der aktuelle Standort – die App fragt vorher, Standort wird nicht gespeichert
- Datenschutz um Standort ergänzt

### 18.12.2026 – v1.90 Heute steht an, Wetter-Himmel, direkt hinzufügen, neue Symbole
- Balken Heute steht an ganz oben in Auf einen Blick
- Wetter-Seite: Hintergrund je Wetterlage, eigene Wetter-Bilder, Mond nachts
- To-dos, Abos & Fristen und Ziele direkt auf der Seite eintragen
- Kopfleiste: Profilbild links, Logo größer; Lade-Kreis mittig
- 29 neue Symbole, alle Symbole mit leichter Füllung

### 18.12.2026 – v1.89 Sternenhimmel: ein großes festes Bild
- Sterne bleiben beim Scrollen stehen, auf allen Seiten und in Fenstern
- Ein Bild statt vieler Elemente – schont den Akku

### 18.12.2026 – v1.88 Kalender ohne Apple: Termine per Screenshot übertragen
- Nutzerkonten: eigener App-Kalender im Tresor statt iCloud-Verbindung (Admin und alte Verbindungen bleiben)
- Einrichtung → Kalender → Jetzt einrichten öffnet den Chat „Kalender übertragen“
- Assistent liest Monats-Screenshots, zeigt Vorschau, trägt nach OK ein
- Serien: wöchentlich, alle 2 Wochen, monatlich (Tag oder n-ter Wochentag), jährlich – aus zwei Monaten erkannt

### 18.12.2026 – v1.87 Über dich, Benachrichtigungen, Einrichtung offen/eingerichtet, Sternenhimmel überall
- Benachrichtigungen: Schritte weg, Ein/Aus, Test nur vom Home-Bildschirm
- Einrichtung: Noch offen oben, Eingerichtet eingeklappt
- Sternenhimmel für Premium auf allen Seiten
- Über dich: Wohnorte (2), Schule, Arbeit, Klasse, Hobby mit Haltestellen
- Kostenlos bekommt das Premium-Layout (Farben bleiben)

### 18.12.2026 – v1.86 Name auf dem Home-Bildschirm: Assistent
- Seitentitel und Manifest-Name heißen jetzt Assistent (Lesezeichen und Home-Bildschirm)

### 18.12.2026 – v1.85 Nicht stören für alle + Passwort-Auge
- Profil → Mitteilungen → Nicht stören: Schalter, Schule aus Untis, Schlafenszeit mit Uhrzeit-Rad, Kurzbefehle Fokus-An/-Aus mit einem Tipp, Uhrzeiten zum Abhaken
- Jedes Konto hat eigenen Fokus-Link (/api/focus/state mit eigenem Token)
- Admin: Kurzbefehl-Vorlagen für Fokus-An und Fokus-Aus
- Alle Passwortfelder verdeckt, Auge daneben zeigt/verbirgt

### 18.12.2026 – v1.84 Nicht stören auch offline
- Anleitung neu: zwei Kurzbefehle Fokus-An / Fokus-Aus – erst schalten, dann beim Server nachfragen; ohne Internet bleibt das Geschaltete
- README 10 angepasst

### 18.12.2026 – v1.83 Anmeldung & Sicherheit im Testkonto sichtbar
- Bereich fehlte beim Ansehen eines Testkontos (Server lehnte ab, App zeigte still nichts) – jetzt Hinweis statt Leere, Fehler werden angezeigt

### 18.12.2026 – v1.82 Passkey & Code bei neuen Geräten
- Passkeys (Face ID/Touch ID): erstellen unter Profil → Konto → Anmeldung & Sicherheit, Anmelden mit Passkey auf der Login-Seite (app/passkey.py, ohne Zusatz-Paket)
- Neues Gerät: nach dem Passwort zusätzlich 6-stelliger E-Mail-Code (an/aus im Konto, aus nur mit Passwort)
- Bekannte Geräte per Cookie ypa_dev; Konto löschen entfernt Passkeys/Geräte

### 18.12.2026 – v1.81 Profil neu
- Konto-Karte oben (eigene Konto-Seite mit Bild, Name, E-Mail, Passwort, Zahlungsmittel, Zahlen), Abo-Karte mit Erweitern/Upgrade
- Vier Schnellschalter: Hell/Dunkel, Mitteilungen, App-Design, Sterne bzw. Installieren – mit Symbolen und Status
- Reihenfolge: Mitteilungen, Dein Assistent, Hilfe (mit Läuft alles?), Über YPA, Datenschutz & Rechtliches

### 18.12.2026 – v1.80 Heute anpassen
- Knopf Anpassen ganz unten: Balken wackeln, nach links wischen = ausblenden, gedrückt halten und ziehen = verschieben (folgt dem Finger)
- Ausgeblendete Balken mit + wieder einblenden, Fertig speichert (auch geräteübergreifend)

### 18.12.2026 – v1.79 Hinweis-Blase, Kacheln, Wecker
- Hinweis-Blasen: langer Text bleibt in der Blase (überall), Chat-Knöpfe ebenso
- Termine/To-dos/Wecker-Kacheln führen direkt in die Fenster, Wecker in den Chat mit vorbereiteter Eingabe; Wecker-Balken entfernt, Kachel zeigt Kein Wecker
- Klick-Test aller Knöpfe: Wecker-Kachel-Fehler behoben; Begleiter-Nachrichten im Chat Unterwegs

### 18.12.2026 – v1.78 A nach B mit Begleiter
- Suche mit Haltestellen-Vorschlägen, Schnellwahl (Zuhause, Schule, eigene Ziele), Fahrplan der Deutschen Bahn
- Zeit im Glas-Fenster mit Drehrädern (24 Std.), Abfahrt/Ankunft, Heute/Morgen/Datum
- Umstiege mit Gleiswechsel, Fußweg und Umstiegszeit; knappe Umstiege markiert
- Begleiten: Mitteilungen zum Losgehen, Bist-du-drin-Frage, Umstieg mit Gleis, Verspätungen/Ausfälle (alle 2 Min abgeglichen), andere Verbindung

### 18.12.2026 – v1.77 Wetter, Listen, Lernplan auf Heute
- Wetter-Balken + Wetter-Seite (stündlich, 5 Tage, Tipps), 30 Min zwischengespeichert
- Anstehend heißt jetzt Termine & To-dos, Listen als eigener Balken
- Lernplan: Woche, Einheiten mit Uhrzeit, Klausur-Countdown, Für Klausur planen

### 18.12.2026 – v1.76 Schneller Start, flüssiger Kalender
- App startet sofort aus dem letzten Stand (Profil-Daten, Heute, App-Hülle aus dem Speicher), Neues lädt im Hintergrund
- Einrichtung und Profil werden nach dem Start vorgeladen, Abfragen laufen gleichzeitig statt nacheinander
- Kalender: Monat folgt beim Wischen dem Finger, weiches Einrasten, Nachbarmonate vorbereitet

### 18.12.2026 – v1.75 App-Design anpassen, Modul erweitern mit ganzen Ansichten
- Persönlich & Darstellung: App-Design anpassen mit 12 Farben (YPA-Design empfohlen), wirkt auf Knöpfe, Symbole, Überschriften, Hintergrund und Chat-Blasen
- Modul erweitern zeigt die ganzen Tarif-Karten (Pro, Premium, Familie) mit allem Inhalt

### 18.12.2026 – v1.74 Name ändern repariert
- Profil: Name ändern ging nicht mehr (suchte alte Konto-Seite) – behoben

### 18.12.2026 – v1.73 Privatperson Licht, Profil aufgeräumt, kein blauer Rand
- Blauer Rand beim Tippen überall entfernt
- Privatperson kostenlos: Licht über Apple Home; Privat-Pro: Apple Home komplett mit Zeitplan und geteilte Listen
- Profil: Aktuelles Abo entfernt (Infos zum Abo im Premium/Pro-Fenster), Was dein Assistent kann im Kasten, YPA & Unterstützer über Rechtliches
- App & Benachrichtigungen von Einrichtung ins Profil unter Mitteilungen

### 17.12.2026 – v1.72 Nutzer-Bereich, App offen oben, Pausieren
- Bereich Nutzer unter Updates: Neue Anmeldungen (immer antippbar, App-offen-Schalter oben, neue Nutzer mit Kauf-Wert) und Aktive Nutzer
- Aktive Nutzer: Filter Verbrauch, Abo, Inaktiv, Pausiert; KI-Verbrauch pro Nutzer und Monat
- Nutzer pausieren: kommt nicht in die App, Daten bleiben

### 17.12.2026 – v1.71 Kennenlern-Umfrage, Tarif-Empfehlung, App offen
- 9 Fragen vor der Registrierung (blaues Sterndesign), dann Konto erstellen
- Nach der Anmeldung immer Tarif-Empfehlung inkl. Pro
- Admin: Schalter App offen (ab Kauf-Wert 30 sofort, sonst nach 3 Min.), Kauf-Wert bei Anfragen, Woher kommen die Leute
- Leerer Glas-Balken oben auf der Anmeldeseite entfernt

### 17.12.2026 – v1.70 Chat-Blasen nicht durchsichtig
- Antwort-Blasen im dunklen Modus (Premium/Pro) haben festes Dunkelblau statt Transparenz

### 17.12.2026 – v1.69 Premium-Sternenhimmel
- Premium: hellblaue Sterne leuchten auf (hell: blau), selten eine Sternschnuppe
- Nur auf den 4 Hauptseiten, hinter allen Inhalten, scrollt mit
- Darstellung: Sternenhimmel An/Aus

### 17.12.2026 – v1.68 Suchleisten im Glas-Look, Fehler-Hinweis im Chat
- Alle Suchleisten sehen aus wie das Chat-Eingabefeld (Glas, Transparenz-Regler gilt mit)
- Überall steht nur noch Suchen
- Unter manchen längeren Antworten klein: Dein Assistent kann Fehler machen

### 17.12.2026 – v1.67 Assistent, Glas-Blasen, Glas-Transparenz, Kontosuche
- Chat heißt jetzt Assistent (Leiste, Titel, Eingabefeld)
- Eingabe ohne Balken: Plus, Feld, Mikrofon, Sprechen je eigene Glas-Blase
- Darstellung: Regler Glas-Transparenz mit Vorschau im Chat-Look
- Admin: Suche nach Name/E-Mail in den Kontolisten

### 17.12.2026 – v1.66 Roter Rand oben entfernt
- Fehler-Banner ist versteckt komplett unsichtbar (auch mit iPhone-Notch)

### 17.12.2026 – v1.65 Abgelehnte Konten werden gelöscht, Fehler von oben
- Ablehnen löscht Konto und Daten, gleiche E-Mail kann neu registrieren
- Anmeldung mit altem Passwort erklärt die Ablehnung
- Roter Fehler-Banner oben bei Anmeldung/Registrierung

### 17.12.2026 – Kauf-Bestätigung per E-Mail mit Abo-Nummer
- Erwachsene bekommen nach dem PayPal-Kauf eine E-Mail mit Abo-Nummer zum Kündigen
- Bei Minderjährigen geht die Bestätigung nur an die Eltern
- Kündigungs-Weg in allen Texten: Profil → Rechtliches → Verträge hier kündigen

### 17.12.2026 – v1.64 Heute: Spendenblock klappt beim zweiten Antippen wieder zu
- Heute: YPA unterstützen klappt den Block beim erneuten Antippen wieder zu

### 17.12.2026 – v1.63 Heute: Spendenknopf bleibt dezent
- Heute: YPA unterstützen bleibt als kleiner Knopf, beim Antippen klappt der Block darunter auf

### 17.12.2026 – v1.62 Erklärtexte weg, Spenden auf Heute, Profil-Feinschliff
- Erklärtexte unter Balken in Profil und Einrichtung entfernt
- Heute: YPA unterstützen klappt die Spendenkarte an derselben Stelle auf
- Chat: Symbol im leeren Chat nicht mehr hinter der Leiste
- Profil: Dein Assistent als ein Block, YPA & Unterstützer über Status

### 17.12.2026 – v1.61 Hauptchat, Suche, Profil aufgeräumt
- Hauptchat: beim Öffnen dort, beim Schließen sortieren sich eindeutige Themen in ihre Chats
- Verlauf: Suche über alle Chats (fest unten), Erklärtexte weg
- Stundenplan: einstellbar, ab wann der nächste Schultag kommt
- Einrichtung: Wünsche ans Team als Balken mit Erklärung
- Profil: Dein Konto, Modul erweitern, Persönlich & Darstellung, YPA meldet sich unter Mitteilungen

### 17.12.2026 – v1.60 Kalender-Feinschliff und Heute aufgeräumt
- Kalender: Kopf mit Monat, Heute-Knopf, kürzere Wochen, farbige Termine, +N bei vollen Tagen
- Heute: Licht unter Wecker, Dein Tag und Zeit gespart entfernt, unten nur noch 4 Knöpfe

### 17.12.2026 – v1.59 Monats-Kalender unter Anstehend
- Kalender mit echten Terminen und Kalenderfarben, Wischen = Monat wechseln
- Vergangene Termine grau durchgestrichen, Tag antippen = Termine des Tages
- Einstellungen: Termin selbst hinzufügen, Anzahl Tage oben (Standard heute + 3)
- Neue Endpunkte /app/api/calendar/month, names, add

### 17.12.2026 – v1.58 Home-Bildschirm: oberer Rand nicht mehr verblasst
- Als Home-Bildschirm-App sitzen die Glas-Leisten 18 px unter der Statusleiste, damit der iOS-Verlauf ihren Rand nicht weichzeichnet (Browser unverändert)

### 17.12.2026 – v1.57 Eltern-Sicherheit
- Eltern-Adresse fest; Ändern nur mit Code an die bisherige Eltern-Adresse
- Keine Wegwerf-Adressen und keine Adressen von Konten unter 18 als Eltern-Adresse (gleiche Eltern für Geschwister ok)
- Eltern bezahlen nur mit PayPal (ab 18), PayPal-Adresse als Nachweis
- Eltern bekommen Kündigungs-Bestätigungen immer mit

### 17.12.2026 – Mail-Versand im Protokoll sichtbar
- Jede App-Mail schreibt eine Zeile ins Server-Protokoll (Empfänger gekürzt, Code ausgeblendet) – Fehler nennen den Empfänger

### 17.12.2026 – v1.56 Einladungs-Abfrage: Hintergrund zeigt Anmelde-Seite
- Hinter der Abfrage beim Einladungslink steht jetzt die Anmelde-Seite statt einer leeren Fläche

### 17.12.2026 – v1.55 Einladungslink trotz Anmeldung nutzbar
- Wer schon angemeldet ist und einen Einladungslink öffnet, wird gefragt: „Abmelden & neues Konto“ oder „Angemeldet bleiben“ (Link unverändert)

### 17.12.2026 – v1.54 Admin: Knopf für App-Mails (Absender)
- Im Administrator-Bereich neuer Abschnitt „App-Mails“ mit Status und direktem Knopf zum Absender-Formular

### 17.12.2026 – v1.53 E-Mail-Codes + Eltern bezahlen für Minderjährige
- 6-stelliger Code per E-Mail bei Anmeldung, Passwort ändern und Konto löschen (nur wenn Mail-Versand eingerichtet)
- Unter 18: Feld für Eltern-E-Mail bei der Anmeldung, Eltern bekommen kurze Info
- Kauf unter 18: Link an Eltern; Seite /eltern/zahlen (kostenlos freischalten oder PayPal/Karte), Eltern sind Vertragspartner, Kündigen mit Eltern-E-Mail
- AGB § 8 und Datenschutz Nr. 13 angepasst (Stand 2026-12-17)

### 17.12.2026 – v1.52 App-Mails über eigenen Absender
- Admin → ‚App-Mails (Absender)‘: SMTP-Dienst (z. B. Brevo) mit noreply@… eintragen, wird vorher geprüft und verschlüsselt gespeichert
- Codes, Bestätigungen und Warteliste-Mails gehen dann über diesen Absender, sonst wie bisher über Gmail

### 17.12.2026 – v1.51 Fix: Rand der Glas-Leiste oben
- Heller Glanzstreifen innen oben entfernt – Rand oben jetzt genauso wie unten

### 17.12.2026 – v1.50 Feinheiten: Pfeil, Anstehend, Einkaufswagen, Modul-Rand
- Zurück-Text überall weg, nur Pfeil; Fenstertitel neben dem Pfeil (kleinere Leiste)
- Heute/Admin-Titel größer; ‚Anstehend‘ statt ‚Termine, To-dos & Listen‘
- Einkauf: voller Einkaufswagen statt ‚Alles löschen‘, Glas-Frage ‚Hab alles / Abbrechen‘
- Rand der Glas-Leiste in der Zweitfarbe des Moduls; größere Tippfläche ‚Teilen & Personen‘, lesbares + im Dunkelmodus

### 17.12.2026 – v1.49 Fix: Streifen oben + Prüf-Werkzeug
- Dunkler, verblassender Streifen über der Glas-Leiste behoben (Seite wurde durch den Abstand nach unten geschoben)
- dev/design.py pruef: findet Darstellungsfehler automatisch und nennt die Lösung

### 17.12.2026 – v1.48 Neues Design: ruhig, zentriert, Glas
- Schwebende Glas-Leiste oben (rund, Abstand zum Rand, leicht durchsichtig), Titel zentriert ohne Premium-Schild
- Heute: Begrüßung + Datum + 3 Kacheln in der Mitte, Spenden-Kasten als kleine Kapsel unten
- Tab ‚Chat‘ statt ‚YPA‘, Status mit Punkt, graue Abschnitts-Überschriften, Einrichtung als zusammenhängende Gruppen
- Feinschliff: Glas-Tab-Leiste mit Markierung, weiche Seitenwechsel, Druck-Effekte, einheitliche Schrift

### 17.12.2026 – Design-Werkzeug
- dev/design.py: Seiten-Tafeln mit Test-CSS, Vorher/Nachher, hell/dunkel, kleine Vorschau zum Token-Sparen
- stil-Modus: berechnete Stile als Text

### 17.12.2026 – v1.47 Listen: Bearbeiten-Block, Umbenennen oben, Teilen & Personen mit Entfernen
- Einstellungen einer Liste als Glas-Block unter ‚Bearbeiten‘ (Umbenennen, Mitteilungen, Löschen)
- Umbenennen direkt im Titel
- Teilen & Personen als eigenes Fenster: Personen seit wann, wischen zum Entfernen mit Glas-Frage, Code mit Kopieren und Teilen

### 17.12.2026 – v1.46 Heute: Termine, To-dos & Listen in einem Balken
- Ein Balken statt zwei, zeigt nächsten Termin und offene/überfällige To-dos
- Seite mit Umschalter Termine | To-dos | Listen
- Listen-Tab zeigt die ganze Listen-Übersicht (neue Liste, Code beitreten), Zahlen aktualisieren sich
- Beispiel-Listen im Test-Server

### 17.12.2026 – v1.45 Heute mit Balken
- „Auf einen Blick“: je Thema ein Balken (Termine, Stundenplan, Hausaufgaben, To-dos, E-Mails, Premium: Dein Tag, Abos & Fristen, Ziele), Antippen öffnet die Detailseite (`todayPage`).
- Stundenplan ab 20 Uhr schon vom nächsten Schultag (`webapp.school_day`), Termine heute + 3 Tage (`upcoming`).
- Rot = dringend (überfällig, Frist ≤ 3 Tage, Ausfall).

### 17.12.2026 – Entwickler-Werkzeuge zum Token-Sparen
- `dev/wo.py` (Code/Funktion/Endpunkte finden), `dev/test.py` (nur passende Tests, kurze Ausgabe).
- `dev/server.py` + `dev/shot.js` (Test-App + Screenshot), `dev/fertig.py` (Version + Protokoll).
- `seen.txt` (Testausgabe) aus dem Repo entfernt.

### 16.12.2026 – KI-Kosten senken (7 Punkte)
- Systemtext: Regelzeilen, die nur Werkzeuge nicht mitgeschickter Gruppen nennen, fallen weg (`llm.filter_rules`); `load_tools` liefert die Regeln der Gruppe mit. ~4.070 → ~2.640 Tokens.
- Grundausstattung kleiner: Countdowns, Gemerktes verwalten (neue Gruppen), Hausaufgaben → schule, Quellen → recherche. ~3.430 → ~2.960 Tokens.
- Gemerktes: 20/40/80 statt 40/80/150, passende zuerst (bis zur Hälfte).
- OpenAI-Denkstufe „minimal“ bei kurzer Plauderei (`effort_for`), sonst „low“, starkes Modell „medium“.
- Uhrzeit/Datum ohne KI (`clock_reply`) für alle Konten; Danke/Okay im Sparmodus jetzt auch beim Admin.
- Vorlesen: dieselbe Nachricht nochmal = aus dem Zwischenspeicher (10 je Konto), zählt nicht aufs Limit.

### 16.12.2026 – OpenAI-Caching
- `prompt_cache_key` je Konto (gehashte Kennung) → OpenAI trifft den Zwischenspeicher öfter.
- KI-Kosten im Admin rechnen zwischengespeicherte Eingabe mit 10 % (`aicost.CACHE_FACTOR`), vorher zu hoch.

### 16.12.2026 – Admin-Testkonten ohne Nachrichten
- Minutentakt überspringt Testkonten (`app_users.test`): keine Erinnerungen, Rückfragen, Premium-/Pro-Nachrichten. Admin und echte Nutzer unverändert.

### 16.12.2026 – v1.44 Wischen, Fehler löschen, Einkaufsliste leeren
- Fehler #6 (Heute: `d` war leer) behoben; #5 (Lampe offline) ist kein Programmfehler mehr → kein Fehlerbericht (`not_a_bug`).
- Admin → Fehler: einzelne Fehler löschen (`POST /app/api/admin/errors/{fp}/delete`).
- Wischen: Tipp auf den roten Knopf schließt die Zeile nicht mehr (Ursache für „nur die Ecke klappt“); ganz wegwischen löscht. Listen-Einträge auch wischbar.
- Rückfrage „Wirklich löschen?“ mit Ja / Nein / Ja und nicht mehr anzeigen + „Fertig“.
- Einkaufsliste: „Alles löschen“ oben rechts (`clear_all`).

### 16.12.2026 – v1.43 Startadresse
- Aufruf der Startadresse ohne `/app/` leitet jetzt auf `/app/` weiter (vorher „Not Found“).

### 16.12.2026 – v1.42 Datenschutz-Check: alle Dienste
- Datenschutz Nr. 17 „Übersicht: alle eingesetzten Dienste“ (immer / bei Nutzung / ohne Kontodaten / nur Betreiber / nicht eingesetzt); Wikipedia, db.transport.rest, Gmail, iCloud ergänzt. Version 2026-12-16.2.
- Geprüft: keine Google Fonts/CDN, kein Analytics (Cookie-Banner nicht nötig), Uploads nur hinter Login, Bilder alle selbst erstellt, keine Test-Bewertungen.
- Unsichere Punkte für den Anwalt in `OFFEN.md`.

### 16.12.2026 – v1.41 Profil: „Weitere Nutzer“ über „Dein Assistent“

### 16.12.2026 – v1.40 YPA ab 16
- `legal.MIN_AGE = 16` (OpenAI: unter 16 nur mit Zero Data Retention). Registrierung unter 16 abgelehnt, keine Eltern-Zustimmung mehr nötig.
- Alte Konten unter 16: „too_young“ → ruhen (423), Seite „YPA ist jetzt ab 16“ mit Daten herunterladen / Konto löschen; nichts geht an die KI.
- Texte angepasst: Anmeldung, Geburtsdatum, AGB § 8 (Version 2026-12-16.2), Datenschutz Nr. 13.

### 16.12.2026 – v1.39 OpenAI GPT-5 mini als KI-Anbieter
- Neues Modul `app/openai_ai.py`: übersetzt alle internen Gemini-Anfragen nach OpenAI (Chat, Werkzeuge, Fotos, PDFs, JSON) und zurück; Sprachnachrichten über gpt-4o-mini-transcribe, Vorlesen über gpt-4o-mini-tts.
- Admin → „KI-Anbieter: OpenAI“: Schlüssel nur mit Admin-Passwort, geprüft, verschlüsselt, nie angezeigt (nur letzte 4 Zeichen), Telegram-Meldung bei jeder Änderung, 5 Fehlversuche → 1 h Pause.
- Ist OpenAI an, geht nichts mehr an Google (Google-Suche → freie Suche, Bilder/Code/Live gesperrt).
- Datenschutz, AGB, Impressum und „Wohin deine Daten gehen“ nennen automatisch OpenAI; alle Nutzer bestätigen neu.
- Sicherheitsprüfung (OpenAI Moderation, kostenlos): bei Selbstgefährdung Hilfe-Nummern statt KI-Antwort.

### 16.12.2026 – v1.38 Rechtsprüfung
- Neue Seite `/widerrufen` („Vertrag widerrufen“, Pflicht seit 19.06.2026): zwei Schritte, Eingangsbestätigung per E-Mail, Hinweis an Admin; Links in Rechtliches, Abo-Fenster, Fußzeilen.
- AGB: Mängelrechte digitale Produkte, § 12 Änderungen (Preiserhöhung nur mit Zustimmung, § 327r BGB), § 12a Vertragstext/Sprache, § 14 Streitbeilegung.
- Widerrufsbelehrung: Widerrufs-Knopf, Musterformular für alle Abos. Impressum: KI-Hinweis, optional Telefon (Admin-Feld).
- Datenschutz: Sprache/Stimme, geteilte Listen/Familie, GitHub-Fehlerberichte richtig beschrieben, Widerspruchsrecht-Kasten, Pfad „Profil → Datenschutz“.

### 16.12.2026 – v1.37 Pro Silber, Premium Gold
- Auswahl- und Kaufseiten: Pro-Karten (`.pro-pick`, `.pro-opt`) blau mit Silber, Premium (`.premium-opt`) blau mit Gold – CSS-Block am Ende von `<style>`.

### 16.12.2026 – v1.36 Rechtslinks auf der Modul-Auswahl
- `LEGAL_LINKS` auch auf der Seite „Wie möchtest du deinen Assistenten nutzen?“ (`showUsage`). Farb-Entwurf Pro silber / Premium gold liegt beim Nutzer zur Freigabe.

### 16.12.2026 – v1.35 Links unter Kauf-Knöpfen
- `LEGAL_LINKS` (Nutzungsbedingungen/AGB · Datenschutz · Widerruf) unter jedem Kauf-Knopf und in Premium/Pro/Familie. App-Store-Punkte in OFFEN.md.

### 16.12.2026 – v1.34 Sicherheit & Datenweitergabe
- Content-Security-Policy für `/app/` (`APP_CSP` in webapp.py; nur eigene Inhalte + PayPal). Geprüft: 0 Verstöße in allen Ansichten.
- opentelemetry-api 1.45.0 → 1.45.2 (2 bekannte Lücken; pip-audit jetzt sauber).
- Datenweitergabe einmal bestätigen: `legal.RECIPIENTS` + `DATA_ACK_VERSION`; `/app/api/data_ack`; Registrierung zählt als Bestätigung; ohne Bestätigung kein KI-Chat (428). Version erhöhen = alle fragen neu.
- Datenschutzerklärung: E-Mail-Versand über Gmail, Bestätigung der Datenweitergabe. Offene Recht-Punkte in OFFEN.md.

### 16.12.2026 – v1.33 Farbkontrast
- CSS-Block am Ende von `<style>` (Kommentar „Lesbarkeit“): hell grauer Text #5f6878, Gold-Überschriften #866420, Blau (kostenlos) #0062cc, Rot #d70015, Status-Farben dunkler; dunkel „Neu“-Schild #c9373c, graue Pillen heller, blaue Knöpfe (kostenlos) #0a6cff. axe-Prüfung: 0 Kontrastfehler (Gast + Admin, hell + dunkel).

### 16.12.2026 – v1.32 Prüfliste Recht/Sicherheit/Barrierefreiheit
- `client_ip()` (X-Forwarded-For hinter Caddy) für Warteliste, Kündigen, Eltern – vorher teilten sich alle Nutzer ein IP-Limit.
- Zusätzliche IP-Limits: 50 falsche Passwörter/15 Min., 20 Registrierungen/Std.
- Alt-Texte an 2 Bildern, sichtbarer Tastatur-Fokus, unterstrichene Links in Hinweisen, Kontrast der Rechtsseiten.
- Aussagen „niemand sonst kann sehen“ auf belegbare Aussagen geändert; Datenschutz: PayPal-Bausteine erst beim Bezahlen.
- Zoomen erlauben: vom Nutzer abgelehnt (bleibt aus).

### 16.12.2026 – v1.31 Zurück-Knöpfe
- `listPage()` schließt jetzt standardmäßig beim Tippen auf „Zurück“ (vorher ohne Wirkung bei „Was dein Assistent kann“, „Rechtliches“, „Modul wechseln“).

### 16.12.2026 – v1.30 Rechtliches-Balken
- Profil: Balken „Rechtliches“ (ohne Überschrift) unter „Datenschutz“ öffnet eigene Seite (`legalPage()`): Impressum, AGB, Widerruf, Kündigen. Datenschutzerklärung nur noch auf der Datenschutz-Seite. Alte Rechtliches-Gruppe im Profil entfernt.

### 16.12.2026 – v1.29 Datenschutz-Seite
- Profil: Balken „Datenschutz“ öffnet eigene Seite (`privacyPage()`): Privater Speicher, Daten herunterladen, Konto löschen, Datenschutzerklärung und alle angemeldeten Geräte (abmelden). Geräte stehen nicht mehr direkt im Profil.

### 16.12.2026 – v1.28 Goldenes Premium im Nutzung-Balken
- „Nutzung“ zeigt PREMIUM als goldenes Abzeichen (wie neben „Profil“), PRO silbern (`.utag`).

### 16.12.2026 – v1.27 Modul wechseln
- Profil → „Nutzung“ zeigt Stufe + Modul (z. B. „Premium Schüler“, „Pro Berufstätig“) und ist antippbar.
- Seite „Modul wechseln“: Warnung (alle Daten weg), Knopf „Meine Daten herunterladen“, Auswahl Schüler/Berufstätig/Privat; Bestätigung mit „WECHSELN“.
- Neuer Endpunkt `POST /app/api/usage/switch` (usage, confirm): löscht den Tresor, behält Anmeldung, Name, Profilbild, Abo, Zahlungsmittel. Hochladen der gespeicherten Daten in ein Konto gibt es noch nicht.

### 16.12.2026 – v1.26 Funktionen-Balken
- „Was dein Assistent kann“ im Profil ist jetzt ein Balken; Tippen öffnet eine eigene Seite mit allen Funktionen (`featuresPage()`).

### 16.12.2026 – v1.25 Konto in Profil
- Konto-Seite in die Profil-Seite eingebaut: oben Profilbild, Name, Nutzung, Anmeldung & Sicherheit, Datenschutz, Dienste, Geräte; darunter alle bisherigen Profil-Punkte; „Abmelden“ ganz unten über der Fußzeile.
- Alte Ansicht `account` leitet auf `more` (Profil) um.

### 16.12.2026 – v1.24 Profil statt Einstellungen
- Seite und Tab heißen jetzt „Profil“; alle Hinweise „Einstellungen → …“ in App und Server-Texten auf „Profil → …“ umgestellt (iPhone-/Safari-/Govee-Einstellungen bleiben).
- Tab-Symbol unten = eigenes Profilbild, sonst Initialen; `/app/api/me` liefert dafür `avatar`.

### 16.12.2026 – v1.23 Warteliste
- Öffentliche Seite `/warteliste` (ohne Konto): Vorname, E-Mail, Nutzung; Bestätigung per E-Mail (Double-Opt-in), Austragen-Link in jeder Mail.
- Admin → Posteingang → „Warteliste“: Link kopieren, nächste 1/5/10 einladen (eigener Einladungscode per Mail), Einträge entfernen.
- Ohne verbundenes Postfach zeigt der Admin die Codes zum Weitergeben an.
- Unbestätigte und eingeladene Einträge werden nach 30 Tagen gelöscht; Datenschutz ergänzt (Stand 16.12.).
- Code: `app/waitlist.py`, Routen in `app/webapp.py` (`mail_to`), Tests `tests/test_waitlist.py`.

### 16.12.2026 – keine App-Änderung
- Logdatei und Verzeichnis angelegt; Hinweis in `CLAUDE.md`.
- Fehlerprüfung läuft jetzt in einer eigenen, frischen Sitzung pro Lauf (spart Tokens).

### 12.–13.12.2026 – v1.02 bis v1.22
- Unterstützungs-Kasten auf „Heute“, Unterstützer-Seite, Spenden-Knopf.
- Designs „Blaues Glas“ (Pro/Premium), Dunkel-Modus, Gesprächsmodus mit Sprecher-Kugel.
- Premium: Abo- & Fristen-Wächter, Brief → Fristen, Zeit gespart, Tagesplan, Rückwärts planen.
- Geteilte Listen + Rezeptsammlung (v1.15), Monatsbericht (v1.17), Suchleiste in Einstellungen (v1.19), App-Symbol Gold/Silber (v1.20).
- Fehler behoben: leere Einstellungen (v1.21), Listen-Tab (v1.22), Issues #2–#4 (iCloud, Kommentar-Fehler).

### 08.–11.12.2026 – Aufbau bis v1.00
- Mehrere Nutzer mit eigenem Datentresor und Schlüssel, Anmeldung mit Admin-Freigabe, Module (Schüler, Berufstätig, Privat).
- Admin-Bereich: Konten, Mitteilungen, Updates per Knopf, KI-Kosten, Module als Nutzer ansehen.
- Abo-Modell: Kostenlos / Pro / Premium / Familie; PayPal-Abo, Rechtstexte, Kündigen ohne Login, Abo-ID per E-Mail.
- KI sparen: Stufen Spar/Mittel/Voll, Werkzeugauswahl, Tageslimits.
- Fehler werden automatisch als GitHub-Issue gemeldet; Auto-Update auf dem Server.

## Automatische E-Mails (Stand heute)
Laufen über das im Admin verbundene Gmail-Postfach (`mail_user` in `app/webapp.py`):
Passwort-vergessen-Code, Abo-Bestätigung mit Abo-ID, Abo-ID erneut senden, Kündigungs-Bestätigung,
Warteliste: Bitte bestätigen, Du bist dabei, Dein Platz ist frei.
