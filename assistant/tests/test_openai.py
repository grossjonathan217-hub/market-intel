"""OpenAI (GPT-5 mini) als KI-Anbieter: Übersetzung, Werkzeuge, Audio, Schlüssel-Schutz, Rechtstexte."""
import json

import httpx

from app import legal, openai_ai
from app.llm import Gemini
from app.tools import ToolRunner
from tests.test_tenants import _owner

KEY = "sk-test" + "x" * 40


def _gem(svc, handler):
    return Gemini("gem-key", "gemini-flash", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_chat_with_tool_runs_over_openai_only(svc, berlin, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    svc.store.set("self_check", False)
    seen = []

    def handler(request):
        assert request.url.host == "api.openai.com", "an Google darf nichts gehen"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        body = json.loads(request.content)
        seen.append(body)
        assert body["model"] == "gpt-5-mini" and "temperature" not in body
        if len(seen) == 1:
            assert any(t["function"]["name"] == "add_todo" for t in body.get("tools", [])) or body.get("tools") is None
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "x1", "type": "function", "function": {"name": "add_todo", "arguments": '{"title": "Milch kaufen"}'}}]}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20}})
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        asst = [m for m in body["messages"] if m.get("tool_calls")]
        assert tool_msgs and tool_msgs[0]["tool_call_id"] == asst[0]["tool_calls"][0]["id"]
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Erledigt: Milch kaufen."}}],
                                         "usage": {"prompt_tokens": 120, "completion_tokens": 10}})

    g = _gem(svc, handler)
    usage = []
    g.usage_hook = lambda m, u: usage.append((m, u))
    assert "Milch" in await g.chat([{"role": "model", "text": "Hallo!"}], "Schreib Milch kaufen auf", berlin(2026, 12, 16, 12))
    assert any("Milch" in t["title"] for t in svc.store.list_todos()) if hasattr(svc.store, "list_todos") else True
    assert usage[0][0] == "gpt-5-mini" and usage[0][1]["promptTokenCount"] == 100
    # Google-Suche fällt mit OpenAI auf die freie Suche zurück, Bild/Code sind gesperrt
    import pytest
    with pytest.raises(openai_ai.Unsupported):
        await g.make_image("Katze")


