"""Eigener App-Kalender (ohne Apple) + Termine aus Screenshots übertragen."""
from datetime import date, datetime

from app.integrations.local_calendar import LocalCalendar, detect_series, occurrences
from app.tools import ToolRunner as Tools
from tests.test_tenants import _guest, _owner


def test_occurrences():
    ev = {"start": "2026-01-05T16:00:00+01:00", "repeat": "weekly", "exdates": ["2026-01-12"]}
    assert occurrences(ev, date(2026, 1, 1), date(2026, 1, 31)) == [date(2026, 1, 5), date(2026, 1, 19), date(2026, 1, 26)]
    ev = {"start": "2026-01-31", "repeat": "monthly"}
    assert occurrences(ev, date(2026, 1, 1), date(2026, 4, 30)) == [date(2026, 1, 31), date(2026, 3, 31)]
    ev = {"start": "2026-01-05", "repeat": "monthly_nth"}  # 1. Montag
    assert occurrences(ev, date(2026, 2, 1), date(2026, 3, 31)) == [date(2026, 2, 2), date(2026, 3, 2)]
    ev = {"start": "2026-01-05", "repeat": "biweekly", "until": "2026-02-10"}
    assert occurrences(ev, date(2026, 1, 1), date(2026, 12, 31)) == [date(2026, 1, 5), date(2026, 1, 19), date(2026, 2, 2)]


def test_detect_series():
    items = [{"title": "Fußball", "date": d, "time": "17:00"} for d in ("2026-01-06", "2026-01-13", "2026-01-27")]
    items += [{"title": "Zahnarzt", "date": "2026-01-15", "time": "09:00"},
              {"title": "Oma", "date": "2026-01-10", "time": ""}, {"title": "Oma", "date": "2026-02-10", "time": ""},
              {"title": "Chor", "date": "2026-01-05", "time": "18:00"}, {"title": "chor", "date": "2026-02-02", "time": "18:00"}]
    out = {i["title"].lower(): i for i in detect_series(items, ["2026-01", "2026-02"])}
    assert out["fußball"]["repeat"] == "weekly" and out["fußball"]["exdates"] == ["2026-01-20"]
    assert "repeat" not in out["zahnarzt"]
    assert out["oma"]["repeat"] == "monthly"
    assert out["chor"]["repeat"] == "monthly_nth"


async def test_local_calendar_and_import(svc, berlin):
    svc.calendar = LocalCalendar(svc.store, svc.settings.tz)
    t = Tools(svc)
    r = await t.run("add_calendar_event", {"title": "Training", "date": "2026-12-15", "start_time": "17:00",
                                           "repeat": "weekly"})
    assert r["ok"] and r["repeat"] == "jede Woche"
    evs = await svc.calendar.list_events(berlin(2026, 12, 14), berlin(2027, 1, 1))
    assert [e["start"].day for e in evs] == [15, 22, 29] and evs[0]["start"].hour == 17
    jan = [{"title": "Klavier", "date": f"2027-01-{d:02d}", "time": "15:00"} for d in (4, 11, 18, 25)]
    r = await t.run("calendar_screenshot", {"month": "2027-01", "events": jan + [
        {"title": "Zahnarzt", "date": "2027-01-20", "time": "8 Uhr"}, {"title": "Kino", "date": "2027-01-23"}]})
    assert r["count"] == 3 and r["series"] == 1 and "tip" in r
    r = await t.run("calendar_screenshot", {"month": "2027-02", "events": [{"title": "Kino", "date": "2027-02-23"}]})
    assert r["series"] == 2  # Kino jetzt monatlich
    nums = {p.split(". ", 1)[1].split(" –")[0]: int(p.split(".")[0]) for p in r["preview"]}
    r = await t.run("calendar_import", {"skip": [nums["Zahnarzt"]]})
    assert r["ok"] and r["added"] == 2 and svc.store.get("cal_import") is None
    evs = await svc.calendar.list_events(berlin(2027, 3, 1), berlin(2027, 3, 31))
    assert {e["summary"] for e in evs} == {"Training", "Klavier", "Kino"}
    uid = next(e["uid"] for e in evs if e["summary"] == "Kino")
    await svc.calendar.delete_event(uid)
    assert "Kino" not in {e["summary"] for e in await svc.calendar.list_events(berlin(2027, 3, 1), berlin(2027, 3, 31))}


def test_guest_start_chat(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "kal@example.org", "Kim")
    assert g.post("/app/api/features", json={"key": "kalender", "on": True, "user": "a@b.de",
                                             "password": "x"}).status_code == 200
    r = g.post("/app/api/calendar/import/start").json()
    chats = g.get("/app/api/chats").json()
    assert chats["current"] == r["id"]
    assert any(c["title"].startswith("📅 Kalender") for c in chats["chats"])
    assert g.get("/app/api/setup").json()["features"]["kalender"]["on"]
    # keine Apple-Daten gespeichert, Monatsansicht geht trotzdem
    m = g.get("/app/api/calendar/month", params={"m": "2026-12"}).json()
    assert m["connected"] is True
    assert g.post("/app/api/calendar/add", json={"title": "Party", "date": "2026-12-20", "time": "19:00"}).json()["ok"]
    assert any(e["title"] == "Party" for e in g.get("/app/api/calendar/month", params={"m": "2026-12"}).json()["events"])
    assert g.post("/app/api/calendar/import/start").json()["id"] == r["id"]  # gleicher Chat
