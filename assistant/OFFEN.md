# Was ist noch zu tun

Kurze Liste der offenen Punkte. Wenn gefragt wird „Was ist noch zu tun?“: diese Liste nennen.
Erledigtes streichen, Neues unten ergänzen. Keine persönlichen Daten, Passwörter oder Server-Adressen hier eintragen.

## ⏰ GANZ OBEN (Nutzer-Wunsch)
- [ ] Kurzbefehle für den Wecker prüfen und anpassen: alte Automation von 21:05 auf 20:00 ändern, Kontroll-Automation 5 Min. vor dem Wecker neu anlegen (Anleitung in der App unter Einrichtung → Wecker).

## 📰 Newsletter (v2.42)
- [ ] Besitzer: bei checkdomain im Postfach die Adresse `newsletter` anlegen („Weitere E-Mail-Adresse“)
- [ ] Besitzer: Anbieter-Angaben vollständig (sonst kein Versand) · ersten Entwurf ansehen, Test an sich senden, dann senden
- [ ] Besitzer: Datenschutz-Abschnitt 10a (Newsletter) bei der Rechtsprüfung mit ansehen lassen

## 🎨 Neues Design + Tarife Kostenlos/Pro (eingebaut in v2.53–v2.55)
- [ ] Einrichtung überarbeiten und neu bearbeiten (Inhalte, Schritte, Reihenfolge) – Nutzer-Wunsch beim Design-Durchgang
- [x] Alle 16 Seiten als Entwurf bestätigt und eingebaut (Kopfleiste, Cockpit, Heute, Assistent, Verlauf, Gespräch, Unterseiten, Ich, Tarife)
- [x] Entschieden: Pro 20 €/Monat · 213,60 €/Jahr (11 % gespart, seit 02.01.2027) · Schüler 14 €/Monat · keine Alt-Pro-Kunden · Karte: freie Vektorkarte im Apple-Stil
- [x] Einheitliches Design: überwiegend Blau, gleiche Kopfleiste auf jeder Seite, App-Logo in der App nicht mehr zeigen
- [ ] Feinschliff nach Test am iPhone: Willkommen im neuen Stil (Tarif-Wahl nach der Anmeldung: fertig in v2.70), Zuhause/Finanzen genau wie Entwurf (Szenen oben, Geräte einzeln), Admin-Seiten
- [x] (v2.72) Texte mit altem „Pro (10 €)“ im Server (`app/legal.py`, Mails) prüfen – in der App heißt Premium jetzt überall „Pro“
- [ ] Später: echte Apple-Maps-Karte (MapKit JS, braucht Apple-Entwicklerkonto – dasselbe wie „Mit Apple anmelden“)

## 🔧 In Arbeit (Claude/Copilot: große Aufgaben hier kurz eintragen, danach austragen)

## 💎 Premium-Einrichtung (Prüfung 21.12.2026, mit `dev/erreichbar.py`)
- [x] „Abos & Fristen“-Übersicht (`premWatch`/`watchSheet`) wird nirgends angezeigt – nur „Hinzufügen“ über Finanzen › Abos erreichbar.
- [x] „Zeit gespart“ (`premSaved`/`savedSheet`) wird nirgends angezeigt.
- [x] Morgenbrief: keine Einstellung (kommt fest um 6:30 bzw. zur Weckzeit, nicht abschaltbar).
- [x] Routinen und Beobachtungen: Übersicht mit Löschen (Anlegen weiter im Chat).
- [x] Premium-Einstellungen (Mein Assistent, YPA meldet sich, Nicht stören, App-Symbol) stehen nur im Profil, nicht in der Einrichtung – Abschnitt „Premium“ in der Einrichtung? (Entwurf mit Bildern zuerst)
 → erledigt in v2.21 (Einrichtung nach Pyramiden-Prinzip)

## 🏷️ Tarife Kostenlos · Pro · Premium je Modul (v2.31)
- [x] Zuordnung, Server-Sperren, Heute, Einrichtung, „Tarife vergleichen“, „Neu“ nach Upgrade, Kontingent 30 (21.12.)
- [ ] Besitzer: Server aktualisieren und mit den Testkonten (kostenlos / Pro / Premium) einmal durchtippen
- [x] Wetter-Zeile auf „Heute“: Größe bleibt so (Besitzer, 21.12.) – Hinweis von design.py pruef ignorieren

