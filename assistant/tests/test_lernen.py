from datetime import timedelta

import pytest

from app import lernen
from app.integrations import weather as wx


class _Store(dict):
    def get(self, k, d=None): return super().get(k, d)
    def set(self, k, v): self[k] = v


class _Svc:
    def __init__(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        self.store = _Store()
        self._now = datetime(2026, 12, 18, 10, 0, tzinfo=ZoneInfo("Europe/Berlin"))
    def now(self): return self._now


def test_einheit_und_klausur():
    s = _Svc()
    t = s.now().date()
    u = lernen.add_unit(s, t.isoformat(), "9:15", "Mathe", "Ableitungen", 25)
    assert u["time"] == "09:15"
    r = lernen.plan_for_exam(s, (t + timedelta(days=5)).isoformat(), "Mathe", "Stoff", "16:30", 30, 5)
    assert r["units"] == 4  # 5 Tage davor, heute ist Mathe schon geplant
    o = lernen.overview(s)
    assert o["exams"][0]["tage"] == 5 and o["next"]["fach"] == "Mathe"
    assert lernen.set_done(s, u["id"]) and lernen.overview(s)["serie"] == 1
    assert lernen.summary(s)["exam"]["fach"] == "Mathe"
    assert lernen.delete(s, u["id"])


def test_falsche_eingaben():
    s = _Svc()
    with pytest.raises(ValueError):
        lernen.add_unit(s, "2026-12-18", "25:00", "Mathe")
    with pytest.raises(ValueError):
        lernen.add_unit(s, "kein-datum", "10:00", "Mathe")
    with pytest.raises(ValueError):
        lernen.add_unit(s, "2026-12-18", "10:00", "  ")


def test_wetter_uebersicht():
    hrs = {"time": [f"2026-12-18T{h:02d}:00" for h in range(24)], "temperature_2m": [5.0] * 24,
           "weather_code": [3] * 15 + [61] * 9, "precipitation_probability": [0] * 15 + [80] * 9}
    dly = {"time": ["2026-12-18", "2026-12-19"], "weather_code": [61, 0], "temperature_2m_max": [7, 5],
           "temperature_2m_min": [1, -2], "precipitation_probability_max": [80, 0], "precipitation_sum": [3, 0]}
    o = wx.build_overview("Ort", {"current": {"time": "2026-12-18T11:00", "temperature_2m": 4.4,
                                               "apparent_temperature": 1.2, "weather_code": 3}, "hourly": hrs, "daily": dly})
    assert o["now"] == 4 and o["rain"] == "Regen ab 15 Uhr" and len(o["hours"]) == 12 and o["hours"][0]["t"] == "11"
    assert o["days"][1]["lo"] == -2 and o["tips"] and o["sky"] == "wolken"
    h = wx.build_overview("Ort", {"current": {"time": "2026-12-18T07:00", "temperature_2m": 1, "weather_code": 1, "is_day": 0},
                                  "hourly": {"time": ["2026-12-18T07:00", "2026-12-18T12:00"], "temperature_2m": [1, 3],
                                             "weather_code": [1, 1], "precipitation_probability": [0, 0], "is_day": [0, 1]}})
    assert [x["icon"] for x in h["hours"]] == ["🌙", "🌤️"]  # im Dunkeln keine Sonne
    n = wx.build_overview("Ort", {"current": {"time": "2026-12-18T22:00", "temperature_2m": 1, "weather_code": 0,
                                               "is_day": 0}, "hourly": hrs, "daily": dly})
    assert n["icon"] == "🌙" and n["sky"] == "nacht" and wx.sky(63) == "regen" and wx.sky(0) == "sonne"
