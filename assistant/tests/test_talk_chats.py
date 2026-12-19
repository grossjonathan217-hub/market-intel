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