## 💶 Schülerpreise + Jahresabo (v2.30)
- [x] Entwurf freigegeben und eingebaut (21.12.)
- [ ] Besitzer: AGB §5/§6 (Jahresabo, Schülerpreis) rechtlich prüfen lassen
- [ ] Besitzer: AGB Fassung 2 vom 02.01.2027 durchlesen (nur noch „Pro“, altes 10-€-Paket entfernt)
- [x] Test `test_nightly_backup_includes_every_guest` schlägt manchmal fehl – behoben in v2.41 (gelöschte Konten werden von laufender Sicherung nicht zurückgebracht)

## 🔝 GANZ OBEN (aus der Rechtsprüfung v1.38)
- [ ] GitHub-Repo privat machen (vorher Zugang für den Server einrichten, damit Updates weiter gehen). Grund: Fehlerberichte stehen sonst öffentlich, wenn auch ohne persönliche Daten.
- [ ] Auftragsverarbeitungsverträge (AVV) abschließen bzw. prüfen: Oracle (Cloud-Bedingungen), Google (Gemini API / Workspace) – und beim neuen KI-Anbieter.
- [ ] AGB (mit Familien-Abo), Datenschutz und Widerruf vor dem echten Verkauf von Anwalt oder Abmahnschutz-Dienst prüfen lassen.
- [ ] Für den Anwalt (Prüfung v1.42, unsicher eingeordnet):
  - Gmail-Konto als Absender der App-E-Mails: privates Gmail statt Google Workspace hat keinen AVV – reicht das?
  - Yahoo Finance, Google News, Wikipedia: Nutzung der Abrufe nach deren Bedingungen erlaubt (gewerblich)?
  - Werbebilder: zeigen App-Screenshots mit Emojis (Noto-Schrift, freie Lizenz) – Kennzeichnung nötig?
  - Telegram (Dubai) und GitHub (USA) für Betreiber-Hinweise/Fehlerberichte: Drittland-Übermittlung so ok?
  - Claude (Anthropic) ist im Code noch als Wahl-KI vorhanden (aus, solange OpenAI an ist) – ganz entfernen oder in den Datenschutz?
  - Haftung für KI-Antworten und Hilfe-Hinweis bei Krisen ausreichend?
  - Abo für 16–17-Jährige: Eltern schließen über E-Mail-Link ab und bezahlen (Vertragspartner = Eltern, Kind nutzt) – so ok (§§ 107 ff. BGB, AGB § 8)?
    Schutz: Eltern-Adresse fest (Ändern nur mit Code an die alte), keine Wegwerf-/Kinder-Adressen, Eltern zahlen nur per PayPal (ab 18),
    Nachweis (Name, E-Mail, PayPal-Adresse, Zeit, Erklärung). Echter Altersnachweis (eID/Video-Ident) wäre kostenpflichtig – reicht das so?

## OpenAI-Umstieg (v1.39)
- [ ] Besitzer prüfen (19.12.): Internetsuche läuft jetzt immer über Google, auch wenn OpenAI antwortet (nur die Suchfrage geht an Google).
      Datenschutz ergänzt (Abschnitt 6 + Empfänger „Google (Internetsuche)“) – im OpenAI-Betrieb bestätigen alle Nutzer die Datenweitergabe einmal neu. Ok so?
- [ ] Datenschutz: Das Live-Gespräch (Gemini Live) schickt Sprache an Google – auch wenn OpenAI an ist. Steht im OpenAI-Text noch nicht drin.
- [ ] Bei OpenAI: eigenes Projekt „YPA“, monatliches Budget-Limit, Schlüssel mit eingeschränkten Rechten; Datenverarbeitungsvertrag (DPA) von OpenAI annehmen.
- [ ] Im Admin → „KI-Anbieter: OpenAI“ Schlüssel eintragen (vorher im Profil ein Admin-Passwort festlegen), einschalten, einmal chatten, Foto und Sprachnachricht testen.
- [x] YPA ab 16 (v1.40). Werbung, Poster, Warteliste und Pitch-Texte auf „ab 16“ prüfen.
- [ ] Später: Bilder erzeugen, Code ausführen, Live-Gespräch mit OpenAI nachbauen (aktuell gesperrt, wenn OpenAI an ist).

