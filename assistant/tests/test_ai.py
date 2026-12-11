"""Tests für die KI-Ausbaustufe: Claude, Selbstkontrolle, Knöpfe, Karteikarten, Ziele, Probeklausur, Diagramme."""
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx

from app import coach, smart
from app.llm import TOO_MUCH, TOO_MUCH_END, Gemini
from app.main import send_reply
from app.tools import DECLARATIONS, ToolRunner


async def test_self_check_corrects_wrong_math(svc, berlin):
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
                {"text": "15 % von 240 sind 38 – das ist die Antwort auf deine Frage."}]}}]})
        assert "ANTWORT" in body["contents"][0]["parts"][0]["text"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": "15 % von 240 sind 36 – das ist die Antwort auf deine Frage."}]}}]})

    g = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert "36" in await g.chat([], "Was sind 15% von 240?", berlin(2026, 12, 7, 12))
    svc.store.set("self_check", False)
    calls.clear()
    assert "38" in await g.chat([], "Was sind 15% von 240?", berlin(2026, 12, 7, 12))


async def test_pro_model_falls_back(svc, berlin):
    used = []

    def handler(request):
        used.append(request.url.path)
        if "pro" in request.url.path:
            return httpx.Response(429, json={"error": {"message": "quota"}})
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Hi!"}]}}]})

    g = Gemini("k", "flash", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)),
               pro_model="pro-x")
    g._sleep = lambda s: __import__("asyncio").sleep(0)
    g.fallbacks = ()
    svc.store.set("ai_model", "pro")
    # Chat nutzt immer das sparsame Modell – auch wenn „pro“ gewählt ist
    assert await g.chat([], "Hallo", berlin(2026, 12, 7, 12)) == "Hi!"
    assert used and not any("pro-x" in u for u in used)
    # Schwere Aufgaben versuchen das starke Modell und fallen bei vollem Limit zurück
    used.clear()
    assert await g.deep("Erklär Photosynthese ausführlich") == "Hi!"
    assert any("pro-x" in u for u in used) and "flash" in used[-1]


async def test_claude_backend_runs_tools(svc):
    from app.claude import Claude, claude_tools, to_messages
    tools = claude_tools(DECLARATIONS)
    assert all("input_schema" in t for t in tools)
    msgs = to_messages([{"role": "model", "text": "Hey"}, {"role": "user", "text": "a"}], "b",
                       [{"mime": "image/png", "data": b"x"}])
    assert msgs[0]["role"] == "user" and msgs[-1]["content"][0]["type"] == "image"

    class Msgs:
        def __init__(self):
            self.n = 0

        async def create(self, **kw):
            self.n += 1
            assert kw["fallbacks"] == "default"
            if self.n == 1:
                return SimpleNamespace(stop_reason="tool_use", content=[
                    SimpleNamespace(type="tool_use", id="t1", name="calculate", input={"expression": "2+3"})])
            res = kw["messages"][-1]["content"][0]
            assert res["tool_use_id"] == "t1" and '"result": 5' in res["content"]
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Das sind 5.")])

    fake = SimpleNamespace(beta=SimpleNamespace(messages=Msgs()))
    c = Claude("k", "claude-opus-5-5", client=fake)
    assert await c.chat("sys", [], "2+3?", None, ToolRunner(svc), DECLARATIONS) == "Das sind 5."


async def test_set_ai_model_needs_key(svc):
    t = ToolRunner(svc)
    assert "error" in await t.run("set_ai_model", {"model": "claude"})
    assert (await t.run("set_ai_model", {"model": "pro"}))["ok"]


async def test_reply_buttons(svc, recorder):
    from conftest import open_window
    open_window(svc)
    text = await send_reply(svc, "Soll ich das eintragen?\n[[Knöpfe: Ja | Nein]]")
    assert text == "Soll ich das eintragen?" and "Knöpfe" not in json.dumps(recorder.bodies[-1], ensure_ascii=False) and "Ja" in json.dumps(recorder.bodies[-1])