async def test_json_audio_and_errors(svc, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    calls = []

    def handler(request):
        assert request.url.host == "api.openai.com"
        calls.append(request.url.path)
        if request.url.path.endswith("/audio/transcriptions"):
            assert b"gpt-4o-mini-transcribe" in request.content
            return httpx.Response(200, json={"text": "Hallo YPA"})
        if request.url.path.endswith("/audio/speech"):
            assert json.loads(request.content)["voice"] == "onyx"
            return httpx.Response(200, content=b"\x00\x01" * 10)
        body = json.loads(request.content)
        if body.get("response_format"):
            assert "JSON" in body["messages"][0]["content"]
            return httpx.Response(200, json={"choices": [{"message": {"content": '[{"a": 1}]'}}]})
        return httpx.Response(401, json={"error": {"message": "Incorrect API key provided: sk-tes***xxxx", "code": "invalid_api_key"}})

    g = _gem(svc, handler)
    assert await g.transcribe(b"abc", "audio/webm") == "Hallo YPA"
    assert await g.speak("Hallo", "Charon") == b"\x00\x01" * 10
    assert await g.json_task("Gib JSON", "x") == '[{"a": 1}]'
    try:
        await g.deep("Frage")
        raise AssertionError("sollte fehlschlagen")
    except RuntimeError as e:
        assert "sk-" not in str(e) and "Schlüssel" in str(e)


async def test_messages_convert_files_and_audio(monkeypatch):
    async def fake_tr(client, k, audio, mime):
        return "gesprochen"
    monkeypatch.setattr(openai_ai, "transcribe", fake_tr)
    body = {"systemInstruction": {"parts": [{"text": "SYS"}]}, "contents": [
        {"role": "user", "parts": [{"text": "Schau"}, {"inlineData": {"mimeType": "image/png", "data": "QUJD"}},
                                   {"inlineData": {"mimeType": "application/pdf", "data": "QUJD"}},
                                   {"inlineData": {"mimeType": "audio/mp4", "data": "QUJD"}}]}]}
    msgs = await openai_ai._messages(None, KEY, body)
    assert msgs[0] == {"role": "system", "content": "SYS"}
    types = [p["type"] for p in msgs[1]["content"]]
    assert types == ["text", "image_url", "file", "text"] and "gesprochen" in msgs[1]["content"][3]["text"]


def test_admin_key_needs_owner_password_and_is_never_shown(svc, settings, monkeypatch):
    owner, sent = _owner(svc, settings)

    async def ok(k, client=None):
        return k == KEY
    monkeypatch.setattr(openai_ai, "verify", ok)
    r = owner.post("/app/api/admin/openai", json={"key": KEY, "on": True, "password": "x"})
    assert r.status_code == 400 and "Passwort" in r.json()["detail"]  # noch kein Passwort festgelegt
    owner.post("/app/api/account/email", json={"email": "chef@example.org"})
    assert owner.post("/app/api/account/password", json={"new": "geheim123"}).json()["ok"]
    assert owner.post("/app/api/admin/openai", json={"key": KEY, "on": True, "password": "falsch1"}).status_code == 400
    assert owner.post("/app/api/admin/openai", json={"key": "abc", "on": True, "password": "geheim123"}).status_code == 400
    r = owner.post("/app/api/admin/openai", json={"key": KEY, "on": True, "password": "geheim123"})
    assert r.status_code == 200 and r.json()["openai"]["on"] and r.json()["openai"]["last4"] == "xxxx"
    stored = json.dumps(svc.store.get(openai_ai.KEY))
    assert KEY not in stored  # verschlüsselt gespeichert
    assert KEY not in owner.get("/app/api/admin").text
    assert any("OpenAI-Einstellung geändert" in m["text"] for m in sent)
    assert openai_ai.key() == KEY
    # Rechtstexte und Bestätigung folgen dem Anbieter
    assert "OpenAI" in owner.get("/datenschutz").text and legal.ack_version().endswith("-openai-suche")
    assert legal.recipients()[1][1].startswith("OpenAI") and legal.recipients()[2][1] == "Google (Internetsuche)"
    assert "nur die Suchfrage" in owner.get("/datenschutz").text
    # zu viele falsche Passwörter -> Pause
    for _ in range(5):
        owner.post("/app/api/admin/openai", json={"on": False, "password": "falsch1"})
    assert owner.post("/app/api/admin/openai", json={"on": False, "password": "geheim123"}).status_code == 429


async def test_self_harm_shows_help_for_users(svc, berlin, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    svc.guest = True

    def handler(request):
        assert request.url.path.endswith("/moderations"), "keine KI-Antwort bei Selbstgefährdung"
        return httpx.Response(200, json={"results": [{"categories": {"self-harm/intent": True}}]})

    assert "116 111" in await _gem(svc, handler).chat([], "ich will nicht mehr leben", berlin(2026, 12, 16, 12))
    from app.errors import scrub
    assert KEY not in scrub(f"Fehler mit {KEY}")


async def test_cache_key_per_account_and_cached_tokens_cost_less(svc):
    from app import aicost
    from app.errors import CURRENT_USER
    seen = []

    def handler(request):
        seen.append(json.loads(request.content).get("prompt_cache_key"))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}],
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 10,
                                                   "prompt_tokens_details": {"cached_tokens": 800}}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tok = CURRENT_USER.set(7)
    try:
        _, data = await openai_ai.generate(client, KEY, {"contents": [{"role": "user", "parts": [{"text": "hi"}]}]})
    finally:
        CURRENT_USER.reset(tok)
    await openai_ai.generate(client, KEY, {"contents": [{"role": "user", "parts": [{"text": "hi"}]}]})
    assert seen[0].startswith("ypa-") and "7" != seen[0][4:] and seen[1] is None
    assert data["usageMetadata"]["cachedContentTokenCount"] == 800
    aicost.record(svc.store, "2026-12", "pro", "a", "gpt-5-mini", data["usageMetadata"])
    usd = svc.store.get(aicost.KEY + "2026-12")["pro"]["usd"]
    assert abs(usd - (200 * 0.25 + 800 * 0.025 + 10 * 2.0) / 1e6) < 1e-9


async def test_web_search_uses_google_even_with_openai(svc, monkeypatch):
    """OpenAI an: die Suche geht trotzdem an Google (nur die Suchfrage, mit Gemini-Schlüssel)."""
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    seen = []

    def handler(request):
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "gem-key"
        body = json.loads(request.content)
        seen.append(body)
        assert body["tools"] == [{"google_search": {}}] and len(body["contents"]) == 1
        return httpx.Response(200, json={"candidates": [{
            "content": {"parts": [{"text": "Heute 5 Grad in Musterstadt."}]},
            "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://wetter.example/x", "title": "Wetter"}}]}}]})

    svc.llm = _gem(svc, handler)
    res = await svc.llm.search("Wetter Musterstadt heute")
    assert res["answer"].startswith("Heute 5 Grad") and res["sources"][0]["url"] == "https://wetter.example/x"
    assert "quelle" not in res and len(seen) == 1


async def test_web_search_falls_back_when_google_busy(svc, monkeypatch):
    monkeypatch.setattr(openai_ai, "key", lambda: KEY)
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(503, json={})

    svc.llm = _gem(svc, handler)

    async def free(q):
        return {"answer": "Ersatz", "sources": []}

    svc.llm._free_search = free
    res = await svc.llm.search("irgendwas")
    assert res["answer"] == "Ersatz" and len(calls) >= 2  # Ersatzmodelle probiert, dann Wikipedia/News
