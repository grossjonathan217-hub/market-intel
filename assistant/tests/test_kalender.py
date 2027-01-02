import re
from datetime import date

from tests.test_webapp import _client


def _owner(svc, settings):
    client, sent = _client(svc, settings)
    client.post("/app/api/login/code")
    code = re.search(r"\*(\d{6})\*", sent[-1]["text"]).group(1)
    assert client.post("/app/api/login", json={"code": code}).status_code == 200
    return client


def test_month_events_colors_and_check(svc, settings, berlin):
    client = _owner(svc, settings)
    svc.calendar.events = [
        {"uid": "1", "summary": "Zahnarzt", "start": berlin(2026, 12, 14, 16), "end": berlin(2026, 12, 14, 17),
         "calendar": "Termine"},
        {"uid": "2", "summary": "Ferien", "start": berlin(2026, 12, 21), "end": berlin(2026, 12, 22), "all_day": True,
         "calendar": "Training"},
        {"uid": "3", "summary": "Weit weg", "start": berlin(2027, 3, 1, 9), "end": berlin(2027, 3, 1, 10)},
    ]

    async def colors():
        return {"Termine": "#ff0000"}
    svc.calendar.calendar_colors = colors
    assert client.get("/app/api/calendar/month?m=2026-13").status_code == 400
    assert client.get("/app/api/calendar/month?m=Dez").status_code == 400
    r = client.get("/app/api/calendar/month?m=2026-12").json()
    assert r["connected"] is True
    titles = [e["title"] for e in r["events"]]
    assert titles == ["Zahnarzt", "Ferien"]
    z = r["events"][0]
    assert z["date"] == "2026-12-14" and z["time"] == "16:00" and z["color"] == "#ff0000"
    names = client.get("/app/api/calendar/names").json()
    assert names["connected"] and names["calendars"][0] == {"name": "Termine", "color": "#ff0000"}


def test_add_event_all_day_and_timed(svc, settings):
    client = _owner(svc, settings)
    assert client.post("/app/api/calendar/add", json={"title": "", "date": "2026-12-20"}).status_code == 400
    assert client.post("/app/api/calendar/add", json={"title": "X", "date": "kaputt"}).status_code == 400
    assert client.post("/app/api/calendar/add", json={"title": "X", "date": "2026-12-20", "time": "25:00"}).status_code == 400
    r = client.post("/app/api/calendar/add", json={"title": "Kino", "date": "2026-12-20", "time": "19:30",
                                                   "calendar": "Training"})
    assert r.status_code == 200 and r.json()["calendar"] == "Training"
    a = svc.calendar.added[-1]
    assert a["summary"] == "Kino" and a["start"].hour == 19 and (a["end"] - a["start"]).seconds == 3600
    client.post("/app/api/calendar/add", json={"title": "Oma Geburtstag", "date": "2026-12-24"})
    a = svc.calendar.added[-1]
    assert a["start"] == date(2026, 12, 24) and a["end"] is None and a["calendar"] is None


def test_not_connected(svc, settings):
    client = _owner(svc, settings)
    svc.calendar.configured = False
    assert client.get("/app/api/calendar/month?m=2026-12").json() == {"connected": False, "events": []}
    assert client.post("/app/api/calendar/add", json={"title": "X", "date": "2026-12-20"}).status_code == 400


def _slow_month(svc, berlin, log):
    svc.calendar.events = [{"uid": "1", "summary": "Zahnarzt", "start": berlin(2026, 12, 14, 16),
                            "end": berlin(2026, 12, 14, 17), "calendar": "Termine"}]
    orig = svc.calendar.list_events

    async def list_events(start, end):
        log.append(start)
        return await orig(start, end)
    svc.calendar.list_events = list_events


