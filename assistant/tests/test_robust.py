import os

import pytest

from app import brain
from app.db import Store
from app.llm import select_memories
from app.main import RateLimiter
from app.tools import SOURCES_KEY, ToolRunner


def test_rate_limiter():
    rl = RateLimiter()
    assert all(rl.allow("k", 3, 60, now=t) for t in (0, 1, 2))
    assert not rl.allow("k", 3, 60, now=3)
    assert rl.allow("k", 3, 60, now=61)
    assert rl.allow("other", 3, 60, now=3)


def test_select_memories_keeps_relevant():
    mems = [{"id": i, "text": f"Eintrag Nummer {i}"} for i in range(1, 301)]
    mems[4]["text"] = "Lieblingsessen ist Lasagne"
    sel = select_memories(mems, "Was ist mein Lieblingsessen?", limit=50)
    assert len(sel) <= 50 and any(m["id"] == 5 for m in sel) and sel[-1]["id"] == 300
    assert select_memories(mems[:10], "x") == mems[:10]


def test_update_memory_and_learn_updates():
    s = Store(":memory:")
    mid = s.add_memory("Spielt Fußball")
    assert s.update_memory(mid, "Spielt  Handball statt Fußball")
    assert s.memories()[0]["text"] == "Spielt Handball statt Fußball"
    raw = '["Mag Pizza", {"id": 1, "text": "Spielt jetzt Tennis"}]'
    assert brain.parse_facts(raw) == ["Mag Pizza"]
    assert brain.parse_updates(raw) == [{"id": 1, "text": "Spielt jetzt Tennis"}]


def test_backup(tmp_path):
    s = Store(str(tmp_path / "a.db"))
    s.add_memory("Testeintrag")
    dest = str(tmp_path / "b.db")
    s.backup(dest)
    assert os.path.exists(dest) and Store(dest).memories()[0]["text"] == "Testeintrag"


@pytest.mark.asyncio
async def test_sources_logged_and_returned(svc, monkeypatch):
    tr = ToolRunner(svc)

    async def fake_search(query):
        return {"answer": "42", "sources": [{"title": "Quelle A", "url": "https://a.example"}]}

    monkeypatch.setattr(tr, "t_web_search", fake_search)
    await tr.run("web_search", {"query": "Sinn des Lebens"})
    assert svc.store.get(SOURCES_KEY)[-1]["sources"][0]["url"] == "https://a.example"
    r = await tr.run("get_sources", {"query": "sinn"})
    assert r["recherchen"][0]["query"] == "Sinn des Lebens"


@pytest.mark.asyncio
async def test_set_voice_replies_no_crash(svc):
    r = await ToolRunner(svc).run("set_voice_replies", {"mode": "aus"})
    assert "error" not in r, r


@pytest.mark.asyncio
async def test_unknown_tool_args_ignored(svc):
    # Auto-Fehler #1: die KI schickte list_todos ein erfundenes Argument „due“
    svc.store.add_todo("Mathe lernen")
    r = await ToolRunner(svc).run("list_todos", {"due": "heute"})
    assert "error" not in r, r
    assert any("Mathe" in str(t) for t in r["todos"])


@pytest.mark.asyncio
async def test_unclear_date_time_asks_back(svc):
    from datetime import date as _d
    from datetime import time as _t

    from app.tools import _parse_date, _parse_time
    assert _parse_time("8 Uhr") == _t(8, 0) and _parse_time("7.45") == _t(7, 45)
    assert _parse_date("20.12.", _d(2026, 12, 11)) == _d(2026, 12, 20)
    assert _parse_date("3.1.", _d(2026, 12, 11)) == _d(2027, 1, 3)
    tr = ToolRunner(svc)
    for name, args in (("plan_departure", {"destination": "Schule", "arrival_time": "irgendwann"}),
                       ("plan_wakeup", {"destination": "Schule", "arrival_time": "bald"}),
                       ("create_study_plan", {"exam_title": "Mathe", "exam_date": "nächste Woche"})):
        r = await tr.run(name, args)
        assert r.get("rueckfrage") and "nicht verstanden" in r["error"], (name, r)


def test_quick_buttons_without_ai():
    from app.llm import TOO_MUCH, TOO_MUCH_END
    from app.main import quick_buttons
    assert quick_buttons("Soll ich das eintragen?") == ["Ja", "Nein"]
    assert quick_buttons("Wie heißt du?") == [] and quick_buttons("Erledigt ✅") == []
    assert quick_buttons(f"{TOO_MUCH}\n\nTeil 1 fertig.\n\n{TOO_MUCH_END}") == ["Weiter"]


@pytest.mark.asyncio
async def test_mail_missing_shows_setup_link(svc):
    from app.tools import MAIL_SETUP
    r = await ToolRunner(svc).run("get_emails", {})
    assert r["error"] == "Verbinde dich erst mit deiner E-Mail." and svc.mail_setup_hint
    assert MAIL_SETUP == "[[setup:email]]"
