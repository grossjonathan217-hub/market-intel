import base64
import json
import re

import httpx

from tests.test_assistant import _tg_svc


def _client(svc, settings):
    from fastapi.testclient import TestClient
    from app.main import create_app
    sent = []

    def handler(req):
        body = json.loads(req.content)
        sent.append(body)
        return httpx.Response(200, json={"ok": True, "result": {}})

    _tg_svc(svc, settings, handler)
    svc.store.set("telegram_owner_chat_id", 555)
    return TestClient(create_app(svc, start_scheduler=False), base_url="https://testserver"), sent


def test_app_login_and_api(svc, settings):
    client, sent = _client(svc, settings)
    assert client.get("/app/").status_code == 200
    assert client.get("/app/manifest.webmanifest").status_code == 200
    assert client.get("/app/api/today").status_code == 401

    assert client.post("/app/api/login/code").status_code == 200
    code = re.search(r"\*(\d{6})\*", sent[-1]["text"]).group(1)
    assert client.post("/app/api/login/code").status_code == 429  # Ratenlimit
    assert client.post("/app/api/login", json={"code": "000000" if code != "000000" else "111111"}).status_code == 400
    r = client.post("/app/api/login", json={"code": code})
    assert r.status_code == 200 and "asid" in r.cookies
    # Code ist danach verbraucht
    assert client.post("/app/api/login", json={"code": code}).status_code == 400

    assert client.get("/app/api/me").status_code == 200
    assert client.get("/app/api/today").status_code == 200
    setup = client.get("/app/api/setup").json()
    assert "links" in json.dumps(setup) or setup
    svc.store.add_message("user", "hallo app")
    msgs = client.get("/app/api/messages").json()["messages"]
    assert msgs[-1]["text"] == "hallo app"

    svc.store.add_message("model", "hallo zurück")
    hist = client.get("/app/api/history").json()["days"]
    assert hist and hist[0]["preview"] == "hallo app" and hist[0]["count"] >= 2
    day = client.get(f"/app/api/history/{hist[0]['first_id']}/{hist[0]['last_id']}").json()["messages"]
    assert [m["text"] for m in day][-2:] == ["hallo app", "hallo zurück"]
    assert client.get("/app/ypa-180.png").status_code == 200
    # Verlauf löschen blendet nur aus – der Assistent behält die Nachrichten
    assert client.post("/app/api/history/delete", json={"all": True}).json()["ok"]
    assert client.get("/app/api/history").json()["days"] == []
    assert client.get("/app/api/messages").json()["messages"] == []
    assert [m["text"] for m in svc.store.history(5)][-1] == "hallo zurück"
    svc.store.add_message("user", "neu")
    assert [m["text"] for m in client.get("/app/api/messages").json()["messages"]] == ["neu"]

    acc = client.get("/app/api/account").json()
    assert acc["name"] and acc["sessions"][0]["current"] and acc["stats"]["messages"] >= 2
    assert client.post("/app/api/account", json={"name": "Jonas"}).json()["name"] == "Jonas"
    assert client.get("/app/api/account").json()["name"] == "Jonas"
    import io as _io
    from PIL import Image
    buf = _io.BytesIO(); Image.new("RGB", (400, 300), "red").save(buf, "PNG")
    assert client.post("/app/api/account/avatar", files={"file": ("a.png", buf.getvalue(), "image/png")}).json()["ok"]
    assert client.get("/app/api/account/avatar").status_code == 200

    # E-Mail + Passwort
    assert client.post("/app/api/account/password", json={"new": "geheim123"}).status_code == 400  # erst E-Mail
    assert client.post("/app/api/account/email", json={"email": "kein-mail"}).status_code == 400
    assert client.post("/app/api/account/email", json={"email": "ich@example.org"}).json()["ok"]
    assert client.post("/app/api/account/password", json={"new": "kurz"}).status_code == 400
    assert client.post("/app/api/account/password", json={"new": "geheim123"}).json()["ok"]
    assert client.post("/app/api/account/password", json={"current": "falsch1", "new": "neu12345"}).status_code == 400
    acc = client.get("/app/api/account").json()
    assert acc["email"] == "ich@example.org" and acc["has_password"]

    client.post("/app/api/logout")
    client.cookies.clear()
    assert client.get("/app/api/me").status_code == 401
    assert client.post("/app/api/login/password", json={"email": "ich@example.org", "password": "x"}).status_code == 400
    r = client.post("/app/api/login/password", json={"email": "ICH@example.org", "password": "geheim123"})
    assert r.status_code == 403 and "Als Admin anmelden" in r.json()["detail"]   # Admin nur per Telegram-Code
    assert client.get("/app/api/me").status_code == 401


