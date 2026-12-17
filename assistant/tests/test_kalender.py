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
