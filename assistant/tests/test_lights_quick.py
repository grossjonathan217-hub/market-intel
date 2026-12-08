import pytest

from app import lights


class _Govee:
    configured = True

    def __init__(self):
        self.calls = []

    async def control(self, name, power=None, brightness=None, color=None, color_temp_k=None):
        self.calls.append((power, brightness, color))
        return ["Schreibtisch"]


class _Svc:
    def __init__(self):
        self.govee = _Govee()


@pytest.mark.asyncio
async def test_power_color_dim():
    svc = _Svc()
    assert "aus" in await lights.quick_answer(svc, "Licht aus")
    assert "an" in await lights.quick_answer(svc, "Mach das Licht an!")
    assert "blau" in await lights.quick_answer(svc, "licht blau")
    assert "30 %" in await lights.quick_answer(svc, "Licht auf 30%")
    assert svc.govee.calls == [(False, None, None), (True, None, None), (True, None, "blau"), (True, 30, None)]


@pytest.mark.asyncio
async def test_no_match():
    svc = _Svc()
    for t in ("Licht schön machen für den Abend", "Wie ist das Licht im Winter?", "Nachtisch"):
        assert await lights.quick_answer(svc, t) is None, t


class _Store:
    def __init__(self):
        self.kv = {"lights_off_at": "2026-12-08T23:00:00+01:00"}

    def get(self, k):
        return self.kv.get(k)

    def set(self, k, v):
        self.kv[k] = v


@pytest.mark.asyncio
async def test_goodnight_turns_all_off(monkeypatch):
    from app import alarm
    svc = _Svc()
    svc.store = _Store()

    async def no_alarm(_svc):
        return None
    monkeypatch.setattr(alarm, "next_alarm", no_alarm)
    for t in ("Gute Nacht", "gute nacht 😴", "Ich geh jetzt schlafen", "alle lichter aus"):
        r = await lights.quick_answer(svc, t)
        assert r and "Alle Lichter sind aus" in r or "Schreibtisch: aus" in r, t
    assert svc.govee.calls[0][0] is False and svc.store.kv["lights_off_at"] is None


async def test_leave_home_turns_off_and_tells():
    from app.main import leave_home
    svc = _Svc()
    svc.store = _Store()
    sent = []

    class _Wa:
        async def send(self, t):
            sent.append(t)
    svc.wa = _Wa()
    await leave_home(svc)
    assert svc.govee.calls == [(False, None, None)] and "Lichter sind aus" in sent[0]
