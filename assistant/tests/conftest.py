import json
from datetime import datetime, timedelta

import httpx
import pytest

from app.config import Settings
from app.db import Store
from app.integrations.db_transport import Transit
from app.integrations.gmail import Gmail
from app.integrations.govee import Govee
from app.integrations.untis import Untis
from app.services import Services
from app.whatsapp import WhatsApp


class FakeCalendar:
    configured = True

    def __init__(self):
        self.events = []
        self.added = []

    async def list_events(self, start, end):
        return [e for e in self.events if start <= e["start"] < end]

    async def add_event(self, summary, start, end=None, location=None, description=None, calendar=None, uid=None):
        self.added.append({"summary": summary, "start": start, "end": end, "location": location,
                           "calendar": calendar, "uid": uid})
        return calendar or "Privat"

    async def delete_event(self, uid):
        for e in list(self.events):
            if e["uid"] == uid:
                self.events.remove(e)
                return e.get("calendar") or "Termine"
        raise RuntimeError("Diesen Termin habe ich im Kalender nicht gefunden (schon gelöscht?)")

    async def update_event(self, uid, changes, calendar=None):
        for e in self.events:
            if e["uid"] == uid:
                if changes.get("summary"):
                    e["summary"] = changes["summary"]
                if changes.get("start") is not None:
                    e["start"] = changes["start"]
                e["changes"] = changes
                if calendar:
                    e["calendar"] = calendar
                return e.get("calendar") or "Termine"
        raise RuntimeError("Diesen Termin habe ich im Kalender nicht gefunden (schon gelöscht?)")

    async def calendar_names(self):
        return ["Termine", "Schulische Überprüfungen", "Training"]


class Recorder:
    """Fängt alle ausgehenden WhatsApp-Aufrufe ab."""

    def __init__(self):
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content) if request.content else {})
        return httpx.Response(200, json={"messages": [{"id": "x"}]})

    @property
    def bodies(self):
        return [r for r in self.requests if r.get("type") in ("text", "template", "interactive")]

    def texts(self):
        out = []
        for r in self.bodies:
            if r["type"] == "text":
                out.append(r["text"]["body"])
            elif r["type"] == "interactive":
                out.append(r["interactive"]["body"]["text"])
            else:
                out.append(r["template"]["components"][0]["parameters"][0]["text"])
        return out


@pytest.fixture(autouse=True)
def _reset_ai_provider():
    """Nach jedem Test: KI-Anbieter zurücksetzen (sonst bleibt OpenAI aus einem Test für die nächsten eingeschaltet)."""
    yield
    from app import aikey, openai_ai
    aikey._ROOT = openai_ai._ROOT = None
    aikey._cache.clear()
    openai_ai._cache.clear()


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for k in ("FOCUS_TOKEN", "WHATSAPP_APP_SECRET"):
        monkeypatch.delenv(k, raising=False)
    s = Settings()
    s.data_dir = str(tmp_path)
    s.wa_token = "tok"
    s.wa_phone_number_id = "123"
    s.wa_owner_number = "4917612345678"
    s.wa_verify_token = "verify"
    s.wa_app_secret = ""
    s.focus_token = "focus-secret"
    s.kitchen_days = [0, 1]
    s.kitchen_first_ask = "15:00"
    s.kitchen_evening = "20:00"
    s.kitchen_nag_minutes = 45
    s.kitchen_stop = "22:30"
    s.gw_subjects = ["gw"]
    return s


@pytest.fixture
def recorder():
    return Recorder()


@pytest.fixture
def svc(settings, recorder):
    store = Store(":memory:")
    wa = WhatsApp(settings, store, httpx.AsyncClient(transport=httpx.MockTransport(recorder.handler)))
    return Services(
        settings=settings, store=store, wa=wa, calendar=FakeCalendar(),
        gmail=Gmail("", ""), govee=Govee(""), untis=Untis("", "", "", "", settings.tz),
        transit=Transit("https://example.invalid"),
    )


@pytest.fixture
def berlin(settings):
    def make(y, mo, d, h=0, mi=0):
        return datetime(y, mo, d, h, mi, tzinfo=settings.tz)
    return make


def open_window(svc):
    svc.wa.mark_inbound(datetime.now().astimezone() - timedelta(minutes=1))
