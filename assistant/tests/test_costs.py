"""KI-Kosten sparen: Regeln je Werkzeuggruppe, kleinere Grundausstattung, Denkstufe, Antworten ohne KI."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app import llm, openai_ai, toolsel
from app.llm import Gemini
from app.tools import DECLARATIONS, ToolRunner

NOW = datetime(2026, 12, 16, 12, 5, tzinfo=ZoneInfo("Europe/Berlin"))
KEY = "sk-test" + "x" * 40


def test_rules_only_for_sent_tool_groups():
    full = llm.system_prompt(NOW)
    base = llm.system_prompt(NOW, groups=set())
    assert "make_flashcards" in full and "make_flashcards" not in base
    assert "add_calendar_event" in base                       # Grundausstattung bleibt immer
    assert "make_flashcards" in llm.system_prompt(NOW, groups={"lernen"})
    assert len(base) < len(full) * 0.75
    assert "make_flashcards" in llm.rules_for_group("lernen")


def test_load_tools_brings_the_group_rules(svc):
    g = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient())
    g._groups = set()
    r = g._load_tools("lernen")
    assert "make_flashcards" in r["loaded"] and "make_flashcards" in r["regeln"]


def test_smaller_base_tool_set():
    base = {d["name"] for d in toolsel.select(DECLARATIONS, set())}
    assert {"add_todo", "remember", "add_reminder"} <= base
    assert not {"add_countdown", "forget", "add_homework", "get_sources"} & base
    assert "schule" in toolsel.pick_groups(_Store(), "Trag Hausaufgabe ein", [])
    assert "countdown" in toolsel.pick_groups(_Store(), "Wie viele Tage noch bis Weihnachten", [])


class _Store(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_effort_and_answers_without_ai():
    assert llm.effort_for("haha voll lustig", set()) == "minimal"
    assert llm.effort_for("Erinnere mich morgen an Sport", set()) == "low"
    assert llm.effort_for("na du", {"schule"}) == "low"
    for kurz in ("das zweite", "nochmal kürzer", "und er", "mach das"):   # Rückbezüge: nachdenken, nicht „minimal“
        assert llm.effort_for(kurz, set()) == "low", kurz
    p = llm.system_prompt(NOW)
    assert "Verstehen, was ich meine" in p and "wahrscheinlichste Deutung" in p
    assert llm.clock_reply("Wie spät ist es?", NOW) == "Es ist 12:05 Uhr 🕐"
    assert "Mittwoch, der 16.12.2026" in llm.clock_reply("welcher Tag ist heute", NOW)
    assert llm.clock_reply("Wie spät ist es in New York?", NOW) is None


def test_fewer_memories_relevant_first():
    mems = [{"id": i, "text": f"Info {i}"} for i in range(60)] + [{"id": 99, "text": "Oma heißt Erna"}]
    picked = llm.select_memories(mems, "Was schenke ich Erna?", llm.SAVER_MEMORIES)
    assert len(picked) == llm.SAVER_MEMORIES and any(m["id"] == 99 for m in picked)


async def test_openai_gets_minimal_effort_for_small_talk(svc, berlin, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    svc.store.set("self_check", False)
    efforts = []

    def handler(request):
        if request.url.path.endswith("/moderations"):
            return httpx.Response(200, json={"results": [{"flagged": False}]})
        efforts.append(json.loads(request.content)["reasoning_effort"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "Haha 😄"}}]})

    svc.store.set("tool_groups_recent", {})
    g = Gemini("k", "gemini-flash", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await g.chat([], "haha voll lustig", berlin(2026, 12, 16, 12))
    await g.chat([], "Erinnere mich morgen an Sport", berlin(2026, 12, 16, 12))
    assert efforts == ["minimal", "low"] and g._effort is None


def test_tts_cache_no_double_cost(svc, settings, monkeypatch):
    from tests.test_tenants import _owner
    owner, _ = _owner(svc, settings)
    from app import premium
    monkeypatch.setattr(premium, "is_premium", lambda *a, **k: True, raising=False)
    calls = []

    async def speak(text, voice="Kore"):
        calls.append(text)
        return b"\x00\x01" * 50
    svc.llm.speak = speak
    r1 = owner.post("/app/api/speak", json={"text": "Hallo du"})
    assert r1.status_code == 200, r1.text
    r2 = owner.post("/app/api/speak", json={"text": "Hallo du"})
    assert r2.status_code == 200 and r1.content == r2.content and len(calls) == 1


async def test_school_day_switches_at_20_and_skips_weekend(svc):
    from datetime import date, timedelta

    from app import webapp
    tz = ZoneInfo("Europe/Berlin")

    async def lessons(day, use_cache=True):
        if day.weekday() >= 5:
            return []
        s = datetime(day.year, day.month, day.day, 8, tzinfo=tz)
        return [{"start": s, "end": s + timedelta(minutes=45), "subject": "M", "cancelled": False}]
    svc.lessons = lessons
    fri = date(2026, 12, 18)
    d = await webapp.school_day(svc, datetime(2026, 12, 18, 19, 59, tzinfo=tz), [])
    assert d["label"] == "Heute" and d["date"] == fri.isoformat()
    d = await webapp.school_day(svc, datetime(2026, 12, 18, 20, 0, tzinfo=tz), [])
    assert d["label"] == "Montag" and d["date"] == "2026-12-21"
    d = await webapp.school_day(svc, datetime(2026, 12, 17, 21, 0, tzinfo=tz), [])
    assert d["label"] == "Morgen"
    # Einstellung: ab 14 Uhr bzw. gleich nach der letzten Stunde
    svc.store.set("app_settings", {"school_switch": 14})
    d = await webapp.school_day(svc, datetime(2026, 12, 17, 14, 0, tzinfo=tz), [])
    assert d["label"] == "Morgen"
    svc.store.set("app_settings", {"school_switch": 0})
    today = [{"label": "Heute", "lessons": [{"start": "08:00", "end": "13:15", "cancelled": False}]}]
    d = await webapp.school_day(svc, datetime(2026, 12, 17, 13, 0, tzinfo=tz), today)
    assert d["label"] == "Heute"
    d = await webapp.school_day(svc, datetime(2026, 12, 17, 13, 15, tzinfo=tz), today)
    assert d["label"] == "Morgen"
    svc.store.set("app_settings", {"school_switch": 99})  # ungültig → Standard 20 Uhr
    assert webapp.school_switch(svc) == 20