## ⚠️ ZUERST
- [ ] Kurzbefehl-Vorlagen Fokus-An / Fokus-Aus als iCloud-Link erstellen und unter Administrator → Kurzbefehl-Vorlagen eintragen (sonst können Nutzer „Nicht stören“ nicht mit einem Tipp holen).
- [x] (läuft laut Besitzer, 21.12.) ERINNERUNG: „Nicht stören“ schaltet in der Schulzeit nicht mehr automatisch: Ausgabe des Diagnose-Befehls und Screenshot der Fehlermeldung abwarten.

## Vor dem Start (Release)
- [ ] Zahlungen einrichten: Anbieter empfehlen (PayPal oder besser), dann „Kostenlos upgraden“ im Admin ausschalten.
      Entscheiden, was mit kostenlos freigeschalteten Konten passiert (Hinweis an Nutzer, Frist, Umstieg aufs Abo).
      Diese Konten haben eine Abo-ID „YPA-XXXX-XXXX“ (per E-Mail verschickt); damit kündigen sie in der App oder auf /kuendigen.
- [ ] App-Mails über eigenen Absender (noreply@eigene-Domain) mit EU-Dienst (z. B. Brevo, kostenloser Plan, AVV abschließen):
      Domain beim Dienst bestätigen (DNS-Einträge), Absender anlegen, SMTP-Schlüssel erstellen → Admin → „App-Mails (Absender)“.
      Danach mit Testkonto „Passwort vergessen“ testen. (Ersetzt den Gmail-Weg und löst die AVV-Frage.)
      Ab dann gilt automatisch: Code per E-Mail bei Anmeldung, Passwort ändern und Konto löschen; Eltern-Links für Abos.
      Testen: neues Konto (unter 18, mit Eltern-Adresse) → Code kommt → Premium → „Link an Eltern senden“ → Link öffnen.
- [x] (läuft laut Besitzer, 21.12.) Prüfen, dass im Admin ein Gmail-Postfach verbunden ist – sonst gehen keine Bestätigungs-E-Mails und keine
      „Passwort vergessen“-Codes raus (App-Passwort ging beim privaten Konto nicht → eigene Gmail nur für YPA anlegen).
- [x] KI-Sparen für alle (11.12.): Sparmodus + Werkzeugauswahl für alle Stufen und Admin; Chat immer sparsames Modell, starkes nur bei schweren Aufgaben. Tageslimits unverändert.
  KI-Stufen: kostenlos = Spar, Pro + Admin = Mittel, Premium = Voll (Verlauf 15). Bei zu vielen Schritten: „Wow, das war etwas viel …“ + „weiter“.
- [ ] Pro-Preis klären: 10 € je Modul oder 8–10 € für alle Module.

## KI-Kosten
- [ ] Admin → „KI-Kosten (echt)“ nach 2–4 Wochen ansehen und mit den Schätzungen im Businessplan vergleichen.
- [ ] Nach dem Update: Admin → „Werkzeug-Auswahl“ prüfen; oft nachgeforderte Gruppen melden → Schlagwörter verbessern.
- [ ] Echte Gemini-Abrechnung mit den Schätzungen im Businessplan vergleichen (Kosten pro Nachricht, Caching-Rabatt).
- [x] Anweisungen je Werkzeuggruppe, kleinere Grundausstattung, weniger Gemerktes, Denkstufe „minimal“ bei Plauderei, Uhrzeit/Datum ohne KI, Vorlesen zwischengespeichert (16.12.). Grundlast pro Anfrage ca. 7.500 → 5.600 Tokens.
- [ ] MESSEN: Admin → „KI-Kosten (echt)“: Kosten pro Nachricht am 16.12. notieren, nach 1–2 Wochen vergleichen. Antworten schlechter? (z. B. Lernkarten, Countdowns, Hausaufgaben) → melden, dann Schlagwörter in `toolsel.py` ergänzen.
- Abgelehnt: Schlagwort-Abkürzungen ohne KI (Kostenpunkt 4).

## Verknüpfungen
- [x] Stufe 1: Apple Home über Kurzbefehle (Premium und Admin) – Einrichtung → Meine Verknüpfungen.
- [x] Stufe 3: Wünsche → Admin → „Neue Verknüpfungen“ → pro Modul freigeben.
- [ ] Apple Home einmal selbst testen: Szene in der Home-App, Kurzbefehl „YPA <Name>“, in YPA auf ▶ tippen.
- [ ] Neue Wünsche im Admin ansehen und Claude per Screenshot Bescheid geben, welche gebaut werden sollen.

