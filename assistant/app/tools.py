"""Funktionen, die Gemini aufrufen darf („Function Calling“).

Gemini entscheidet anhand deiner Nachricht, welche Funktion es braucht, z. B.
„Am 20.12. hab ich eine Mathe-Arbeit“ -> add_calendar_event(title="Mathe-Arbeit", date="2026-12-20").
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from . import kitchen, market
from .integrations import news
from .integrations.db_transport import format_journeys
from .integrations.icloud_calendar import format_event
from .integrations.untis import format_day
from .services import Services

log = logging.getLogger(__name__)


def _obj(props: dict, required: list[str] | None = None) -> dict:
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}
B = {"type": "boolean"}

DECLARATIONS = [
    {"name": "get_calendar_events", "description": "Termine aus dem iCloud-Kalender abrufen.",
     "parameters": _obj({"start_date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "days": {**I, "description": "Anzahl Tage ab start_date, Standard 7"}})},
    {"name": "add_calendar_event",
     "description": "Termin in den iCloud-Kalender eintragen. Bekommt automatisch Erinnerungen 1 Woche und 2 Tage vorher. "
                    "Ohne Uhrzeit wird es ein ganztägiger Termin.",
     "parameters": _obj({"title": S, "date": {**S, "description": "YYYY-MM-DD"},
                         "start_time": {**S, "description": "HH:MM, leer = ganztägig"},
                         "end_time": {**S, "description": "HH:MM, optional"},
                         "location": S, "notes": S,
                         "calendar": {**S, "description": "Name des passenden Kalenders aus der Liste 'Verfügbare "
                                                          "Kalender' im Systemprompt"}}, ["title", "date"])},
    {"name": "add_todo", "description": "Neues To-do speichern.",
     "parameters": _obj({"text": S, "due": {**S, "description": "YYYY-MM-DD optional"}}, ["text"])},
    {"name": "list_todos", "description": "Offene To-dos auflisten."},
    {"name": "complete_todo", "description": "To-do als erledigt markieren (ID aus list_todos).",
     "parameters": _obj({"todo_id": I}, ["todo_id"])},
    {"name": "get_emails", "description": "Gmail lesen: ungelesene Mails oder Suche im Gmail-Suchformat.",
     "parameters": _obj({"query": {**S, "description": "z. B. 'from:schule newer_than:3d'; leer = ungelesene"},
                         "limit": I})},
    {"name": "read_email", "description": "Eine Mail vollständig lesen (uid aus get_emails).",
     "parameters": _obj({"uid": S}, ["uid"])},
    {"name": "find_connections", "description": "Bus-/Bahnverbindungen (Fahrplan der Deutschen Bahn) suchen.",
     "parameters": _obj({"origin": {**S, "description": "Start-Haltestelle; leer = Heimathaltestelle"},
                         "destination": S,
                         "date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "time": {**S, "description": "HH:MM, Standard jetzt"},
                         "arrive_by": {**B, "description": "true = Ankunftszeit statt Abfahrtszeit"}},
                        ["destination"])},
    {"name": "list_lights", "description": "Govee-Lampen auflisten."},
    {"name": "control_lights", "description": "Govee-Licht steuern: an/aus, Helligkeit, Farbe.",
     "parameters": _obj({"device": {**S, "description": "Lampenname oder leer für alle"},
                         "power": {**B, "description": "true = an, false = aus"},
                         "brightness": {**I, "description": "1-100"},
                         "color": {**S, "description": "z. B. rot, blau, warmweiß oder #RRGGBB"}})},
    {"name": "get_timetable", "description": "Untis-Stundenplan abrufen.",
     "parameters": _obj({"date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "days": {**I, "description": "Anzahl Tage, Standard 1"}})},
    {"name": "get_grades", "description": "Noten und Durchschnitte anzeigen.",
     "parameters": _obj({"subject": {**S, "description": "Fach, leer = alle"}})},
    {"name": "add_grade", "description": "Neue Note eintragen.",
     "parameters": _obj({"subject": S, "grade": {**N, "description": "z. B. 2 oder 2.5"},
                         "weight": {**N, "description": "Gewichtung, Standard 1 (Schulaufgabe z. B. 2)"},
                         "kind": {**S, "description": "z. B. Schulaufgabe, Ex, mündlich"},
                         "date": {**S, "description": "YYYY-MM-DD"}}, ["subject", "grade"])},
    {"name": "delete_grade", "description": "Falsch eingetragene Note löschen (ID aus get_grades).",
     "parameters": _obj({"grade_id": I}, ["grade_id"])},
    {"name": "kitchen_duty_answer", "description": "Antwort auf Küchendienst-Frage: erledigt ja/nein.",
     "parameters": _obj({"done": B}, ["done"])},
    {"name": "get_news", "description": "Aktuelle wichtige Nachrichten (Tagesschau)."},
    {"name": "market_status", "description": "Ist die New Yorker Börse heute/gerade offen?"},
    {"name": "web_search", "description": "Im Internet recherchieren (Google). Für aktuelle Infos und um Fakten "
                                          "oder Korrekturen zu überprüfen. Liefert Antwort und Quellen.",
     "parameters": _obj({"query": {**S, "description": "Suchfrage, möglichst konkret"}}, ["query"])},
    {"name": "remember", "description": "Etwas dauerhaft merken: Fakten über mich, Personen, Vorlieben, Gewohnheiten, "
                                        "Korrekturen. Kurz und eindeutig formulieren.",
     "parameters": _obj({"fact": S}, ["fact"])},
    {"name": "forget", "description": "Eine gemerkte Sache löschen (ID aus der Gedächtnis-Liste).",
     "parameters": _obj({"memory_id": I}, ["memory_id"])},
    {"name": "list_memories", "description": "Alles auflisten, was du dir über mich gemerkt hast."},
]


WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _parse_date(value: str | None, default: date) -> date:
    return date.fromisoformat(value) if value else default


def _parse_time(value: str | None) -> time | None:
    if not value:
        return None
    h, m = value.strip().split(":")[:2]
    return time(int(h), int(m))


def grade_report(rows: list[dict]) -> dict:
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_subject[r["subject"]].append(r)
    subjects = {}
    for subj, items in sorted(by_subject.items()):
        wsum = sum(i["weight"] for i in items)
        avg = sum(i["grade"] * i["weight"] for i in items) / wsum if wsum else None
        subjects[subj] = {
            "average": round(avg, 2) if avg is not None else None,
            "grades": [{"id": i["id"], "grade": i["grade"], "weight": i["weight"], "kind": i["kind"], "date": i["date"]}
                       for i in items],
        }
    avgs = [v["average"] for v in subjects.values() if v["average"] is not None]
    return {"subjects": subjects, "overall_average": round(sum(avgs) / len(avgs), 2) if avgs else None}


class ToolRunner:
    def __init__(self, svc: Services):
        self.svc = svc

    async def calendar_names(self) -> list[str]:
        """Kalendernamen aus iCloud, 6 Stunden zwischengespeichert."""
        store = self.svc.store
        cached = store.get("icloud_calendars")
        now = self.svc.now().timestamp()
        if cached and now - cached.get("ts", 0) < 6 * 3600:
            return cached["names"]
        try:
            names = await self.svc.calendar.calendar_names()
        except Exception:  # noqa: BLE001
            log.exception("Kalenderliste nicht abrufbar")
            return cached["names"] if cached else []
        store.set("icloud_calendars", {"ts": now, "names": names})
        return names

    async def run(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            return {"error": f"Unbekannte Funktion {name}"}
        try:
            return await fn(**(args or {}))
        except Exception as e:  # noqa: BLE001 – Fehler an Gemini zurückgeben, damit es dir erklärt wird
            log.exception("Tool %s fehlgeschlagen", name)
            return {"error": str(e)}

    # --- Kalender ---------------------------------------------------------
    async def t_get_calendar_events(self, start_date: str | None = None, days: int = 7) -> dict:
        now = self.svc.now()
        start_d = _parse_date(start_date, now.date())
        start = datetime.combine(start_d, time(0), self.svc.settings.tz)
        events = await self.svc.calendar.list_events(start, start + timedelta(days=int(days or 7)))
        return {"events": [format_event(e) for e in events]}

    async def t_add_calendar_event(self, title: str, date: str, start_time: str | None = None,
                                   end_time: str | None = None, location: str | None = None,
                                   notes: str | None = None, calendar: str | None = None) -> dict:
        d = _parse_date(date, self.svc.now().date())
        st, et = _parse_time(start_time), _parse_time(end_time)
        tz = self.svc.settings.tz
        if st:
            start = datetime.combine(d, st, tz)
            end = datetime.combine(d, et, tz) if et else start + timedelta(hours=1)
            if end <= start:
                end += timedelta(days=1)
        else:
            start, end = d, None
        cal_name = await self.svc.calendar.add_event(title, start, end, location, notes, calendar=calendar)
        return {"ok": True, "calendar": cal_name, "date": d.isoformat(), "weekday": WEEKDAYS_DE[d.weekday()],
                "time": start_time or "ganztägig", "reminders": "1 Woche und 2 Tage vorher"}

    # --- To-dos -----------------------------------------------------------
    async def t_add_todo(self, text: str, due: str | None = None) -> dict:
        return {"ok": True, "id": self.svc.store.add_todo(text, due)}

    async def t_list_todos(self) -> dict:
        return {"todos": self.svc.store.open_todos()}

    async def t_complete_todo(self, todo_id: int) -> dict:
        return {"ok": self.svc.store.complete_todo(int(todo_id))}

    # --- Gmail ------------------------------------------------------------
    async def t_get_emails(self, query: str | None = None, limit: int = 8) -> dict:
        if not self.svc.gmail.configured:
            return {"error": "Gmail ist noch nicht eingerichtet (GMAIL_USER / GMAIL_APP_PASSWORD)"}
        limit = min(int(limit or 8), 20)
        mails = await (self.svc.gmail.search(query, limit) if query else self.svc.gmail.unread(limit))
        return {"emails": mails}

    async def t_read_email(self, uid: str) -> dict:
        mail = await self.svc.gmail.read(str(uid))
        return {"email": mail} if mail else {"error": "Mail nicht gefunden"}

    # --- Verbindungen -----------------------------------------------------
    async def t_find_connections(self, destination: str, origin: str | None = None, date: str | None = None,
                                 time: str | None = None, arrive_by: bool = False) -> dict:
        origin = origin or self.svc.settings.home_stop
        if not origin:
            return {"error": "Bitte Start-Haltestelle nennen (oder HOME_STOP einrichten)."}
        now = self.svc.now()
        when = None
        if date or time:
            d = _parse_date(date, now.date())
            t = _parse_time(time) or now.time().replace(second=0, microsecond=0)
            when = datetime.combine(d, t, self.svc.settings.tz)
        journeys = await self.svc.transit.journeys(origin, destination, when, bool(arrive_by))
        return {"connections": format_journeys(journeys)}

    # --- Licht ------------------------------------------------------------
    async def t_list_lights(self) -> dict:
        if not self.svc.govee.configured:
            return {"error": "Govee ist noch nicht eingerichtet (GOVEE_API_KEY)"}
        return {"lights": [d.get("deviceName") for d in await self.svc.govee.devices(refresh=True)]}

    async def t_control_lights(self, device: str | None = None, power: bool | None = None,
                               brightness: int | None = None, color: str | None = None) -> dict:
        if not self.svc.govee.configured:
            return {"error": "Govee ist noch nicht eingerichtet (GOVEE_API_KEY)"}
        if (color or brightness) and power is None:
            power = True
        names = await self.svc.govee.control(device, power, brightness, color)
        return {"ok": True, "lights": names}

    # --- Stundenplan ------------------------------------------------------
    async def t_get_timetable(self, date: str | None = None, days: int = 1) -> dict:
        start = _parse_date(date, self.svc.now().date())
        out = {}
        for i in range(max(1, min(int(days or 1), 7))):
            d = start + timedelta(days=i)
            lessons = await self.svc.lessons(d, use_cache=False)
            if lessons is None:
                return {"error": "Untis ist noch nicht eingerichtet oder nicht erreichbar"}
            out[d.isoformat()] = format_day(lessons)
        return {"timetable": out}

    # --- Noten ------------------------------------------------------------
    async def t_get_grades(self, subject: str | None = None) -> dict:
        return grade_report(self.svc.store.grades(subject))

    async def t_add_grade(self, subject: str, grade: float, weight: float = 1, kind: str | None = None,
                          date: str | None = None) -> dict:
        g = float(grade)
        if not 1 <= g <= 6:
            return {"error": "Note muss zwischen 1 und 6 liegen"}
        gid = self.svc.store.add_grade(subject, g, float(weight or 1), kind, date or self.svc.now().date().isoformat())
        report = grade_report(self.svc.store.grades(subject))
        return {"ok": True, "id": gid, "new_average": report["subjects"].get(subject.strip(), {}).get("average")}

    async def t_delete_grade(self, grade_id: int) -> dict:
        return {"ok": self.svc.store.delete_grade(int(grade_id))}

    # --- Sonstiges --------------------------------------------------------
    async def t_kitchen_duty_answer(self, done: bool) -> dict:
        return {"reply": kitchen.answer(self.svc, self.svc.now(), bool(done))}

    async def t_get_news(self) -> dict:
        return {"headlines": await news.headlines()}

    async def t_web_search(self, query: str) -> dict:
        if self.svc.llm is None:
            return {"error": "Websuche nicht verfügbar"}
        return await self.svc.llm.search(query)

    async def t_remember(self, fact: str) -> dict:
        return {"ok": True, "id": self.svc.store.add_memory(fact)}

    async def t_forget(self, memory_id: int) -> dict:
        return {"ok": self.svc.store.delete_memory(int(memory_id))}

    async def t_list_memories(self) -> dict:
        return {"memories": self.svc.store.memories()}

    async def t_market_status(self) -> dict:
        return {"status": market.status(self.svc.now())}
