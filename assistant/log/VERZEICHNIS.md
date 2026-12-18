# YPA – Wo liegt was?

Nur bei Bedarf die passende Datei öffnen.

## Oberfläche
- `app/web/index.html` – die ganze App (eine Datei: Heute, Chat, To-dos/Listen, Einstellungen, Admin).
- `app/web/sw.js` – Service Worker, App-Version (`CACHE = "ypa-v…"`).
- `app/web/icons/` – App-Symbole (Komet, Gold, Silber).

## Server (FastAPI)
- `app/webapp.py` – alle `/app/api/...`-Endpunkte, Anmeldung, Abo, E-Mails (`mail_user`).
- `app/main.py` – Start, Telegram/WhatsApp-Anbindung.
- `app/agent.py` – KI-Assistent (Werkzeuge, E-Mail-Versand `_smtp_send`).
- `app/llm.py`, `app/claude.py`, `app/toolsel.py`, `app/aicost.py`, `app/aikey.py` – KI-Anbindung, Werkzeugauswahl, Kosten.
- `app/tenants.py`, `app/db.py`, `app/config.py` – Konten, Datentresor, Einstellungen.
- `app/jobs.py` – geplante Aufgaben (Erinnerungen, Berichte).
- `app/premium.py`, `app/pro.py`, `app/paypal.py`, `app/legal.py`, `app/donate.py` – Abo, Zahlung, Rechtstexte, Unterstützung.
- `app/waitlist.py` – Warteliste (öffentliche Seite `/warteliste`, Admin-Ansicht).
- `app/lists.py`, `app/rezepte.py`, `app/kitchen.py` – geteilte Listen, Rezepte.
- `app/monthly.py`, `app/planner.py`, `app/reminders.py`, `app/routines.py` – Monatsbericht, Tagesplan, Erinnerungen.
- `app/school.py`, `app/homework.py`, `app/alarm.py`, `app/screentime.py`, `app/lights.py` – Schule, Wecker, Bildschirmzeit, Licht.
- `app/errors.py`, `app/watchdog.py`, `app/updates.py` – Fehlermeldung als Issue, Überwachung, Updates.
- `app/integrations/` – Kalender, Gmail, Stundenplan, Wetter, Bahn, Licht, Nachrichten.

## Sonstiges
- `deploy/` – Server-Skripte (Einrichtung, Auto-Update, Umzug).
- `tests/` – Tests (`python -m pytest -q`, schneller: `python dev/test.py`).
- `dev/` – Entwickler-Werkzeuge: `start.py` (Sitzungsbeginn), `lies.py` (nur Abschnitte lesen), `hoch.py` (sicher hochladen), `wo.py` (Code finden), `test.py` (passende Tests), `server.py` + `shot.js` (Test-App + Screenshot), `fertig.py` (Version + Protokoll), `design.py` + `design.js` (Design-Tafeln, Vorher/Nachher, Stile als Text).
- `OFFEN.md` – offene Punkte. `log/AENDERUNGEN.md` – Änderungsprotokoll.