## Premium-Ausbau
- [x] YPA meldet sich von selbst (Abendcheck, Wochenrückblick), Dokumente, Foto → Aufgaben, Lernfortschritt, eigener Assistent mit Stimme, Apple-Home-Zeitplan, Daten-Export als ZIP.
- [x] Familien-Abo gebaut: Familie (4 Konten, 40 €) und Familie Plus (6 Konten, 50 €), Einladungslinks für je eine Anmeldung.
- [x] Geteilte Listen (v1.15): Einkauf, To-dos und freie Listen; teilen per Code/Link (nur der Ersteller braucht Premium); Mitteilungen „bei jeder Änderung“ oder „nur Wichtiges“; Zuteilen mit Datum; Chat kann Listen füllen.
- [x] Lieblingsgerichte → Zutaten auf die Einkaufsliste; Rezepte Schritt für Schritt aus der eigenen YPA-Sammlung (ohne KI, zählt nicht als Nachricht). Chefkoch nur als Link.
- [ ] Geteilte Listen auf 2 Handys testen: Liste erstellen, „Einladung senden“, auf dem 2. Handy beitreten, abhaken → erscheint nach ein paar Sekunden beim anderen; Mitteilung beim Zuteilen kommt an.
- [ ] Rezeptsammlung nach und nach erweitern (Wunschgerichte der Nutzer sammeln).
- [ ] Vorlesen auf dem iPhone einmal testen (Einstellungen → Mein Assistent → ▶).
- [x] Abo- & Fristen-Wächter, Brief → Fristen, „Zeit gespart“, Tagesplan + „Morgen“ auf Heute, Rückwärts planen (v1.10).
- [ ] „Brief → Fristen“ mit einer echten Rechnung testen (Chat → + → 📌 Brief → Fristen).
- [x] Gesprächsmodus eingebaut (blauer Knopf rechts im Chat, Kugel mit „YPA“) – v1.12.
- [ ] Gesprächsmodus auf dem iPhone testen: Mikrofon erlauben, reden, Pause machen → YPA antwortet mit Stimme.
- [x] Alle Fenster als ganze Seite mit „Zurück“ (v1.11).
- [x] Roter Hinweis „Kein Internet“ oben in allen Modulen (v1.14).
- [ ] „Kein Internet“ auf dem iPhone testen: Flugmodus an → roter Hinweis, Flugmodus aus → verschwindet.
- [x] Geteilte Listen – gemeinsam planen (v1.15, beim Familien-Abo aufgeführt in v1.16).
- [x] Monatsbericht (v1.17): kleiner Balken „📊 Monatsbericht“ auf Heute → ganze Seite (Entwurf A), ältere Monate wählbar, „Neu“ bis geöffnet; ohne KI. Kostenlos: Vorschau in den ersten 7 Tagen.
- [x] Suchleiste in den Einstellungen (v1.19, Entwurf B): unten über der Leiste, durchsichtig, filtert die Seite; im Admin auch im Administrator-Bereich; Mikrofon, wo der Browser Sprache kann.
- [ ] Suchleiste auf dem iPhone testen: Einstellungen → unten „Suchen“ → z. B. „Abo“, „Wecker“, „Passwort“; Mikrofon ausprobieren.
- [ ] Monatsbericht am 1. Januar auf dem iPhone ansehen (vorher gibt es nur „Dezember bis jetzt“).
- [x] App-Symbol (v1.20): Premium = Gold, Pro = Silber, sonst Standard – unter Einstellungen → Deine Premium-Funktionen → App-Symbol. Premium-Funktionen jetzt hinter einem Balken (eigene Seite). „Dein Kontingent“ nur noch bei kostenlosen Konten; Nachrichten heute stehen im Monatsbericht.
- [ ] Goldenes App-Symbol auf dem iPhone testen: auswählen → „Link kopieren“ → YPA entfernen → Link in Safari öffnen → Teilen → Zum Home-Bildschirm.

## Fehler / Prüfen
- [ ] Test `test_feedback_to_admin` schlägt selten fehl (Ordner für Feedback-Bilder fehlt), allein läuft er grün – Ursache suchen
- [x] Test `test_free_slots` läuft wieder (alle 267 Tests grün).

