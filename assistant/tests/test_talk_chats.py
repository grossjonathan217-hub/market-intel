"""Gesprächsmodus: eigener Chat (im Verlauf unter „Gespräche“), Antwort bleibt dort, Vorlesen zählt einmal."""
from app.db import CHAT, Store


def test_talk_chat_store():
    s = Store(":memory:")
    s.add_message("user", "Hallo")
    main = s.current_chat()
    t = s.start_talk()
    assert t != main and s.current_chat() == t and s.start_talk() == t   # leerer Gesprächs-Chat bleibt
    s.add_message("user", "Wie wird das Wetter?")
    s.add_message("model", "Sonnig.")
    s.add_message("user", "Und morgen?")
    assert [h["text"] for h in s.history()][-3:] == ["Wie wird das Wetter?", "Sonnig.", "Und morgen?"]
    assert s.new_chat() != t                                            # neuer Chat ist kein Gespräch
    s.switch_chat(main)
    tok = CHAT.set(t)                                                   # späte Antwort bleibt im Gespräch
    try:
        s.add_message("model", "Morgen Regen.")
    finally:
        CHAT.reset(tok)
    assert s.current_chat() == main
    chats = {c["chat"]: c for c in s.chats()}
    assert chats[t]["talk"] and not chats[main]["talk"] and chats[t]["n"] == 4


def test_talk_api_and_speak_counts_once(svc, settings, monkeypatch):
    from tests.test_tenants import _owner
    owner, _ = _owner(svc, settings)
    from app import premium
    monkeypatch.setattr(premium, "is_premium", lambda *a, **k: True, raising=False)
    tid = owner.post("/app/api/chats/talk").json()["id"]
    assert svc.store.current_chat() == tid
    owner.post("/app/api/chats/main")
    svc.store.add_message("user", "Hallo YPA", tid)
    r = owner.get("/app/api/chats").json()
    assert any(c["id"] == tid and c["talk"] for c in r["chats"])

    async def speak(text, voice="Kore"):
        if "kaputt" in text:
            raise RuntimeError("x")
        return b"\x00\x01" * 50
    svc.llm.speak = speak
    key = premium._speak_key(svc)
    assert owner.post("/app/api/speak", json={"text": "Erster Satz.", "part": 1}).status_code == 200
    assert owner.post("/app/api/speak", json={"text": "Der Rest kommt hier.", "part": 2}).status_code == 200
    assert owner.post("/app/api/speak", json={"text": "kaputt", "part": 1}).status_code == 502
    assert svc.store.get(key) == 1                                      # Stück 2 und Fehler zählen nicht


def test_talk_parts():
    from app.webapp import talk_parts
    assert talk_parts("Kurz und gut.") == ["Kurz und gut."]
    long = "Morgen wird es sonnig und warm. " + "Am Nachmittag ziehen ein paar Wolken auf, abends bleibt es trocken und mild."
    p = talk_parts(long)
    assert p[0] == "Morgen wird es sonnig und warm." and p[1].startswith("Am Nachmittag")


def test_gemini_tts_fails_fast_without_busy(svc):
    import asyncio

    import httpx

    from app import load
    from app.llm import Gemini
    from app.tools import ToolRunner
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503, json={"error": {"message": "overloaded"}})
    load._ai_busy_at = 0.0
    g = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        asyncio.run(g.speak("Hallo", "Kore"))
        raise AssertionError("sollte fehlschlagen")
    except RuntimeError:
        pass
    assert len(calls) == 1 and not load.busy()      # kein Warten, kein „Server ausgelastet“


def test_talk_reply_brings_audio(svc, settings, monkeypatch):
    from tests.test_tenants import _owner
    owner, _ = _owner(svc, settings)
    tid = owner.post("/app/api/chats/talk").json()["id"]

    async def speak(text, voice="Kore"):
        return b"\x00\x01" * 50
    svc.llm.speak = speak

    async def app_message(*a, **k):
        svc.store.add_message("model", "Klar, mache ich.")
        return {"reply": "Klar, mache ich.", "buttons": []}
    from app import main
    monkeypatch.setattr(main.Assistant, "app_message", app_message)
    r = owner.post("/app/api/chat", data={"text": "Mach das", "chat": str(tid)}).json()
    assert r["parts"] == ["Klar, mache ich."] and r.get("audio") and svc.store.unread().get(tid) is None
    r = owner.post("/app/api/chat", data={"text": "Mach das"}).json()     # normaler Chat: keine Stimme
    assert "audio" not in r


def test_load_reasons_and_quiet_kinds(monkeypatch):
    """Admin sieht, warum „ausgelastet“ galt; Fehler beim Abschreiben lösen keinen Hinweis aus."""
    from app import load
    monkeypatch.setattr(load, "cpu_ratio", lambda: 0.1)
    load.EVENTS.clear()
    load._ai_busy_at = 0.0
    load.mark_ai_busy("Google 429, Abschreiben", busy=False)
    assert load.level() == "ok" and load.report()["events"][0]["text"].endswith("ohne Hinweis")
    load.mark_ai_busy("Google 429, Chat")
    load.mark_ai_busy("Google 429, Chat")
    r = load.report()
    assert r["level"] == "busy" and "Chat" in r["now"][0] and r["events"][0]["n"] == 2 and r["window"] == 60
    load._ai_busy_at = 0.0
    monkeypatch.setattr(load, "cpu_ratio", lambda: 1.8)
    assert load.level() == "busy" and load.report()["events"][0]["text"] == "Prozessor voll"
    load.EVENTS.clear()


async def test_transcribe_429_does_not_mark_busy(svc, monkeypatch):
    import httpx
    from app import load
    monkeypatch.setattr(load, "cpu_ratio", lambda: 0.1)
    from app.llm import Gemini
    from app.tools import ToolRunner
    load._ai_busy_at = 0.0
    g = Gemini("k", "gemini-x", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(
        lambda req: httpx.Response(429, json={}))))
    g.fallbacks = ()
    try:
        await g.transcribe(b"x" * 100)
    except RuntimeError:
        pass
    assert not load.busy() and "Abschreiben" in load.report()["events"][0]["text"]
    load.EVENTS.clear()