def test_month_is_instant_second_time_and_refreshes(svc, settings, berlin):
    """Kalender: ab dem 2. Öffnen sofort der letzte Stand, der frische kommt mit ?wait=1."""
    from app import schnell
    log = []
    _slow_month(svc, berlin, log)
    c = _owner(svc, settings)
    u = "/app/api/calendar/month?m=2026-12"
    assert c.get(u).json()["stale"] is False and len(log) == 1
    assert c.get(u).json()["stale"] is False and len(log) == 1          # frisch genug: kein Abruf
    svc.calendar.events.append({"uid": "2", "summary": "Neu", "start": berlin(2026, 12, 15, 9), "end": berlin(2026, 12, 15, 10)})
    schnell.months_changed(svc)
    r = c.get(u).json()
    assert r["stale"] is True and [e["title"] for e in r["events"]] == ["Zahnarzt"]
    r = c.get(u + "&wait=1").json()
    assert r["stale"] is False and [e["title"] for e in r["events"]] == ["Zahnarzt", "Neu"]


def test_added_event_shows_at_once_and_other_calendar_starts_empty(svc, settings, berlin):
    log = []
    _slow_month(svc, berlin, log)
    c = _owner(svc, settings)
    u = "/app/api/calendar/month?m=2026-12"
    c.get(u)
    c.post("/app/api/calendar/add", json={"title": "Kino", "date": "2026-12-14", "time": "09:00"})
    r = c.get(u).json()
    assert r["stale"] and [e["title"] for e in r["events"]] == ["Kino", "Zahnarzt"]
    svc.calendar.user = "anderes-konto"                                   # anderer Kalender verbunden
    n = len(log)
    assert c.get(u).json()["stale"] is False and len(log) > n
    svc.calendar.configured = False
    assert c.get(u).json()["connected"] is False
    from app import schnell
    assert not svc.store.get(schnell.MONTHS_KEY)


def test_today_never_waits_for_old_calendar(svc, settings, berlin):
    from datetime import timedelta

    from app.webapp import EVENTS_KEY
    c = _owner(svc, settings)
    now = svc.now()
    ev = {"uid": "1", "summary": "Alt", "start": now + timedelta(minutes=1), "end": now + timedelta(hours=1)}
    svc.calendar.events = [ev]
    assert not c.get("/app/api/today").json().get("stale")
    k = svc.store.get(EVENTS_KEY)
    svc.store.set(EVENTS_KEY, {**k, "ts": (now - timedelta(minutes=9)).isoformat()})
    svc.calendar.events = [{**ev, "summary": "Frisch"}]
    r = c.get("/app/api/today").json()
    assert r["stale"] is True and "Alt" in str(r["days"])
    svc.store.set(EVENTS_KEY, None)
    assert "Frisch" in str(c.get("/app/api/today?wait=1").json()["days"])


def test_icloud_asks_all_calendars_at_once():
    """Mehrere Kalender werden gleichzeitig gefragt, die Kalenderliste wird gemerkt, Fehler -> 1 neuer Versuch."""
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.integrations.icloud_calendar import ICloudCalendar
    tz = ZoneInfo("Europe/Berlin")
    calls = {"list": 0, "fail": False}

    class Cal:
        def __init__(self, name):
            self.name = name

        def search(self, **kw):
            time.sleep(0.15)
            if calls["fail"]:
                calls["fail"] = False
                raise ConnectionError("weg")
            return []
    cal = ICloudCalendar("u", "p", "", tz)

    def cals():
        calls["list"] += 1
        return [Cal(str(i)) for i in range(5)]
    cal._calendars = cals
    a, b = datetime(2026, 12, 1, tzinfo=tz), datetime(2027, 1, 1, tzinfo=tz)
    t = time.monotonic()
    assert cal._list_sync(a, b) == [] and time.monotonic() - t < 0.5     # nacheinander wären es 0,75 s
    cal._list_sync(a, b)
    assert calls["list"] == 1
    calls["fail"] = True
    assert cal._list_sync(a, b) == [] and calls["list"] == 2


def test_background_tasks_belong_to_one_account():
    """Laufende Abrufe werden nie zwischen zwei Konten geteilt."""
    import asyncio
    import types

    from app import schnell
    a, b = (types.SimpleNamespace(store=types.SimpleNamespace()) for _ in range(2))

    async def go():
        async def val(x):
            await asyncio.sleep(0.01)
            return x
        t1, t2, t3 = schnell.refresh(a, "cal:x", lambda: val("A")), schnell.refresh(b, "cal:x", lambda: val("B")), schnell.refresh(a, "cal:x", lambda: val("C"))
        assert t1 is t3 and t1 is not t2
        assert await t1 == "A" and await t2 == "B"
    asyncio.run(go())
