"""Apple iCloud Kalender über CalDAV (offizielle Schnittstelle, braucht ein app-spezifisches Passwort)."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import re
import time as _time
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


RRULES = {"weekly": {"freq": "weekly"}, "biweekly": {"freq": "weekly", "interval": 2},
          "monthly": {"freq": "monthly"}, "monthly_nth": {"freq": "monthly"}, "yearly": {"freq": "yearly"}}


def build_event_ical(summary: str, start: datetime | date, end: datetime | date | None = None,
                     location: str | None = None, description: str | None = None,
                     alarms: tuple[timedelta, ...] = DEFAULT_ALARMS, uid: str | None = None,
                     repeat: str | None = None, until: date | None = None) -> str:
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
    if repeat in RRULES:
        rule = dict(RRULES[repeat])
        if repeat == "monthly_nth":
            d0 = start.date() if isinstance(start, datetime) else start
            rule["byday"] = f"{(d0.day - 1) // 7 + 1}{['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'][d0.weekday()]}"
        if until:
            rule["until"] = until
        ev.add("rrule", rule)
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
                "recurring": comp.get("rrule") is not None or comp.get("recurrence-id") is not None,
            })
    events.sort(key=lambda e: e["start"])
    return events


_KEEP = object()


def edit_event_ical(text: str, summary=None, start=None, end=None, location=_KEEP, description=_KEEP) -> str:
    """Ändert einen Termin im iCal-Text. Wird nur der Beginn geändert, bleibt die Dauer gleich.
    Erinnerungen und alle anderen Angaben bleiben erhalten."""
    cal = Calendar.from_ical(text)
    events = [c for c in cal.walk("VEVENT") if c.get("recurrence-id") is None] or list(cal.walk("VEVENT"))
    if not events:
        raise RuntimeError("Termin hat keinen Inhalt")
    ev = events[0]
    old_start = ev.get("dtstart").dt if ev.get("dtstart") is not None else None
    old_end = ev.get("dtend").dt if ev.get("dtend") is not None else None
    if summary:
        ev.pop("summary", None)
        ev.add("summary", summary)
        for al in ev.walk("VALARM"):
            al.pop("description", None)
            al.add("description", summary)
    if start is not None:
        all_day = not isinstance(start, datetime)
        if end is None:
            if old_start is not None and old_end is not None and \
                    isinstance(old_start, datetime) == isinstance(start, datetime):
                end = start + (old_end - old_start)
            else:
                end = start + (timedelta(days=1) if all_day else timedelta(hours=1))
        ev.pop("dtstart", None)
        ev.add("dtstart", start)
    if end is not None:
        ev.pop("dtend", None)
        ev.pop("duration", None)
        ev.add("dtend", end)
    for key, val in (("location", location), ("description", description)):
        if val is not _KEEP:
            ev.pop(key, None)
            if val:
                ev.add(key, val)
    ev.pop("dtstamp", None)
    ev.add("dtstamp", datetime.now(ZoneInfo("UTC")))
    seq = int(ev.get("sequence", 0)) + 1
    ev.pop("sequence", None)
    ev.add("sequence", seq)
    return cal.to_ical().decode()


def format_event(ev: dict) -> str:
    wd = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][ev["start"].weekday()]
    day = f"{wd} {ev['start']:%d.%m.}"
    when = f"{day} ganztägig" if ev["all_day"] else f"{day} {ev['start']:%H:%M}"
    loc = f" ({ev['location']})" if ev.get("location") else ""
    return f"{when} – {ev['summary']}{loc}"


class CalendarAuthError(RuntimeError):
    """iCloud lehnt die Anmeldung ab (falsches/abgelaufenes App-Passwort) – kein Programmfehler."""


class CalendarOfflineError(RuntimeError):
    """iCloud ist gerade nicht erreichbar (Netz/TLS-Abbruch) – kein Programmfehler, später erneut versuchen."""


_NET_ERRORS = {"ConnectionError", "SSLError", "Timeout", "ConnectTimeout", "ReadTimeout", "ProtocolError", "MaxRetryError"}


def _is_network_error(e: Exception) -> bool:
    return isinstance(e, OSError) or any(k.__name__ in _NET_ERRORS for k in type(e).__mro__)


def _is_auth_error(e: Exception) -> bool:
    return type(e).__name__ == "AuthorizationError" or "Unauthorized" in str(e)


CALS_TTL = 600  # Sekunden: so lange gilt die Liste der Kalender


class ICloudCalendar:
    def __init__(self, user: str, app_password: str, calendar_name: str, tz: ZoneInfo, url: str = ICLOUD_URL):
        self.user, self.password, self.calendar_name, self.tz, self.url = user, app_password, calendar_name, tz, url
        self._client = None
        self._cal_cache: tuple[float, list] | None = None  # (Zeit, Kalender) – spart 2+ Abfragen je Aufruf

    @property
    def configured(self) -> bool:
        return bool(self.user and self.password)

    def _calendars(self):
        import caldav  # erst hier laden, damit Tests ohne Netz laufen
        cals = None
        for attempt in (1, 2):  # iCloud lehnt ab und zu kurz ab → einmal mit frischer Verbindung neu versuchen
            if self._client is None:
                self._client = caldav.DAVClient(url=self.url, username=self.user, password=self.password)
            try:
                cals = self._client.principal().calendars()
                break
            except Exception as e:
                auth, net = _is_auth_error(e), _is_network_error(e)
                if not (auth or net):
                    raise
                self._client = None  # frische Verbindung (z. B. nach abgebrochener HTTP/3-Verbindung)
                if attempt == 2:
                    if auth:
                        raise CalendarAuthError("iCloud lehnt die Anmeldung ab – bitte das App-Passwort prüfen.") from None
                    raise CalendarOfflineError(f"iCloud gerade nicht erreichbar: {type(e).__name__}") from None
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

    def _known(self) -> list:
        """Kalenderliste, 10 Minuten gemerkt (sie ändert sich selten, der Abruf dauert bei iCloud lange)."""
        c = self._cal_cache
        if c and _time.monotonic() - c[0] < CALS_TTL:
            return c[1]
        cals = self._calendars()
        self._cal_cache = (_time.monotonic(), cals)
        return cals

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

    def _colors_sync(self) -> dict[str, str]:
        """Farben der Kalender, wie sie in iCloud eingestellt sind (#RRGGBB)."""
        from caldav.elements.ical import CalendarColor
        out = {}
        for c in self._known():
            try:
                col = str(c.get_property(CalendarColor()) or "").strip()
            except Exception:  # noqa: BLE001 – Farbe ist nur schön, nicht nötig
                col = ""
            if re.fullmatch(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", col):
                out[(c.name or "").strip()] = col[:7].lower()
        return out

    def _names_sync(self) -> list[str]:
        return [(c.name or "").strip() for c in self._known()]

    def _list_sync(self, start: datetime, end: datetime) -> list[dict]:
        def one(c) -> list[dict]:
            objs = c.search(start=start, end=end, event=True, expand=True)
            return parse_events([o.data for o in objs], self.tz, c.name or "")

        cals, out = self._known(), []
        try:  # alle Kalender gleichzeitig fragen – dauert so lange wie der langsamste, nicht wie alle zusammen
            with ThreadPoolExecutor(max_workers=min(6, max(1, len(cals)))) as ex:
                for part in ex.map(one, cals):
                    out += part
        except Exception:  # noqa: BLE001 – Verbindung abgelaufen o. Ä.: einmal frisch und nacheinander
            log.info("Kalender: gleichzeitiger Abruf fehlgeschlagen, versuche es nacheinander", exc_info=True)
            self._cal_cache, out = None, []
            for c in self._known():
                out += one(c)
        # Nur Termine, die wirklich im Zeitraum liegen
        out = [e for e in out if (e["end"] > start or e["start"] >= start) and e["start"] < end]
        out.sort(key=lambda e: e["start"])
        return out

    def _add_sync(self, ical: str, calendar: str | None = None) -> str:
        cal = self._target(calendar)
        cal.save_event(ical)
        return cal.name or ""

    def _find_sync(self, uid: str):
        for c in self._calendars():
            try:
                return c, c.event_by_uid(uid)
            except Exception:  # noqa: BLE001 – nicht in diesem Kalender
                continue
        raise RuntimeError("Diesen Termin habe ich im Kalender nicht gefunden (schon gelöscht?)")

    def _delete_sync(self, uid: str) -> str:
        cal, obj = self._find_sync(uid)
        obj.delete()
        return cal.name or ""

    def _update_sync(self, uid: str, changes: dict, calendar: str | None) -> str:
        cal, obj = self._find_sync(uid)
        new_ical = edit_event_ical(obj.data, **changes)
        target = self._target(calendar) if calendar else cal
        if target.url != cal.url:  # in einen anderen Kalender verschieben
            target.save_event(new_ical)
            obj.delete()
        else:
            obj.data = new_ical
            obj.save()
        return target.name or ""

    async def delete_event(self, uid: str) -> str:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet")
        return await asyncio.to_thread(self._delete_sync, uid)

    async def update_event(self, uid: str, changes: dict, calendar: str | None = None) -> str:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet")
        return await asyncio.to_thread(self._update_sync, uid, changes, calendar)

    async def list_events(self, start: datetime, end: datetime) -> list[dict]:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet (ICLOUD_USER / ICLOUD_APP_PASSWORD)")
        return await asyncio.to_thread(self._list_sync, start, end)

    async def add_event(self, summary: str, start: datetime | date, end: datetime | date | None = None,
                        location: str | None = None, description: str | None = None,
                        calendar: str | None = None, uid: str | None = None,
                        repeat: str | None = None, until: date | None = None) -> str:
        if not self.configured:
            raise RuntimeError("iCloud ist noch nicht eingerichtet (ICLOUD_USER / ICLOUD_APP_PASSWORD)")
        ical = build_event_ical(summary, start, end, location, description, uid=uid, repeat=repeat, until=until)
        return await asyncio.to_thread(self._add_sync, ical, calendar)

    async def calendar_colors(self) -> dict[str, str]:
        if not self.configured:
            return {}
        now = _time.monotonic()
        if getattr(self, "_col_cache", None) and now - self._col_cache[0] < 3600:  # Farben ändern sich selten
            return self._col_cache[1]
        cols = await asyncio.to_thread(self._colors_sync)
        self._col_cache = (now, cols)
        return cols

    async def calendar_names(self) -> list[str]:
        if not self.configured:
            return []
        return await asyncio.to_thread(self._names_sync)
