import pytest

from app import lights


class _Govee:
    configured = True

    def __init__(self):
        self.calls = []

    async def control(self, name, power, brightness, color, color_temp_k=None):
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
    for t in ("Licht schön machen für den Abend", "Wie ist das Licht im Winter?", "Gute Nacht"):
        assert await lights.quick_answer(svc, t) is None, t
