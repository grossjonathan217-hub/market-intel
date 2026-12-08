import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app import screentime

TZ = ZoneInfo("Europe/Berlin")


class _Store:
    def __init__(self):
        self.kv = {}

    def get(self, k):
        return self.kv.get(k)

    def set(self, k, v):
        self.kv[k] = v

    def open_todos(self):
        return [{"text": "Mathe HA", "due": None}]


class _WA:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


class _Svc:
    def __init__(self, now):
        self.store, self.wa, self._now = _Store(), _WA(), now

    def now(self):
        return self._now


def test_nudge_and_limit():
    t0 = datetime(2026, 12, 8, 16, 0, tzinfo=TZ)
    svc = _Svc(t0)
    screentime.set_limit(svc, "TikTok", limit=60, nudge=20)
    screentime.event(svc, "TikTok", "open", t0)
    asyncio.run(screentime.tick(svc, t0 + timedelta(minutes=10)))
    assert not svc.wa.sent
    asyncio.run(screentime.tick(svc, t0 + timedelta(minutes=21)))
    assert len(svc.wa.sent) == 1 and "To-dos" in svc.wa.sent[0] and "Mathe HA" in svc.wa.sent[0]
    asyncio.run(screentime.tick(svc, t0 + timedelta(minutes=25)))
    assert len(svc.wa.sent) == 1  # nur einmal pro Sitzung
    screentime.event(svc, "tiktok", "close", t0 + timedelta(minutes=30))
    screentime.event(svc, "TikTok", "open", t0 + timedelta(hours=1))
    asyncio.run(screentime.tick(svc, t0 + timedelta(hours=1, minutes=31)))
    assert "Limit erreicht" in svc.wa.sent[-1]
    n = len(svc.wa.sent)
    asyncio.run(screentime.tick(svc, t0 + timedelta(hours=1, minutes=35)))
    assert len(svc.wa.sent) == n
    asyncio.run(screentime.tick(svc, t0 + timedelta(hours=1, minutes=47)))
    assert len(svc.wa.sent) == n + 1 and "Immer noch" in svc.wa.sent[-1]
    ov = screentime.overview(svc, t0 + timedelta(hours=1, minutes=47))
    assert ov[0]["heute_min"] == 77 and ov[0]["tageslimit_min"] == 60
    assert screentime.remove_limit(svc, "tiktok") and not screentime.limits(svc)


def test_new_day_resets():
    t0 = datetime(2026, 12, 8, 23, 50, tzinfo=TZ)
    svc = _Svc(t0)
    screentime.event(svc, "Instagram", "open", t0)
    screentime.event(svc, "Instagram", "close", t0 + timedelta(minutes=20))
    ov = screentime.overview(svc, t0 + timedelta(minutes=20))
    assert ov[0]["heute_min"] == 10 and ov[0]["stups_nach_min"] == 30