async def test_flashcards_leitner(svc):
    class LLM:
        async def json_task(self, i, m):
            return '[{"q": "Was ist Mitose?", "a": "Zellteilung"}, {"q": "Phase 1?", "a": "Prophase"}]'
    svc.llm = LLM()
    assert (await coach.make_flashcards(svc, "Bio", "Text"))["neue_karten"] == 2
    c = coach.next_card(svc)
    assert c["noch_faellig"] == 2 and "Zellteilung" not in json.dumps(c)
    r = coach.grade_card(svc, c["card_id"], True)
    assert r["richtige_antwort"] == "Zellteilung"
    assert coach.next_card(svc)["noch_faellig"] == 1
    c2 = coach.next_card(svc)
    coach.grade_card(svc, c2["card_id"], False)
    assert coach.next_card(svc)["card_id"] == c2["card_id"]  # falsch -> heute nochmal
    assert coach.decks(svc)[0]["karten"] == 2
    later = coach.due_cards(svc, today=svc.now().date() + timedelta(days=2))
    assert len(later) == 2


async def test_goals_exam_review_mood(svc):
    class LLM:
        async def deep(self, prompt):
            return "PLAN" if "Ziel" in prompt else ("KLAUSUR" if "Probeklassenarbeit" in prompt else "KORREKTUR Note 2")

        async def summarize(self, instr, material, now):
            assert "Stimmung" in material
            return "📊 *Dein Wochenrückblick*"
    svc.llm = LLM()
    g = await coach.add_goal(svc, "Note 2 in Mathe", "2027-03-01")
    coach.goal_checkin(svc, g["goal_id"], "2,3 in der Kurzkontrolle")
    assert coach.list_goals(svc)[0]["letzte_fortschritte"]
    assert (await coach.create_mock_exam(svc, "Mathe", "Brüche"))["probeklausur"] == "KLAUSUR"
    assert "Note 2" in (await coach.grade_mock_exam(svc, "1) 3/4"))["korrektur"]
    assert (await coach.week_review(svc)).startswith("📊")
    today = svc.now().date()
    for i in range(3):
        smart.log_mood(svc, 3, None, today - timedelta(days=i))
    assert "116 111" in coach.mood_warning(svc)
    assert coach.mood_warning(svc) is None  # nicht ständig


async def test_charts(svc):
    assert coach.chart_png(svc, "stimmung") is None
    smart.log_mood(svc, 7, None, svc.now().date())
    smart.log_mood(svc, 5, None, svc.now().date() - timedelta(days=1))
    png = coach.chart_png(svc, "stimmung")
    assert png[:4] == b"\x89PNG"
    svc.store.execute("INSERT INTO grades(subject, grade, date) VALUES('Mathe', 2.0, '2026-11-01')")
    assert coach.chart_png(svc, "noten", "mathe")[:4] == b"\x89PNG"


async def test_live_model_pick(svc, monkeypatch):
    from app import live
    svc.settings.gemini_api_key = "k"

    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def get(self, *a, **k):
            return httpx.Response(200, request=httpx.Request("GET", "http://x"), json={"models": [
                {"name": "models/gemini-x-live", "supportedGenerationMethods": ["bidiGenerateContent"]},
                {"name": "models/gemini-2.5-flash-native-audio-latest",
                 "supportedGenerationMethods": ["bidiGenerateContent"]},
                {"name": "models/gemini-flash", "supportedGenerationMethods": ["generateContent"]}]})
    monkeypatch.setattr(live.httpx, "AsyncClient", C)
    assert await live.find_live_model(svc) == "gemini-2.5-flash-native-audio-latest"


def test_call_page_needs_token(svc):
    from fastapi.testclient import TestClient
    from app.main import create_app
    svc.settings.focus_token = "geheim"
    svc.llm = object()
    with TestClient(create_app(svc, start_scheduler=False)) as c:
        assert c.get("/anruf", params={"token": "falsch"}).status_code == 403
        r = c.get("/anruf", params={"token": "geheim"})
        assert r.status_code == 200 and "Anrufen" in r.text


