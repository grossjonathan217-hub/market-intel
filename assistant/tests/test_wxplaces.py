import asyncio

import pytest

from app import wxplaces


class Store(dict):
    def set(self, k, v):
        self[k] = v


class FakeWeather:
    calls = 0

    async def overview_at(self, lat, lon, name):
        FakeWeather.calls += 1
        return {"ort": name, "now": 5, "lat": lat}


def test_orte_hinzufuegen_entfernen():
    st = Store()
    wxplaces.add(st, "Rom", "Latium, Italien", 41.89, 12.48)
    wxplaces.add(st, "Rom", "", 41.891, 12.482)  # gleicher Ort (gerundet) nicht doppelt
    assert len(wxplaces.places(st)) == 1
    wxplaces.add(st, "Oslo", "", 59.91, 10.75)
    assert [p["name"] for p in wxplaces.remove(st, 0)] == ["Oslo"]
    with pytest.raises(ValueError):
        wxplaces.add(st, "X", "", 120, 0)
    with pytest.raises(ValueError):
        wxplaces.add(st, "", "", 1, 1)


def test_wetter_an_koordinaten_zwischengespeichert():
    wxplaces._cache.clear()
    w = FakeWeather()
    a = asyncio.run(wxplaces.at(w, 48.137, 11.571, "Hier"))
    b = asyncio.run(wxplaces.at(w, 48.139, 11.574, "Anders"))
    assert FakeWeather.calls == 1 and a["ort"] == "Hier" and b["ort"] == "Anders"
