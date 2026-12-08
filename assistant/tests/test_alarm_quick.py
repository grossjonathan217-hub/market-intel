from datetime import datetime
from zoneinfo import ZoneInfo

from app import alarm

TZ = ZoneInfo("Europe/Berlin")


class _S:
    base_url = "https://x.example"


class _Store:
    def __init__(self):
        self.kv = {}

    def get(self, k):
        return self.kv.get(k)

    def set(self, k, v):
        self.kv[k] = v


class _Svc:
    def __init__(self, now):
        self.settings, self.store, self._now = _S(), _Store(), now

    def now(self):
        return self._now


NOW = datetime(2026, 12, 8, 15, 21, tzinfo=TZ)  # Dienstag


def test_set_tomorrow():
    svc = _Svc(NOW)
    r = alarm.quick_answer(svc, "Stelle mir einen wecker morgen um 8:00", NOW)
    assert "Mittwoch, 09.12. um 08:00" in r and "/wecker" in r
    assert svc.store.get("alarms")["2026-12-09"]["time"] == "08:00"


def test_set_without_day_past_time_goes_tomorrow():
    svc = _Svc(NOW)
    r = alarm.quick_answer(svc, "Stelle mir einen wecker um 8:00", NOW)
    assert "09.12." in r


def test_set_variants():
    for t in ("Weck mich morgen um 7", "weck mich um 6.45 uhr", "Wecker morgen um 6:30!", "weck mich am freitag um 7"):
        assert alarm.quick_answer(_Svc(NOW), t, NOW), t


def test_off():
    svc = _Svc(NOW)
    r = alarm.quick_answer(svc, "Morgen kein Wecker", NOW)
    assert "Kein Wecker" in r and svc.store.get("alarms")["2026-12-09"]["off"]


def test_not_matching_complex():
    for t in ("Ich muss morgen um 10 am Hauptbahnhof sein", "Wann klingelt mein Wecker?", "weck mich wenn es regnet"):
        assert alarm.quick_answer(_Svc(NOW), t, NOW) is None, t


def test_delete_without_day_uses_next_set_alarm():
    svc = _Svc(NOW)
    alarm.quick_answer(svc, "Weck mich am Freitag um 7", NOW)
    r = alarm.quick_answer(svc, "Lösche meinen Wecker", NOW)
    assert "Freitag, 11.12." in r and svc.store.get("alarms")["2026-12-11"]["off"]


def test_delete_variants():
    for t in ("lösch den wecker für morgen", "Wecker aus", "wecker morgen löschen", "kein wecker morgen"):
        assert alarm.quick_answer(_Svc(NOW), t, NOW), t