## Startup Teens (Dokument „YPA – Startup Teens Vorbereitung“)
- [ ] Offene Fragen im Businessplan füllen: aktuelle Nutzerzahl, Quellen-Links einmal öffnen und Werte prüfen.
- [ ] Pitch üben (90–120 Sekunden, einmal aufnehmen).
- [ ] Ab Februar 2027 wöchentlich nach der Ausschreibung schauen; Frist und Unterlagen eintragen.

## Urheber-Nachweis (Sicherung vom 10.12.2026 liegt auf USB-Stick 1)
- [x] Zeitstempel am 11.12. geprüft.
- [ ] Zweiten USB-Stick mit denselben 6 Dateien als Reserve anlegen.
- [ ] Notar: Deckblatt drucken, unterschreiben, mit Stick in verschlossenem Umschlag hinterlegen (mit Elternteil).
- [x] Namensprüfung 10.12.: DPMA und EUIPO (Klassen 9, 42) ohne störende Marke; „YPA!“ nur Lebensmittel, „YPAO“ anderes Wort.
- [ ] Wortmarke „YPAssistant“ beim DPMA anmelden (Klassen 9, 42; 290 €; mit Elternteil).
- [x] Antrag ans Familiengericht (§ 112 BGB) erledigt (11.12.).
- [ ] Auf Antwort vom Familiengericht warten (nach 2–3 Wochen nachfragen, Aktenzeichen notieren); danach Gewerbe online anmelden.
- [ ] Apple-Entwicklerkonto: erst ab 18 – bis dahin über ein Elternteil anmelden, danach App übertragen; Steuerfrage bei IHK klären.
- [ ] ELSTER-Konto beantragen (Freischaltbrief per Post dauert ca. 2 Wochen) – nötig für Fragebogen zur steuerlichen Erfassung.
- [ ] Bei größeren Änderungen „neue Sicherung“ sagen → neues Paket mit Datum.

## Spenden und Werbung
- [x] Warteliste gebaut (v1.23): Link `/warteliste` für die Bio, Verwaltung unter Admin → Warteliste.
- [ ] Warteliste testen: selbst eintragen, Bestätigungs-Mail antippen, im Admin „Nächste Person einladen“.
- [ ] GoFundMe-Ziel: 5.000 € lassen (500 € als Rücklage erklären) oder auf 4.500 € senken; Werbebilder ggf. anpassen.
- [ ] Danach der Reihe nach: Jugend gründet → Rotary/Lions/Sparkasse → Poster mit QR-Code zur GoFundMe-Seite
      (soll erklären, warum spenden, und stark dazu anregen; kein PayPal).
- [x] Unterstützungs-Kasten in der App gebaut (blau, auf „Heute“, mit Bestätigung „kein Vertrag, keine Anteile“ und Unterstützer-Seite).
- [x] Spenden-Link im Admin unter „💙 Unterstützung“ eingetragen (Buy Me a Coffee) – alle Spenden-Knöpfe der App führen dorthin.
- [ ] Mit Eltern prüfen, ob Buy Me a Coffee ein Konto unter 18 erlaubt (sonst auf Eltern umstellen, damit die Auszahlung klappt).
- [x] Plakat DIN A4 mit QR-Codes (Spenden + App-Anmeldung) und Formular „Einverständniserklärung Plakat-Aushang“ erstellt.
- [ ] Plakate drucken (100 %), QR-Codes auf dem Ausdruck testen, Geschäfte fragen und das Formular unterschreiben lassen (mit Elternteil).
- [ ] Im Admin Ziel in € und den echten Stand eintragen; eingegangene Unterstützungen dort mit „Eingegangen“ bestätigen.
- [ ] Mit Eltern beim Steuerberater fragen: Zählen Unterstützungen als Einnahmen? (Keine Spendenquittungen ausstellen.)

## Optional
- [x] „Unterstützen“-Knopf in der App.
- [ ] Ältere Punkte: PayPal-„#weiter“-Ablauf, Speicher von db-rest prüfen, bezahlte Gemini-Stufe.

