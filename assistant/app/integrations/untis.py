"""WebUntis-Stundenplan über die JSON-RPC-Schnittstelle von WebUntis."""
from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import httpx


def _ud(d: date) -> int:
    return int(d.strftime("%Y%m%d"))


def _ut(v: int) -> time:
    return time(v // 100, v % 100)


def parse_timetable(periods: list[dict], tz: ZoneInfo) -> list[dict]:
    lessons = []
    for p in periods:
        d = datetime.strptime(str(p["date"]), "%Y%m%d").date()
        su = p.get("su") or [{}]
        lessons.append({
            "date": d,
            "start": datetime.combine(d, _ut(p["startTime"]), tz),
            "end": datetime.combine(d, _ut(p["endTime"]), tz),
            "subject": su[0].get("name", p.get("lstext", "?")) or "?",
            "subject_long": su[0].get("longname", ""),
            "room": ", ".join(r.get("name", "") for r in p.get("ro", []) if r.get("name")),
            "teacher": ", ".join(t.get("name", "") for t in p.get("te", []) if t.get("name")),
            "cancelled": p.get("code") == "cancelled",
            "info": " ".join(x for x in (p.get("substText"), p.get("info"), p.get("lstext")) if x),
        })
    lessons.sort(key=lambda x: (x["start"], x["subject"]))
    return lessons


def school_span(lessons: list[dict]) -> tuple[datetime, datetime] | None:
    """Beginn der ersten und Ende der letzten stattfindenden Stunde."""
    active = [x for x in lessons if not x["cancelled"]]
    if not active:
        return None
    return min(x["start"] for x in active), max(x["end"] for x in active)


def format_day(lessons: list[dict]) -> str:
    if not lessons:
        return "Kein Unterricht 🎉"
    lines = []
    for x in lessons:
        mark = "❌ entfällt: " if x["cancelled"] else ""
        room = f" ({x['room']})" if x["room"] else ""
        info = f" – {x['info']}" if x["info"] else ""
        lines.append(f"{x['start']:%H:%M}–{x['end']:%H:%M} {mark}{x['subject']}{room}{info}")
    return "\n".join(lines)


class Untis:
    def __init__(self, server: str, school: str, user: str, password: str, tz: ZoneInfo,
                 client: httpx.AsyncClient | None = None):
        self.server = server.replace("https://", "").strip("/")
        self.school, self.user, self.password, self.tz = school, user, password, tz
        self.client = client or httpx.AsyncClient(timeout=20)

    @property
    def configured(self) -> bool:
        return all((self.server, self.school, self.user, self.password))

    @property
    def _url(self) -> str:
        return f"https://{self.server}/WebUntis/jsonrpc.do"

    async def _rpc(self, method: str, params: dict, session: str | None = None) -> dict:
        cookies = {"JSESSIONID": session} if session else None
        r = await self.client.post(self._url, params={"school": self.school}, cookies=cookies,
                                   json={"id": "1", "method": method, "params": params, "jsonrpc": "2.0"})
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise RuntimeError(f"Untis-Fehler: {data['error'].get('message', data['error'])}")
        return data.get("result")

    async def timetable(self, start: date, end: date | None = None) -> list[dict]:
        if not self.configured:
            raise RuntimeError("Untis ist noch nicht eingerichtet (UNTIS_SERVER/SCHOOL/USER/PASSWORD)")
        end = end or start
        auth = await self._rpc("authenticate", {"user": self.user, "password": self.password, "client": "assistent"})
        sid = auth["sessionId"]
        try:
            if auth.get("personId"):
                element = {"id": auth["personId"], "type": auth.get("personType", 5)}
            else:
                element = {"id": auth["klasseId"], "type": 1}
            periods = await self._rpc("getTimetable", {"options": {
                "element": element, "startDate": _ud(start), "endDate": _ud(end),
                "showSubstText": True, "showInfo": True, "showLsText": True,
                "subjectFields": ["name", "longname"], "roomFields": ["name"], "teacherFields": ["name"],
            }}, sid)
        finally:
            try:
                await self._rpc("logout", {}, sid)
            except Exception:  # noqa: BLE001
                pass
        return parse_timetable(periods or [], self.tz)
