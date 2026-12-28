"""Gesprächsmodus in Echtzeit: nur Premium, Antworten landen im Gesprächs-Chat (Google nachgebaut)."""
import json
from contextlib import asynccontextmanager

import pytest
from starlette.websockets import WebSocketDisconnect

from app import talklive
from tests.test_tenants import _guest, _owner


def _ck(c):  # Anmelde-Cookie ist „secure“ – der Test-WebSocket läuft ohne TLS, also von Hand mitgeben
    return {"cookie": "asid=" + c.cookies.get("asid")}


class FakeGoogle:
    def __init__(self, sent):
        self.sent = sent
        self.msgs = [{"setupComplete": {}},
                     {"serverContent": {"inputTranscription": {"text": "Wie geht's?"}}},
                     {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": "AAAA"}}]}}},
                     {"serverContent": {"outputTranscription": {"text": "Mir geht's gut!"}}},
                     {"serverContent": {"turnComplete": True}}]

    async def send(self, m):
        self.sent.append(json.loads(m))

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.msgs:
            raise StopAsyncIteration
        return json.dumps(self.msgs.pop(0))


def test_live_talk(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = []

    @asynccontextmanager
    async def connect(url, **k):
        yield FakeGoogle(sent)

    async def model(_svc):
        return "live-test"
    real = talklive.bridge
    monkeypatch.setattr(talklive, "find_model", model)
    monkeypatch.setattr(talklive, "bridge", lambda ws, s, c, key, **kw: real(ws, s, c, key, connect=connect, **kw))
    import app.aikey
    monkeypatch.setattr(app.aikey, "current", lambda k: "testkey")
    tid = owner.post("/app/api/chats/talk").json()["id"]
    got = []
    with owner.websocket_connect(f"/app/api/talk/live?chat={tid}", headers=_ck(owner)) as ws:
        while True:
            try:
                m = json.loads(ws.receive_text())
            except WebSocketDisconnect:
                break
            got.append(m)
            if "error" in m:
                break
    assert got[0]["ready"] and {"audio": "AAAA"} in got and {"turn": 1} in got
    assert sent[0]["setup"]["tools"] and "Sprachgespräch" in sent[0]["setup"]["systemInstruction"]["parts"][0]["text"]
    rows = svc.store.query("SELECT role, text FROM messages WHERE chat = ? ORDER BY id", (tid,))
    assert [(r["role"], r["text"]) for r in rows] == [("user", "🎤 Wie geht's?"), ("model", "Mir geht's gut!")]


def test_live_talk_premium_only(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "l@example.org", "Lena")
    tid = g.post("/app/api/chats/talk").json()["id"]
    with g.websocket_connect(f"/app/api/talk/live?chat={tid}", headers=_ck(g)) as ws:
        m = json.loads(ws.receive_text())
    assert "Premium" in m["error"]
    with pytest.raises(WebSocketDisconnect):
        with owner.websocket_connect("/app/api/talk/live?chat=1", headers={**_ck(owner), "origin": "https://evil.example"}) as ws:
            ws.receive_text()


def test_loud_detects_voice():
    import array
    import base64
    quiet = base64.b64encode(array.array("h", [10] * 320).tobytes()).decode()
    loud = base64.b64encode(array.array("h", [3000, -3000] * 160).tobytes()).decode()
    assert not talklive._loud(quiet) and talklive._loud(loud)


def test_live_internet_tool(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = []
    fg = FakeGoogle(sent)
    fg.msgs.insert(1, {"toolCall": {"functionCalls": [{"id": "x1", "name": "internet", "args": {"frage": "Wer hat gestern gewonnen?"}}]}})

    @asynccontextmanager
    async def connect(url, **k):
        yield fg

    async def model(_svc):
        return "live-test"

    async def search(q):
        return {"answer": "Bayern hat 2:1 gewonnen."}
    real = talklive.bridge
    monkeypatch.setattr(talklive, "find_model", model)
    monkeypatch.setattr(talklive, "bridge", lambda ws, s, c, key, **kw: real(ws, s, c, key, connect=connect, **kw))
    import app.aikey
    monkeypatch.setattr(app.aikey, "current", lambda k: "testkey")
    monkeypatch.setattr(svc.llm, "search", search)
    svc.store.add_todo("Mathe-Hausaufgabe S. 12")
    tid = owner.post("/app/api/chats/talk").json()["id"]
    with owner.websocket_connect(f"/app/api/talk/live?chat={tid}", headers=_ck(owner)) as ws:
        while True:
            try:
                m = json.loads(ws.receive_text())
            except WebSocketDisconnect:
                break
            if "error" in m or m.get("turn"):
                break
    assert {"google_search": {}} in sent[0]["setup"]["tools"]  # Google-Suche direkt im Gespräch
    resp = [m for m in sent if "toolResponse" in m]
    assert resp and "Bayern" in json.dumps(resp[0])
    prompt = sent[0]["setup"]["systemInstruction"]["parts"][0]["text"]
    assert "internet" in prompt and "Mathe-Hausaufgabe" in prompt


def test_live_talk_binary_audio(svc, settings, monkeypatch):
    """Neue App (?bin=1): Ton kommt als Bytes statt base64-Text (weniger Daten, weniger Arbeit)."""
    owner, _ = _owner(svc, settings)

    @asynccontextmanager
    async def connect(url, **k):
        yield FakeGoogle([])

    async def model(_svc):
        return "live-test"
    real = talklive.bridge
    monkeypatch.setattr(talklive, "find_model", model)
    monkeypatch.setattr(talklive, "bridge", lambda ws, s, c, key, **kw: real(ws, s, c, key, connect=connect, **kw))
    import app.aikey
    monkeypatch.setattr(app.aikey, "current", lambda k: "testkey")
    tid = owner.post("/app/api/chats/talk").json()["id"]
    texts, blobs = [], []
    with owner.websocket_connect(f"/app/api/talk/live?chat={tid}&bin=1", headers=_ck(owner)) as ws:
        ws.send_bytes(b"\x00\x01" * 640)
        while True:
            try:
                m = ws.receive()
            except WebSocketDisconnect:
                break
            if m.get("type") == "websocket.close":
                break
            if m.get("bytes"):
                blobs.append(m["bytes"])
            elif m.get("text"):
                texts.append(json.loads(m["text"]))
                if texts[-1].get("turn"):
                    break
    assert blobs == [b"\x00\x00\x00"] and not any("audio" in t for t in texts)


def test_loud_accepts_bytes_and_base64():
    import base64
    import struct
    loud = struct.pack("<4h", 5000, -5000, 5000, -5000) * 20
    assert talklive._loud(loud) and talklive._loud(base64.b64encode(loud).decode())
    assert not talklive._loud(b"\x00\x00" * 80) and not talklive._loud(b"\x01")


def test_live_falls_back_to_own_search(svc, settings, monkeypatch):
    """Nimmt Google die Suche im Gespräch nicht an (Verbindung zu vor „bereit“), geht es mit eigener Suche weiter."""
    owner, _ = _owner(svc, settings)
    sent, conns = [], []

    @asynccontextmanager
    async def connect(url, **k):
        fg = FakeGoogle(sent)
        if not conns:
            fg.msgs = []  # erste Verbindung: sofort zu
        conns.append(fg)
        yield fg

    async def model(_svc):
        return "live-test"
    real = talklive.bridge
    monkeypatch.setattr(talklive, "find_model", model)
    monkeypatch.setattr(talklive, "bridge", lambda ws, s, c, key, **kw: real(ws, s, c, key, connect=connect, **kw))
    import app.aikey
    monkeypatch.setattr(app.aikey, "current", lambda k: "testkey")
    tid = owner.post("/app/api/chats/talk").json()["id"]
    got = []
    with owner.websocket_connect(f"/app/api/talk/live?chat={tid}", headers=_ck(owner)) as ws:
        while True:
            try:
                m = json.loads(ws.receive_text())
            except WebSocketDisconnect:
                break
            got.append(m)
            if "error" in m or m.get("turn"):
                break
    setups = [m["setup"] for m in sent if "setup" in m]
    assert {"google_search": {}} in setups[0]["tools"]
    names = [f["name"] for f in setups[1]["tools"][0]["functionDeclarations"]]
    assert "internet" in names and "ypa" in names and got[0]["ready"]
