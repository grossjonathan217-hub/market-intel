import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app import ab

TZ = ZoneInfo("Europe/Berlin")
T0 = datetime(2026, 12, 18, 7, 0, tzinfo=TZ)


def iso(m): return (T0 + timedelta(minutes=m)).isoformat()


def leg(m0, m1, line, prod, fr, to, dp, ap, late=0):
    return {"departure": iso(m0 + late), "plannedDeparture": iso(m0), "arrival": iso(m1 + late), "plannedArrival": iso(m1),
            "origin": {"name": fr}, "destination": {"name": to}, "departurePlatform": dp, "arrivalPlatform": ap,
            "line": {"name": line, "product": prod}}


J = [{"legs": [leg(12, 23, "Bus 133", "bus", "Linde", "Hbf", "B", "3"),
               {"walking": True, "departure": iso(23), "arrival": iso(25), "origin": {"name": "Hbf"}, "destination": {"name": "Hbf"}},
               leg(29, 41, "S 11", "suburban", "Hbf", "Schule", "7", "1")]}]


class _Store(dict):
    def get(self, k, d=None): return super().get(k, d)
    def set(self, k, v): self[k] = v


class _Wa:
    def __init__(self): self.sent = []
    async def send(self, t): self.sent.append(t); return True


class _S:
    tz = TZ


class _Svc:
    def __init__(self):
        self.store, self.wa, self.settings, self.t = _Store(), _Wa(), _S(), T0
        self.transit = None
    def now(self): return self.t


def test_umstieg_berechnet():
    j = ab.simplify(J, TZ)[0]
    assert j["dep"] == "07:12" and j["arr"] == "07:41" and j["changes"] == 1 and j["min"] == 29
    t = j["transfers"][0]
    assert t == {**t, "at": "Hbf", "min": 6, "from_pl": "3", "to_pl": "7", "walk": 2}
    assert j["legs"][0]["kind"] == "bus" and j["legs"][-1]["kind"] == "s" and not j["tight"]


def test_begleiten_ablauf():
    s = _Svc()
    ab.start(s, ab.simplify(J, TZ)[0], "Schule")

    def at(m):
        s.t = T0 + timedelta(minutes=m)
        asyncio.run(ab.tick(s, s.t))
    at(1)
    assert s.wa.sent[-1].startswith("🚶 Zeit zu gehen") and "Gleis B" in s.wa.sent[-1]
    assert ab.status(s)["step"]["kind"] == "abfahrt"
    at(15)
    assert "Bist du im Bus 133" in s.wa.sent[-1] and ab.status(s)["ask"] == 0
    ab.confirm(s, 0)
    assert ab.status(s)["ask"] is None
    at(21)
    assert "Gleich aussteigen in Hbf" in s.wa.sent[-1] and "Gleis 3 → Gleis 7" in s.wa.sent[-1] and "6 Min" in s.wa.sent[-1]
    at(25)
    st = ab.status(s)["step"]
    assert st["kind"] == "umstieg" and st["pl"] == "7" and st["from_pl"] == "3" and st["wait"] == 6
    n = len(s.wa.sent)
    at(25)
    assert len(s.wa.sent) == n  # nichts doppelt
    at(42)
    assert "Du bist da" in s.wa.sent[-1] and s.store.get(ab.TRIP) is None


def test_start_prueft():
    import pytest
    with pytest.raises(ValueError):
        ab.start(_Svc(), {}, "")
