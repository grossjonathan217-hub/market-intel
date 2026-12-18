"""Schulweg-Wächter (A nach B, Premium): meldet sich nur bei Ausfall/Verspätung."""
import dataclasses
from datetime import datetime, timedelta

from app import ab, routines


def _j(dep, delay=0, cancelled=False, line="Bus 21"):
    return {"legs": [{"plannedDeparture": dep.isoformat(), "plannedArrival": (dep + timedelta(minutes=30)).isoformat(),
                      "line": {"name": line}, "departureDelay": delay * 60, "cancelled": cancelled,
                      "origin": {"name": "Zuhause"}, "destination": {"name": "Schule"}}]}


async def test_watch_check_and_line(svc, monkeypatch):
    svc.settings = dataclasses.replace(svc.settings, home_stop="1", school_stop="2")
    now = datetime(2026, 12, 21, 6, 40, tzinfo=svc.settings.tz)  # Montag
    dep = now.replace(hour=7, minute=12)
    plan = {"dep": dep.isoformat(), "arr": (dep + timedelta(minutes=30)).isoformat(), "line": "Bus 21",
            "target": now.replace(hour=7, minute=55).isoformat()}
    svc.store.set("bus:2026-12-21", plan)
    assert ab.watch_line(svc, now) == {"day": "heute", "dep": "07:12", "line": "Bus 21", "ok": True, "text": "pünktlich"}
    sent = []

    async def send(t):
        sent.append(t)
    monkeypatch.setattr(svc.wa, "send", send)
    state = {"j": [_j(dep), _j(dep - timedelta(minutes=8), line="Bus 7")]}

    async def journeys(*a, **k):
        return state["j"]
    monkeypatch.setattr(svc.transit, "journeys", journeys)
    await ab.watch_tick(svc, now)
    assert not sent                                                     # pünktlich -> still
    state["j"] = [_j(dep, cancelled=True), _j(dep - timedelta(minutes=8), line="Bus 7")]
    await ab.watch_tick(svc, now + timedelta(minutes=5))
    assert len(sent) == 1 and "fällt aus" in sent[0] and "Bus 7" in sent[0]
    await ab.watch_tick(svc, now + timedelta(minutes=10))
    assert len(sent) == 1                                               # gleiche Lage -> nicht nochmal
    assert ab.watch_line(svc, now)["text"] == "fällt aus"
    ab.watch_set(svc, {"on": False})
    assert ab.watch_line(svc, now) is None
    assert routines  # Modul geladen
