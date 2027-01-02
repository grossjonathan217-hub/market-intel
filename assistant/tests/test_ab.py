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


# --- Start = aktueller Standort (nie still eine fremde Stadt) ---
def _transit(db_ok: bool):
    import httpx
    from app.integrations.db_transport import Transit, Transitous
    seen = []

    def handler(req):
        seen.append(req)
        if "transitous" in req.url.host:
            if "reverse-geocode" in req.url.path:
                return httpx.Response(200, json=[{"id": "x", "name": "Weit weg", "lat": 50.99, "lon": 7.01},
                                                 {"id": "y", "name": "Neumarkt", "lat": 50.936, "lon": 6.948}])
            if "geocode" in req.url.path:
                return httpx.Response(200, json=[{"type": "STOP", "id": "z", "name": req.url.params["text"], "lat": 1.0, "lon": 2.0}])
            return httpx.Response(200, json={"itineraries": []})
        if not db_ok:
            return httpx.Response(503)
        if req.url.path.endswith("/nearby"):
            return httpx.Response(200, json=[{"id": "818001", "name": "Neumarkt, Köln", "distance": 120}])
        return httpx.Response(200, json={"journeys": []})
    c = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Transit("https://db.test", c, Transitous(TZ, c)), seen


def test_haltestelle_in_der_naehe_mit_ausweichquelle():
    t, _ = _transit(True)
    assert asyncio.run(t.nearby(50.935, 6.947))["id"] == "818001"
    t, _ = _transit(False)
    hit = asyncio.run(t.nearby(50.935, 6.947))
    assert hit["name"] == "Neumarkt" and hit["id"].startswith("geo:50.936")
    t, _ = _transit(False)
    assert asyncio.run(t.nearby(40.0, 3.0)) is None  # zu weit weg = keine Haltestelle


def test_suche_vom_standort_nimmt_koordinaten():
    s = _Svc()
    s.transit, seen = _transit(True)
    asyncio.run(ab.search(s, "geo:50.935,6.947", "8000207"))
    assert "geo:" not in str(s.store.get(ab.LAST))  # Standort wird nicht gespeichert
    assert seen[-1].url.params["from.latitude"] == "50.935" and "from" not in seen[-1].url.params
    s.transit, seen = _transit(False)  # Bahn-Dienst weg: trotzdem Koordinaten statt Name
    asyncio.run(ab.search(s, "818001", "Hauptbahnhof, Köln", frm_name="Neumarkt", frm_geo="geo:50.935,6.947"))
    plan = [r for r in seen if r.url.path.endswith("/plan")][-1]
    assert plan.url.params["fromPlace"] == "50.935,6.947"


def test_eigene_namen_werden_nie_als_ort_gesucht():
    import pytest
    s = _Svc()
    s.store.set("about", {"home1": {"stop": "Linde, Köln"}})
    s.transit, seen = _transit(False)
    asyncio.run(ab.search(s, "Linde, Köln", "Hbf, Köln", frm_name="Zuhause"))
    assert "Zuhause" not in [r.url.params.get("text") for r in seen]
    ab.add_fav(s, "Training", "123456")
    with pytest.raises(ValueError):
        asyncio.run(ab.search(s, "Linde, Köln", "123456", to_name="Training"))
    ab.add_fav(s, "Training", "123456", stop_name="Sportpark, Köln")
    asyncio.run(ab.search(s, "Linde, Köln", "123456", to_name="Training"))
    assert "Sportpark, Köln" in [r.url.params.get("text") for r in seen]