def test_webpush_encrypt_roundtrip():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    from app import webpush
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    body = webpush.encrypt(b"hallo", b64(pub), b64(b"0123456789abcdef"))
    assert isinstance(body, bytes) and len(body) > 86


async def test_important_mails(svc):
    from app import webapp

    class FakeMail:
        configured = True

        async def unread(self, limit=10):
            return [{"uid": "1", "from": "Frau Müller <lehrer@schule.de>", "subject": "Abgabe Referat", "text": "bis Freitag"},
                    {"uid": "2", "from": "Shop <news@shop.de>", "subject": "50% Rabatt", "text": "nur heute"}]

    class FakeLLM:
        calls = 0

        async def json_task(self, instruction, material):
            FakeLLM.calls += 1
            return '[{"uid": "1", "wichtig": true, "kurz": "Referat bis Freitag abgeben"}, {"uid": "2", "wichtig": false}]'

    svc.gmail, svc.llm = FakeMail(), FakeLLM()
    assert webapp.important_mails(svc)["pending"]
    await webapp._mail_tasks[svc.settings.data_dir]
    res = webapp.important_mails(svc)
    assert res["list"] == [{"uid": "1", "from": "Frau Müller", "subject": "Abgabe Referat",
                            "kurz": "Referat bis Freitag abgeben"}]
    await webapp.refresh_mails(svc)  # schon sortierte Mails nicht nochmal an die KI
    assert FakeLLM.calls == 1


def test_todos_daily_list(svc, settings):
    from datetime import timedelta
    from app import webapp
    today = svc.now().date()
    a = svc.store.add_todo("alt offen", due=(today - timedelta(days=3)).isoformat())
    b = svc.store.add_todo("heute erledigt")
    c = svc.store.add_todo("später", due=(today + timedelta(days=5)).isoformat())
    d = svc.store.add_todo("letzte Woche erledigt")
    svc.store.complete_todo(b)
    svc.store.complete_todo(d)
    svc.store.execute("UPDATE todos SET done_at = ? WHERE id = ?",
                      ((svc.now() - timedelta(days=6)).astimezone().isoformat(), d))
    data = webapp.todos_data(svc)
    assert [(t["text"], t["done"]) for t in data["today"]] == [("alt offen", False), ("heute erledigt", True)]
    assert [t["text"] for t in data["later"]] == ["später"]
    assert data["history"][0]["items"][0]["text"] == "letzte Woche erledigt"
    assert c and a


def test_service_logo(svc, settings, monkeypatch):
    import os

    from app import webapp
    d = os.path.join(svc.settings.data_dir, "logos")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "untis.png"), "wb") as f:
        f.write(b"\x89PNG fake")
    c, _ = _client(svc, settings)
    r = c.get("/app/logo/untis.png")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert c.get("/app/logo/unbekannt.png").status_code == 404
    webapp._logo_fail["govee"] = svc.now().timestamp()  # kein Netz im Test: Fehlschlag gemerkt → 404
    assert c.get("/app/logo/govee.png").status_code == 404


def test_today_is_cached_and_refreshable(svc, settings):
    import asyncio
    from datetime import timedelta
    from app import webapp
    calls = []
    orig = svc.calendar.list_events

    async def counting(start, end):
        calls.append(1)
        return await orig(start, end)
    svc.calendar.list_events = counting
    now = svc.now()
    asyncio.run(svc.calendar.add_event("Zahnarzt", now + timedelta(hours=2)))

    d1 = asyncio.run(webapp.today_data(svc))
    d2 = asyncio.run(webapp.today_data(svc))
    assert len(calls) == 1                                  # zweites Öffnen kommt aus dem Zwischenspeicher
    assert d1["days"] == d2["days"]
    asyncio.run(webapp.today_data(svc, fresh=True))         # nach unten ziehen → frisch
    assert len(calls) == 2
    webapp.calendar_changed(svc)                            # Assistent hat etwas eingetragen → frisch
    asyncio.run(webapp.today_data(svc))
    assert len(calls) == 3


def test_app_names(svc, settings):
    client, _ = _client(svc, settings)
    assert client.get("/app/manifest.webmanifest").json()["short_name"] == "Assistent"
    m = client.get("/app/manifest.webmanifest?admin=1").json()   # alte Admin-App: jetzt dieselbe App
    assert m["short_name"] == "Assistent" and m["start_url"] == "/app/?admin=1"
    page = client.get("/app/installieren?admin=1").text
    assert 'content="Assistent"' in page and "?admin=1" not in page and "Als Admin anmelden" in page
    page = client.get("/app/installieren?code=ABCD-EFGH").text
    assert 'content="Assistent"' in page and "ABCD-EFGH" in page
