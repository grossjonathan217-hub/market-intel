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


class _S2(_S):
    tz = TZ


def _lesson(day, h, m):
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
    return {"date": day, "start": start, "end": start.replace(hour=h + 1), "cancelled": False}


class _SchoolSvc(_Svc):
    def __init__(self, now, starts):
        super().__init__(now)
        self.settings = _S2()
        self.starts = starts  # weekday -> (h, m)

    async def lessons(self, day, use_cache=True):
        hm = self.starts.get(day.weekday())
        return [_lesson(day, *hm)] if hm else []


async def test_school_time_shift():
    svc = _SchoolSvc(NOW, {0: (7, 30), 1: (7, 30), 2: (9, 20), 3: (7, 30), 4: (7, 30)})
    r = await alarm.school_quick(svc, "Schulwecker 5:30")
    assert "05:30" in r and "07:30" in r
    from datetime import date
    assert (await alarm.alarm_for(svc, date(2026, 12, 10)))["time"] == "05:30"   # Do 1. Stunde
    assert (await alarm.alarm_for(svc, date(2026, 12, 9)))["time"] == "07:20"    # Mi später
    assert await alarm.alarm_for(svc, date(2026, 12, 12)) is None                 # Sa keine Schule
    await alarm.school_quick(svc, "Schulwecker immer 5:30")
    assert (await alarm.alarm_for(svc, date(2026, 12, 9)))["time"] == "05:30"
    assert "aus" in await alarm.school_quick(svc, "Schulwecker aus")
    assert await alarm.alarm_for(svc, date(2026, 12, 10)) is None


class _Wa:
    def __init__(self):
        self.sent = []

    async def send(self, t):
        self.sent.append(t)


class _Untis:
    configured = True


async def test_school_alarm_freeze_and_replan(monkeypatch):
    """Ab 20:00 am Vorabend steht der Wecker fest; nur wenn die 1. Stunde ausfällt, wird neu geplant."""
    from datetime import date
    from app import routines

    async def no_bus(svc, day):
        return None
    monkeypatch.setattr(routines, "plan_bus", no_bus)
    svc = _SchoolSvc(datetime(2026, 12, 8, 19, 0, tzinfo=TZ), {2: (8, 0)})  # Mi 8:00
    svc.wa, svc.untis = _Wa(), _Untis()
    wed = date(2026, 12, 9)
    assert alarm.prefs(svc)["school_auto"] and alarm.ask_prep(svc)          # für alle an, Frage offen
    alarm.set_prep(svc, 30)
    assert not alarm.ask_prep(svc)
    assert (await alarm.alarm_for(svc, wed))["time"] == "07:00"            # 8:00 − 30 Weg − 30 fertig
    assert not svc.store.get(alarm.FROZEN)                                  # vor 20:00 noch nichts festgelegt
    svc._now = datetime(2026, 12, 8, 20, 0, tzinfo=TZ)
    assert (await alarm.alarm_for(svc, wed))["time"] == "07:00"
    assert svc.store.get(alarm.FROZEN)["2026-12-09"]["first"] == "08:00"   # festgehalten
    svc.store.set(alarm.PREF_KEY, {**svc.store.get(alarm.PREF_KEY), "prep_min": 50})
    assert (await alarm.alarm_for(svc, wed, fresh=True))["time"] == "07:00"  # nichts ausgefallen -> bleibt
    assert not svc.wa.sent
    svc.starts = {2: (9, 45)}                                                # 1. Stunde fällt aus
    svc._now = datetime(2026, 12, 9, 6, 50, tzinfo=TZ)
    assert (await alarm.alarm_for(svc, wed))["time"] == "07:00"            # ohne frische Abfrage: alter Plan
    a = await alarm.alarm_for(svc, wed, fresh=True)
    assert a["time"] == "08:25" and "fällt aus" in svc.wa.sent[-1]          # neu geplant + Nachricht
    svc.starts = {}
    assert await alarm.alarm_for(svc, wed, fresh=True) is None               # gar keine Schule -> aus


async def test_school_alarm_min_5_after_check_and_late_notice(monkeypatch):
    from datetime import date
    from app import routines

    async def no_bus(svc, day):
        return None
    monkeypatch.setattr(routines, "plan_bus", no_bus)
    svc = _SchoolSvc(datetime(2026, 12, 8, 20, 0, tzinfo=TZ), {2: (8, 0)})
    svc.wa, svc.untis = _Wa(), _Untis()
    wed = date(2026, 12, 9)
    alarm.set_prep(svc, 30)
    assert (await alarm.alarm_for(svc, wed))["time"] == "07:00"
    svc.starts = {2: (8, 30)}                                   # Ausfall, neue Zeit wäre 7:30
    svc._now = datetime(2026, 12, 9, 7, 28, tzinfo=TZ)          # Kontrolle erst um 7:28
    assert (await alarm.alarm_for(svc, wed, fresh=True))["time"] == "07:34"  # mind. 5 Min. nach der Kontrolle
    # späterer Ausfall nach der Kontrolle: nur Mitteilung
    svc.starts = {2: (9, 45)}
    svc._now = datetime(2026, 12, 9, 7, 29, tzinfo=TZ)
    assert alarm.late_due(svc, svc._now).strftime("%H:%M") == "07:29"
    n = len(svc.wa.sent)
    await alarm.late_check(svc, svc._now)
    assert len(svc.wa.sent) == n + 1 and "doch aus" in svc.wa.sent[-1]
    assert alarm.late_due(svc, svc._now) is None                # nur einmal


async def test_prep_frage_einmal_im_chat(svc, monkeypatch):
    from datetime import datetime

    from app import alarm
    monkeypatch.setattr(type(svc.untis), "configured", property(lambda s: True))
    asked = []

    async def btn(text, buttons):
        asked.append((text, buttons))
    monkeypatch.setattr(svc.wa, "send_buttons", btn)
    night = datetime(2026, 12, 19, 22, 0, tzinfo=svc.settings.tz)
    await alarm.prep_tick(svc, night)
    assert not asked                                       # nachts nicht
    day = night.replace(hour=10)
    assert alarm.prep_answer(svc, "30 Minuten") is None    # noch nicht gefragt -> keine Sonderbehandlung
    await alarm.prep_tick(svc, day)
    await alarm.prep_tick(svc, day)
    assert len(asked) == 1 and "Fertig" not in asked[0][1][0]   # nur einmal
    assert alarm.prep_answer(svc, "Hallo wie geht's") is None
    assert "40 Minuten" in alarm.prep_answer(svc, "40 min")
    p = alarm.prefs(svc)
    assert p["prep_min"] == 40 and p["prep_asked"]
    assert alarm.prep_answer(svc, "20 Minuten") is None    # danach normal an die KI
    await alarm.prep_tick(svc, day)
    assert len(asked) == 1
    assert not alarm.ask_prep(svc)


def test_prep_parse_varianten(svc):
    from app import alarm
    for text, mins in (("1 Stunde", 60), ("eine halbe Stunde", 30), ("45", 45), ("ich brauche 25 Minuten", 25), ("anderthalb Stunden", 90)):
        svc.store.set(alarm.PREP_Q, "x")
        svc.store.set(alarm.PREF_KEY, {})
        assert alarm.prep_answer(svc, text), text
        assert alarm.prefs(svc)["prep_min"] == mins, text
