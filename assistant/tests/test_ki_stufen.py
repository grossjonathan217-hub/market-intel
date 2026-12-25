"""KI je Tarif: Kostenlos sparsam, Pro mittel, Premium mittel + starkes Modell bei schweren Fragen (mit Budget)."""
import json

import httpx

from app import aicost, openai_ai
from app.llm import Gemini, is_hard
from app.tools import ToolRunner


def _g(svc, tier, seen, budget=True):
    def handler(request):
        if request.url.path.endswith("/moderations"):
            return httpx.Response(200, json={"results": [{"flagged": False}]})
        if "openai" in request.url.host:
            b = json.loads(request.content)
            seen.append((b["model"], b["reasoning_effort"]))
            return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
        seen.append(request.url.path.split("/models/")[1].split(":")[0])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
    svc.store.set("self_check", False)
    g = Gemini("k", "gemini-lite", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)),
               pro_model="gemini-big")
    g.mid_model, g.tier_fn, g.budget_ok = "gemini-mid", (lambda: tier), (lambda: budget)
    return g


def test_hard_questions():
    assert is_hard("Erklär mir die Photosynthese") and is_hard("x" * 301) and is_hard("hi", attachments=True)
    assert not is_hard("Erinnere mich um 5 an Sport") and not is_hard("haha")


async def test_model_per_tier_gemini(svc, berlin):
    now = berlin(2026, 12, 16, 12)
    for tier, msg, want, budget in (("free", "Erklär mir Brüche", "gemini-lite", True),
                                    ("pro", "Erklär mir Brüche", "gemini-mid", True),
                                    ("premium", "Wie spät fährt mein Bus heute so", "gemini-mid", True),
                                    ("premium", "Erklär mir Brüche", "gemini-big", True),
                                    ("premium", "Erklär mir Brüche", "gemini-mid", False)):   # Budget aufgebraucht
        seen = []
        await _g(svc, tier, seen, budget).chat([], msg, now)
        assert seen[0] == want, (tier, msg, seen)


async def test_model_per_tier_openai(svc, berlin, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: "sk-test-" + "a" * 40)
    now = berlin(2026, 12, 16, 12)
    seen = []
    await _g(svc, "free", seen).chat([], "Erklär mir Brüche", now)
    await _g(svc, "pro", seen).chat([], "Erklär mir Brüche", now)
    await _g(svc, "premium", seen).chat([], "Erklär mir Brüche", now)
    assert seen == [("gpt-5-mini", "low"), ("gpt-5-mini", "medium"), ("gpt-5", "low")]
    assert aicost.price("gpt-5") == (1.25, 10.0) and aicost.price("gpt-5-mini") == (0.25, 2.0)


def test_admin_sets_premium_budget(svc, settings):
    from tests.test_tenants import _owner
    owner, _ = _owner(svc, settings)
    assert owner.get("/app/api/admin/aicost").json()["prem_budget"] == 8.0
    assert owner.post("/app/api/admin/aicost", json={"prem_budget": "5,50"}).json()["prem_budget"] == 5.5
    assert owner.post("/app/api/admin/aicost", json={"prem_budget": "abc"}).status_code == 400
    assert owner.get("/app/api/admin/aicost").json()["prem_budget"] == 5.5


async def test_reply_time_is_measured_and_read_tools_run_together(svc, berlin):
    from app import load
    from app.llm import _read_only
    load.REPLIES.clear()
    seen = []
    await _g(svc, "pro", seen).chat([], "Erklär mir Brüche", berlin(2026, 12, 16, 12))
    st = load.reply_stats()
    assert st["n"] == 1 and st["slow"][0]["model"] == "mittel" and st["slow"][0]["calls"] >= 1
    assert _read_only("get_weather") and _read_only("web_search") and not _read_only("add_todo")
    assert not _read_only("load_tools")
