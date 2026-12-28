"""Live-Antworten im Chat: Text Stück für Stück, Status bei Werkzeugen, kürzeres Nachdenken bei normalen Fragen."""
import json

import httpx

from app import livechat as live, openai_ai
from app.llm import Gemini
from app.tools import ToolRunner
from tests.test_ki_stufen import _g

KEY = "sk-test-" + "a" * 40


def _sse(events):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"


async def test_openai_stream_text_and_tools():
    def handler(request):
        b = json.loads(request.content)
        assert b["stream"] is True
        if "Wetter" in json.dumps(b["messages"]):
            ev = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "get_weather", "arguments": '{"ci'}}]}}]},
                  {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'ty": "Bonn"}'}}]}}]}]
        else:
            ev = [{"choices": [{"delta": {"content": "Hal"}}]}, {"choices": [{"delta": {"content": "lo!"}}]},
                  {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}]
        return httpx.Response(200, text=_sse(ev), headers={"content-type": "text/event-stream"})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    got = []
    _, d = await openai_ai.generate(client, KEY, {"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
                                    on_delta=got.append)
    assert got == ["Hal", "lo!"] and d["candidates"][0]["content"]["parts"] == [{"text": "Hallo!"}]
    assert d["usageMetadata"]["promptTokenCount"] == 5
    got.clear()
    _, d = await openai_ai.generate(client, KEY, {"contents": [{"role": "user", "parts": [{"text": "Wetter?"}]}]},
                                    on_delta=got.append)
    assert not got and d["candidates"][0]["content"]["parts"] == [{"functionCall": {"name": "get_weather",
                                                                                     "args": {"city": "Bonn"}}}]


async def test_gemini_stream_into_sink(svc, berlin):
    def handler(request):
        assert ":streamGenerateContent" in request.url.path and request.url.params.get("alt") == "sse"
        ev = [{"candidates": [{"content": {"parts": [{"text": "Guten "}]}}]},
              {"candidates": [{"content": {"parts": [{"text": "Tag"}]}}], "usageMetadata": {"promptTokenCount": 3}}]
        return httpx.Response(200, text=_sse(ev)[:-len("data: [DONE]\n\n")])
    svc.store.set("self_check", False)
    g = Gemini("k", "gemini-lite", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    sink = live.open_for(42)
    seen = []
    orig = sink.add
    sink.add = lambda d: (seen.append(d), orig(d))
    try:
        assert await g.chat([], "Hallo", berlin(2026, 12, 16, 12)) == "Guten Tag"
        assert live.view(42)["text"] == "Guten Tag" and seen == ["Guten ", "Tag"]
    finally:
        live.close(42, sink)
    assert live.view(42) == {"text": "", "status": "", "on": False}


def test_status_text():
    assert live.status_for(["get_weather"]).startswith("🌤️")
    assert live.status_for(["web_search"]).startswith("🔎")
    assert live.status_for(["was_ganz_anderes"]).startswith("⚙️")
    s = live.open_for(7)
    s.add("x")
    live.tools_running(["list_events"])
    assert live.view(7)["text"] == "" and live.view(7)["status"]
    live.close(7, s)


async def test_pro_thinks_longer_only_for_hard_questions(svc, berlin, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    now, seen = berlin(2026, 12, 16, 12), []
    await _g(svc, "pro", seen).chat([], "Was kann ich heute Abend kochen", now)
    await _g(svc, "pro", seen).chat([], "Erklär mir Brüche", now)
    assert seen == [("gpt-5-mini", "low"), ("gpt-5-mini", "medium")]


def test_location_parse_and_block():
    assert live.parse_loc("50.7374,7.0982") == (50.74, 7.1)
    assert live.parse_loc("") is None and live.parse_loc("abc") is None and live.parse_loc("95,7") is None
    assert live.parse_loc("0,0") is None
    assert live.here_block() == ""
    tok = live.HERE.set({"lat": 50.74, "lon": 7.1, "name": "Bonn"})
    try:
        b = live.here_block()
        assert "Bonn" in b and "50.74" in b and 'city="Bonn"' in b and "nicht merken" in b
    finally:
        live.HERE.reset(tok)


async def test_location_reaches_ai_only_for_that_message(svc, berlin):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["systemInstruction"]["parts"][0]["text"])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
    svc.store.set("self_check", False)
    g = Gemini("k", "gemini-lite", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    tok = live.HERE.set({"lat": 50.74, "lon": 7.1, "name": "Bonn"})
    try:
        await g.chat([], "Wie wird das Wetter hier?", berlin(2026, 12, 16, 12))
    finally:
        live.HERE.reset(tok)
    await g.chat([], "Wie wird das Wetter hier?", berlin(2026, 12, 16, 12))
    assert "Aktueller Standort" in sent[0] and "Bonn" in sent[0] and "Aktueller Standort" not in sent[1]
    assert not any("50.74" in m["text"] for m in svc.store.history(20))  # nicht im Verlauf


def test_privacy_mentions_location_in_chat():
    from app import legal
    import inspect
    src = inspect.getsource(legal)
    assert "Chat-Nachrichten, die nach" in src and legal.PRIVACY_VERSION == "2026-12-25"


def test_chat_form_location_sets_here(svc, settings, monkeypatch):
    from app import onboarding
    from tests.test_tenants import _owner
    seen = []

    async def fake_city(lat, lon):
        return "Bonn"
    monkeypatch.setattr(onboarding, "reverse_city", fake_city)
    async def fake_chat(history, text, now, *a, **k):
        seen.append(live.HERE.get())
        return "OK"
    class LLM:
        calls = 0
        chat = staticmethod(fake_chat)
    svc.llm = LLM()
    owner, _ = _owner(svc, settings)
    owner.post("/app/api/chat", data={"text": "Wie wird das Wetter hier?", "loc": "50.7374,7.0982"})
    owner.post("/app/api/chat", data={"text": "Wie wird das Wetter hier?"})
    assert seen and seen[0] == {"lat": 50.74, "lon": 7.1, "name": "Bonn"} and seen[-1] is None