async def test_guest_saver_uses_fewer_and_smaller_requests(svc, berlin):
    from app.llm import SAVER_HISTORY, SAVER_STEPS, ack_reply, trim_history
    assert ack_reply("Danke!") == "Gern! 😊" and ack_reply("okay 👍") == "👍"
    assert ack_reply("Danke, wie wird das Wetter?") is None and ack_reply("ok stell einen Wecker") is None
    long = [{"role": "user" if i % 2 == 0 else "model", "text": f"{i} " + "x" * 3000} for i in range(30)]
    short = trim_history(long)
    assert len(short) == SAVER_HISTORY and short[-1]["text"] == long[-1]["text"] and len(short[0]["text"]) < 1300

    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        if "tools" in calls[-1]:  # bleibt in der Werkzeug-Schleife hängen
            return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "get_weather", "args": {}}}]}}]})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})

    g = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    g.saver = lambda: True
    reply = await g.chat(long, "Wie wird das Wetter?", berlin(2026, 12, 7, 12))
    # keine Endlos-Runden, keine Nachkontrolle – nur eine kurze Zusammenfassung ohne Werkzeuge
    assert len(calls) == SAVER_STEPS + 1 and "tools" not in calls[-1]
    assert reply.startswith(TOO_MUCH) and "OK" in reply and reply.endswith(TOO_MUCH_END)
    calls.clear()
    await g.chat(long, "Wie wird das Wetter?", berlin(2026, 12, 7, 12))
    first = calls[0]["contents"]
    assert sum(len(p.get("text", "")) for c in first for p in c["parts"]) < 20000

    # Rechnungen werden auch im Sparmodus nachkontrolliert
    calls.clear()

    def math(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
            {"text": "15 % von 240 sind 36 – das ist die Antwort auf deine Frage."}]}}]})

    g.client = httpx.AsyncClient(transport=httpx.MockTransport(math))
    await g.chat([], "Was sind 15% von 240?", berlin(2026, 12, 7, 12))
    assert len(calls) == 2

    # Ohne Sparmodus (z. B. dein eigener Chat) bleibt alles wie bisher
    g.saver = None
    calls.clear()
    g.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    await g.chat(long[-30:], "Wie wird das Wetter?", berlin(2026, 12, 7, 12))
    assert len(calls) > SAVER_STEPS


async def test_ai_stages_per_tier(svc, berlin):
    from app.llm import PROFILES
    calls = []

    def loop(request):
        body = json.loads(request.content)
        calls.append(body)
        if "tools" in body:
            return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "get_weather", "args": {}}}]}}]})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Teil 1 erledigt."}]}}]})

    g = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(loop)))
    g.saver = lambda: True
    svc.store.set("self_check", False)  # Nachkontrolle hier ausblenden, nur Schritte zählen
    long = [{"role": "user" if i % 2 == 0 else "model", "text": f"{i} " + "y" * 3000} for i in range(30)]
    for level, steps in (("spar", 6), ("mittel", 10), ("voll", 15)):
        g.level = lambda lv=level: lv
        calls.clear()
        await g.chat(long, "Mach alles auf einmal", berlin(2026, 12, 7, 12))
        assert len(calls) == steps + 1 == PROFILES[level]["steps"] + 1
        hist = [c for c in calls[0]["contents"] if c["role"] == "model"]
        assert len(calls[0]["contents"]) <= PROFILES[level]["history"] + 2  # + Chat-Beginn + neue Nachricht
        cut = any(p.get("text", "").endswith("[…]") for c in calls[0]["contents"] for p in c["parts"])
        assert cut == (level != "voll"), (level, hist[:1])
    # Sparmodus aus (Admin-Schalter) -> volle Stufe für alle
    g.saver = lambda: False
    g.level = lambda: "spar"
    assert g.stage() == "voll"


async def test_real_ai_costs_counted(svc, berlin):
    from app import aicost

    def handler(request):
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Hi!"}]}}],
                                         "usageMetadata": {"promptTokenCount": 10000, "candidatesTokenCount": 500}})

    g = Gemini("k", "gemini-3.5-flash-lite", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    g.usage_hook = lambda m, u: aicost.record(svc.store, "2026-12", "pro", "konto-a", m, u)
    await g.chat([], "Hallo", berlin(2026, 12, 7, 12))
    await g.chat([], "Hallo", berlin(2026, 12, 7, 12))
    rows = aicost.report(svc.store, "2026-12")
    assert rows[0]["tier"] == "pro" and rows[0]["users"] == 1 and rows[0]["calls"] == 2
    # 2 × (10.000 × 0,10 $ + 500 × 0,40 $) / 1 Mio. = 0,0024 $ ≈ 0,0022 €
    assert rows[0]["per_call_ct"] > 0 and rows[0]["eur"] < 0.01
    assert aicost.price("gemini-pro-latest") == (2.00, 12.00)
