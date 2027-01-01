# Neues Design + Tarife Kostenlos/Pro – Bauplan

Vom Besitzer Seite für Seite bestätigt (Januar 2027). Bilder-Entwürfe liegen nur lokal in `dev/entwuerfe/`
(`auswahl_einheit.txt` + `einheit.css`, Tafeln mit `python dev/entwurf.py auswahl … --css …`).
Dieser Text ist die verbindliche Beschreibung, falls die Entwürfe fehlen.

## Grundregeln (gelten überall)
- Farben: überwiegend Blau (Dunkelblau-Verlauf `#2a56e0 → #142f8f`, Akzent `#2450d8`, helle Flächen `#eef2ff`).
  Nur Signalfarben: Rot = Beenden/Stopp/Abmelden, Orange = Warnung (Entfällt, Frist, Warteliste), Grün = Haken/verbunden.
- Kopfleiste auf jeder Seite gleich: links runder Knopf 38 px, daneben Titel (22 px, fett, linksbündig), rechts runder Knopf 38 px.
  Links: Unterseiten = Zurück-Pfeil; Heute, Cockpit, Ich = Profilbild (Tippen öffnet direkt „Ich“); Assistent = Verlauf.
- Kein App-Logo in der App.
- Vergangenes automatisch grau + durchgestrichen, Laufendes dezent hellblau.
- Gummi-Effekt beim Scrollen überall (iOS nativ, Android nachbauen). Keine halb leeren Seiten.
- Tabs unten: Heute · Assistent · Cockpit · Ich.

## Tarife
- Nur Kostenlos und Pro. Pro = alles vom alten Premium. Pro 20 €/Monat, 180 €/Jahr, Schüler 14 €/Monat. Keine Alt-Kunden.
- Kostenlos: Kalender, E-Mails, Erinnerungen, Wetter, Bahn, Wecker, Stundenplan, Bildschirmzeit, 30 ausführliche Antworten/Tag.
- Pro: 12 weitere Funktionen (Routinen, Aufträge, Webseiten beobachten, Morgenbrief, Tagesplan, Ziele, Schulweg-Wächter,
  Abos & Fristen, Gemeinsame Listen, Monatsbericht, Zuhause, Finanzen) + Gesprächsmodus + Vorlesen + Support in der App.

## Seiten
1. Willkommen: 4 Kacheln (Termine, To-dos, Schule, dunkelblaue Pro-Kachel „+ 12 mehr“), „Ein Tag. Ein Assistent.“, Kostenlos starten / Anmelden.
2. Tarif wählen: Monatlich/Jährlich, Pro-Karte „Alles drin“, Kostenlos-Karte, „Pro 7 Tage kostenlos testen“.
3. Heute: Kopf (Profilbild · Heute · Glocke), Datum klein, „Guten Morgen, Name“ mit Wetter im hellblauen Himmel,
   „Dein Tag“ als ein weißer Block mit Uhrzeit in der Zeile, darunter 3 Zahlen (Termine, To-dos, Hausaufgaben).
4. Cockpit: 6 weiße Kacheln mit Status (Planen, Schule, Wetter, Unterwegs, Mitschriften, Wecker), „Schnell erreichbar“ als kleine Knöpfe,
   unten „12 weitere Funktionen mit Pro“ (Pro-Nutzer sehen ihre Pro-Kacheln).
5. Assistent: links Verlauf, rechts Gesprächsmodus (Pro). Leer: „Was kann ich für dich tun?“ + 4 Startkarten.
   Eigene Blasen dunkelblau, YPA weiß mit Aktionen (In Kalender, Ändern, Vorlesen). Verlauf = eigene Seite mit „＋ Neuer Chat“.
   Gesprächsmodus: Kreis mit Balken (bewegt sich, wenn YPA spricht), 3 Knöpfe: Stumm, Lautsprecher, rotes ✕.
6. Planen: Knöpfe Alles/Termine/To-dos/Erinnerungen, Zeitleiste Heute + Morgen gleich aufgebaut, To-dos haken sich selbst ab.
7. Schule: Tage-Knöpfe, je Stunde eine Karte mit großer Uhrzeit, läuft = hellblau, entfällt = hellorange, Hausaufgaben-Karte.
8. Wetter: blauer Himmel, große Temperatur, Stunden, 3 Tage, Tipp.
9. Unterwegs: Von/Nach, Karte „Beste Verbindung · pünktlich“ mit Los in X Min / Wecker stellen, 2 weitere Verbindungen,
   Kartenausschnitt der Route (freie Vektorkarte im Apple-Stil, weiche blaue Linie).
10. Mitschriften: große Karte „Aufnahme starten“; während Aufnahme Wellen, Zeit, Pause + Stopp; Liste „Zuletzt“.
11. Zuhause (Pro): Raum-Knöpfe, Szenen, Geräte als Kacheln (an = hellblau, aus = grau), Tippen → Blatt mit Helligkeit, Farben, Warm/Kalt.
12. Finanzen (Pro): Ring „übrig“, Fristen (hellorange), Abos-Liste.
13. Ich: Name + Tarif, Pro-Karte mit „Heute X von 30 Antworten“, 4 Kacheln (Einrichtung, Dein Assistent, Mitteilungen, Nicht stören),
   3 Zeilen (Hilfe & Support, Datenschutz & Konto, Über YPA & Rechtliches), Abmelden.
14. Einrichtung: „2 von 5 fertig“ mit Strichen, Karte „Nächster Schritt“, Liste verbunden/offen, Weitere Dienste.
15. Gesperrte Pro-Funktion: ganze Seite, Kreis mit Symbol, PRO, Name, Satz, 3 Vorteile, „7 Tage kostenlos testen“ / „Nicht jetzt“.
16. Admin: Nutzer-Karte mit Linie, Kacheln Warten (orange), Antwortzeit, KI-Kosten, Fehler, Liste.

## Schritte beim Einbau
1. Kopfleiste einheitlich, Logo weg
2. Tabs + Cockpit-Seite
3. Heute
4. Assistent + Verlauf + Gesprächsmodus (Pro)
5. Unterseiten (Planen, Schule, Wetter, Unterwegs, Mitschriften)
6. Pro-Seiten (Zuhause, Finanzen) + gesperrte Pro-Funktion
7. Ich + Einrichtung + Admin
8. Tarife im Server: nur Kostenlos/Pro, neue Preise
9. Willkommen + Tarif wählen, Gummi-Effekt, Newsletter

**Stand:** 1–2 in v2.53/v2.54, 3–9 zusammen in v2.55 (Willkommen-Seite und Zuhause/Finanzen-Feinschliff offen, siehe `OFFEN.md`).
