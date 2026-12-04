"""Apple iCloud Kalender über CalDAV (offizielle Schnittstelle, braucht ein app-spezifisches Passwort)."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from icalendar import Alarm, Calendar, Event

log = logging.getLogger(__name__)

# Wenn kein passender Kalender gewählt wurde, diese allgemeinen Namen bevorzugen
DEFAULT_CALENDARS = ["termine", "kalender", "calendar", "privat", "home", "persönlich"]

ICLOUD_URL = "https://caldav.icloud.com"
# Erinnerungen an jedem neuen Termin: 1 Woche und 2 Tage vorher
DEFAULT_ALARMS = (timedelta(days=7), timedelta(days=2))


def build_event_ical(summary: str, start: datetime | date, end: datetime | date | None = None,
                     location: str | None = None, description: str | None = None,
                     alarms: tuple[timedelta, ...] = DEFAULT_ALARMS, uid: str | None = None) -> str:
    cal = Calendar()
    cal.add("prodid", "-//WhatsApp-Assistent//DE")
    cal.add("version", "2.0")
    ev = Event()
    ev.add("uid", uid or f"{uuid.uuid4()}@assistent")
    ev.add("dtstamp", datetime.now(ZoneInfo("UTC")))
    ev.add("summary", summary)
    all_day = not isinstance(start, datetime)
    if end is None:
        end = start + (timedelta(days=1) if all_day else timedelta(hours=1))
    ev.add("dtstart", start)
    ev.add("dtend", end)
    if location:
        ev.add("location", location)
    if description:
        ev.add("description", description)
    for before in alarms:
        al = Alarm()
        al.add("action", "DISPLAY")
        al.add("description", summary)
        al.add("trigger", -before)
        ev.add_component(al)
    cal.add_component(ev)
    return cal.to_ical().decode()


def _to_local(value, tz: ZoneInfo) -> tuple[datetime, bool]:
    """Gibt (Zeitpunkt in lokaler Zone, ganztägig?) zurück."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=tz)
        return value.astimezone(tz), False
    return datetime(value.year, value.month, value.day, tzinfo=tz), True


def parse_events(ical_texts: list[str], tz: ZoneInfo, calendar_name: str = "") -> list[dict]:
    events = []
    for text in ical_texts:
        try:
            cal = Calendar.from_ical(text)
        except ValueError:
            continue
        for comp in cal.walk("VEVENT"):
            start_raw = comp.get("dtstart")
            if start_raw is None:
                continue
            start, all_day = _to_local(start_raw.dt, tz)
            end_raw = comp.get("dtend")
            end = _to_local(end_raw.dt, tz)[0] if end_raw is not None else start
            events.append({
                "uid": str(comp.get("uid", "")),
                "summary": str(comp.get("summary", "(ohne Titel)")),
                "start": start,
                "end": end,
                "all_day": all_day,
                "location": str(comp.get("location", "")) or None,
                "calendar": calendar_name,
            })
    events.sort(key=lambda e: e["start"])
    return events


def format_event(ev: dict) -> str:
    wd = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][ev["start"].weekday()]
    day = f"{wd} {ev['start']:%d.%m.}"
    when = f"{day} ganztägig" if ev["all_day"] else f"{day} {ev['start']:%H:%M}"
    loc = f" ({ev['location']})" if ev.get("location") else ""
    return f"{when} – {ev['summary']}{loc}"


class ICloudCalendar:
    def __init__(self, user: str, app_password: str, calendar_name: str, tz: ZoneInfo, url: str = ICLOUD_URL):
        self.user, self.password, self.calendar_name, self.tz, self.url = user, app_password, calendar_name, tz, url
        self._client = None

    @property
    def configured(self) -> bool:
        return bool(self.user and self.password)

    def _calendars(self):
        import caldav  # erst hier laden, damit Tests ohne Netz laufen
        if self._client is None:
            self._client = caldav.DAVClient(url=self.url, username=self.user, password=self.password)
        cals = self._client.principal().calendars()
        # Erinnerungslisten (VTODO) ausfiltern, nur Terminkalender
        result = []
        for c in cals:
            try:
                comps = [str(x).upper() for x in (c.get_supported_components() or [])]
            except Exception:  # noqa: BLE001 – manche Server liefern das nicht
                comps = []
            if not comps or any("VEVENT" in x for x in comps):
                result.append(c)
        if not result and cals:
            log.warning("Kein Kalender meldet VEVENT – nutze alle %d Kalender", len(cals))
            result = list(cals)
        return result

    def _target(self, name: str | None = None):
        cals = self._calendars()
        if not cals:
            raise RuntimeError("In deinem iCloud-Konto wurde kein Kalender gefunden")
        names = [(c.name or "").strip() for c in cals]
        lower = [n.lower() for n in names]
        for want in [name, self.calendar_name]:
            w = (want or "").strip().lower()
            if not w:
                continue
            if w in lower:
                return cals[lower.index(w)]
            for i, n in enumerate(lower):  # Teiltreffer, z. B. "Schule" -> "Schulische Überprüfungen"
                if n and (w in n or n in w):
                    return cals[i]
            log.warning("Kalender '%s' nicht gefunden (vorhanden: %s)", want, names)
        for pref in DEFAULT_CALENDARS:
            if pref in lower:
                return cals[lower.index(pref)]
        return cals[0]

    def _names_sync(self) -> list[str]:
        return [(c.name or "").strip() for c in self._calendars()]

    def _list_sync(self, start: datetime, end: datetime) -> list[dict]:
        out = []
        for c in self._calendars():
            objs = c.search(start=start, end=end, event=True, expand=True)
            out += parse_events([o.data for o in objs], self.tz, c.name or "")
        # Nur Termine, die wirklich im Zeitraum liegen
        out = [e for e in out if (e["end"] > start or e["start"] >= start) and e["start"] < end]
        out.sort(key=lambda e: e["start"])
        return out

    def _add_sync(self, ical: str, calendar: str | None = None) -> str:
        cal = self._target(calendar)
        cal.save_event(ical)
        return cal.name or ""

    async def list_events(self, start: datetime, end: datetime) -> list[dict]:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet (ICLOUD_USER / ICLOUD_APP_PASSWORD)")
        return await asyncio.to_thread(self._list_sync, start, end)

    async def add_event(self, summary: str, start: datetime | date, end: datetime | date | None = None,
                        location: str | None = None, description: str | None = None,
                        calendar: str | None = None) -> str:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet (ICLOUD_USER / ICLOUD_APP_PASSWORD)")
        ical = build_event_ical(summary, start, end, location, description)
        return await asyncio.to_thread(self._add_sync, ical, calendar)

    async def calendar_names(self) -> list[str]:
        if not self.configured:
            return []
        return await asyncio.to_thread(self._names_sync)