## Sicherheit & Recht (Stand v1.34)
- [ ] Gemini-Bedingungen live prüfen (ai.google.dev/gemini-api/terms): Laut Archiv gelten für Nutzung aus EWR/CH/UK auch beim kostenlosen Kontingent die Datenregeln der bezahlten Dienste (kein Training mit Chats). Falls nicht mehr so: auf kostenpflichtigen Tarif umstellen.
- [ ] Im Admin die Anbieter-Angaben (Name, Anschrift, E-Mail) vollständig eintragen – sonst ist das Impressum leer.
- [ ] Rechtstexte (AGB, Datenschutz, Widerruf) vor dem echten Verkauf von Anwalt oder Abmahnschutz-Dienst prüfen lassen.
- [ ] Server: SSH nur mit Schlüssel (kein Passwort-Login), automatische Sicherheits-Updates an.
- [ ] Bezahlen einmal im PayPal-Testmodus durchspielen (neue Sicherheitsregel CSP).

- [ ] **Gemini-Bedingungen (Stand 12/2026, laut Suche):** Nutzung erst ab 18 und nicht für Dienste, die sich an unter 18-Jährige richten oder von ihnen genutzt werden; in EWR/CH/UK nur bezahlte Dienste. → Entscheiden: (a) Gemini nur bezahlt + YPA ab 18, oder (b) für Schüler-Konten einen KI-Anbieter wählen, der Minderjährige mit Schutzmaßnahmen erlaubt. Bezahlten Gemini-Tarif sofort einschalten (Admin → Gemini-Tarif).
- [ ] Anbieter im Impressum: solange das Familiengericht (§ 112 BGB) nicht entschieden hat, mit den Eltern klären, wer Anbieter ist (ggf. ein Elternteil). Wohnadresse wird öffentlich – Alternative: Impressum-/Anschriften-Service.
- [ ] Eingegangene Widerrufe (Telegram-Hinweis) im Admin über „Widerruf / Erstattung“ bearbeiten; Rückzahlung binnen 14 Tagen.

## Finanzen & Wünsche (v1.92)
- [ ] Live testen (mit KI-Schlüssel): Beleg-Foto und Überweisungs-Screenshot im Chat „Beleg oder Überweisung“ – Betrag/Sparkonto richtig gebucht?
- [ ] Echte Preise/Marktvergleich gibt es noch nicht (kein freier offizieller Dienst, kein Scraping) – bisher nur Links zu Preisportalen. Später ggf. Preis-Anbieter prüfen.
- [ ] Optional später: echte Bankanbindung (nur über lizenzierten Anbieter, Kosten + Einwilligung).
- [ ] Preislink-Formate (Idealo/Geizhals/Google Shopping) auf dem echten Handy prüfen.

## App Store (später)
- [x] Datenschutz-URL öffentlich (/datenschutz), Impressum in der App (Profil → Rechtliches), Konto löschen in der App, Links unter jedem Kauf-Knopf.
- [ ] YPA ist eine Web-App: für den App Store braucht es eine iOS-Hülle (z. B. Capacitor) und einen Apple-Entwickler-Account (99 €/Jahr, ab 18 bzw. über die Eltern).
- [ ] Apple verlangt für digitale Abos meist In-App-Kauf über Apple (statt PayPal) – dann auch Knopf „Käufe wiederherstellen“. Vorher entscheiden.
- [ ] In App Store Connect: Datenschutz-Angaben („Nutrition Label“: Kontakt, Nutzerinhalte, Kennungen), Altersfreigabe, Demo-Zugang für Apple-Prüfer.

## Live testen (v2.04–v2.09)
- [ ] Schulwecker: Plan um 20:00 am Vorabend + Kontrolle kurz vorher mit echtem Untis prüfen
- [ ] Alte Wecker-Automation (21:05) auf 20:00 ändern und die Kontroll-Automation anlegen (Anleitung in der App)
- [ ] Schulweg-Wächter mit echter Bahn-Verbindung prüfen
- [ ] Geschenke: Geburtstag im Kalender eintragen, Ideen + Wischen auf dem iPhone testen
- [ ] Mitschrift auf dem iPhone testen (lange Aufnahme > 5 Min., App bleibt offen)
- [ ] A nach B: „Weitere Wege“ (Training, Weg hinzufügen) aus dem Entwurf – noch nicht gebaut

## Siri (später)
- [ ] Siri „Hey Siri, Assistent“ für Nutzer später neu bauen (v1.99 entfernt). Idee: fertigen iCloud-Kurzbefehl als Vorlage anbieten, damit Nutzer nur einmal tippen müssen (Diktieren → URL abrufen → POST → Ergebnis anzeigen). Vorher klären, wie die Antwort vorgelesen wird und wie das Nachrichten-Limit zählt.
