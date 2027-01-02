"""Mehrere Nutzer: jeder hat einen eigenen Tresor – nichts darf zwischen Konten sichtbar sein."""
import os
import re

from fastapi.testclient import TestClient

from tests.test_webapp import _client

PW = "geheim123"


def _owner(svc, settings):
    client, sent = _client(svc, settings)
    client.post("/app/api/login/code")
    code = re.search(r"\*(\d{6})\*", sent[-1]["text"]).group(1)
    assert client.post("/app/api/login", json={"code": code}).status_code == 200
    return client, sent


def _guest(app, invite, email="gast@example.org", name="Gast", mails=None):
    g = TestClient(app, base_url="https://testserver")
    body = {"name": name, "email": email, "password": PW, "invite": invite, "accept": True, "birth": "1990-05-01"}
    r = g.post("/app/api/register", json=body)
    if r.status_code == 412 and mails:  # Mail-Versand eingerichtet: Code aus der letzten Mail eingeben
        import re
        r = g.post("/app/api/register", json={**body, "code": re.search(r"\b(\d{6})\b", mails[-1].get_content())[1]})
    assert r.status_code == 200, r.text
    return g


def test_register_needs_valid_invite(svc, settings):
    owner, _ = _owner(svc, settings)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "X", "email": "x@example.org", "password": PW, "accept": True, "birth": "1990-05-01"}
    assert g.post("/app/api/register", json={**body, "invite": "AAAA-BBBB"}).status_code == 400
    code = owner.post("/app/api/invite").json()["code"]
    assert g.post("/app/api/register", json={**body, "invite": code, "password": "kurz"}).status_code == 400
    assert g.post("/app/api/register", json={**body, "invite": code}).status_code == 200
    # Code ist verbraucht, E-Mail ist vergeben
    g2 = TestClient(owner.app, base_url="https://testserver")
    assert g2.post("/app/api/register", json={**body, "email": "y@example.org", "invite": code}).status_code == 400
    code2 = owner.post("/app/api/invite").json()["code"]
    assert g2.post("/app/api/register", json={**body, "invite": code2}).status_code == 400


def test_data_is_isolated(svc, settings):
    owner, sent = _owner(svc, settings)
    svc.store.add_message("user", "GEHEIM vom Besitzer")
    svc.store.add_todo("Besitzer-To-do")
    svc.store.add_memory("Besitzer mag Lasagne")
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"])

    me = g.get("/app/api/me").json()
    assert me["guest"] is True and me["name"] == "Gast"
    texts = [m["text"] for m in g.get("/app/api/messages").json()["messages"]]
    assert texts and not any("GEHEIM" in t for t in texts)          # nur die eigene Begrüßung
    assert "Besitzer-To-do" not in str(g.get("/app/api/todos").json())
    assert g.get("/app/api/account").json()["services"] == []         # keine Dienste des Besitzers
    assert g.get("/app/api/setup").json()["links"] == {}             # keine geheimen Kurzbefehl-Links
    assert g.get("/app/api/account").json()["stats"]["memories"] == 0

    # Gast legt etwas an → landet nur in seinem Tresor
    assert g.post("/app/api/action", json={"action": "todo_add", "arg": "Gast-To-do"}).json()["ok"]
    assert "Gast-To-do" in str(g.get("/app/api/todos").json())
    assert "Gast-To-do" not in str(owner.get("/app/api/todos").json())
    assert not [t for t in svc.store.open_todos() if t["text"] == "Gast-To-do"]

    # Funktionen des Besitzers sind für Gäste gesperrt
    assert g.post("/app/api/action", json={"action": "lights_toggle", "arg": "an"}).status_code == 403
    assert g.post("/app/api/invite").status_code == 403
    assert g.get("/app/api/lights").json()["configured"] is False
    # Hinweise an den Gast gehen NICHT an den Telegram-Chat des Besitzers
    assert not any("Gast" in (m.get("text") or "") for m in sent)

    # Dateien: ein Gast kann keine Datei des Besitzers öffnen
    from app.webapp import save_file
    url = save_file(svc, b"privat", "geheim.txt")
    assert owner.get(url).status_code == 200
    assert g.get(url).status_code == 404


def test_guest_tools_limited(svc, settings):
    owner, _ = _owner(svc, settings)
    _guest(owner.app, owner.post("/app/api/invite").json()["code"])
    tenants = svc.tenants
    gsvc, _ = tenants.open(tenants.guest_folders()[0])
    names = {d["name"] for d in gsvc.llm.tools.declarations}
    assert "run_python" not in names and "get_emails" not in names and "add_todo" in names
    assert gsvc.settings.focus_token == "" and gsvc.settings.gmail_app_password == ""
    assert gsvc.store is not svc.store and gsvc.settings.data_dir != svc.settings.data_dir


def test_password_login_and_delete(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], email="Lea@Example.org", name="Lea")
    folder = svc.tenants.guest_folders()[0]
    assert os.path.isdir(svc.tenants.path(folder))
    g.post("/app/api/logout")
    assert g.get("/app/api/me").status_code == 401
    assert g.post("/app/api/login/password", json={"email": "lea@example.org", "password": "falsch123"}).status_code == 400
    assert g.post("/app/api/login/password", json={"email": "lea@example.org", "password": PW}).status_code == 200
    assert g.get("/app/api/me").json()["name"] == "Lea"
    export = g.get("/app/api/account/export").json()
    assert export["konto"]["name"] == "Lea" and "messages" in export["daten"]
    # Besitzer-Konto lässt sich hier nicht löschen, Gast schon (nur mit Passwort)
    assert owner.post("/app/api/account/delete", json={"password": PW}).status_code == 400
    assert g.post("/app/api/account/delete", json={"password": "falsch123"}).status_code == 400
    assert g.post("/app/api/account/delete", json={"password": PW}).status_code == 200
    assert not os.path.isdir(svc.tenants.path(folder))
    assert g.get("/app/api/me").status_code == 401
    assert owner.get("/app/api/me").status_code == 200


def test_guests_cannot_see_each_other(svc, settings):
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Anna")
    b = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Ben")
    assert a.post("/app/api/action", json={"action": "todo_add", "arg": "Annas Geheimnis"}).json()["ok"]
    assert "Annas Geheimnis" not in str(b.get("/app/api/todos").json())
    assert "Annas Geheimnis" not in str(b.get("/app/api/account/export").json())
    assert "Annas Geheimnis" in str(a.get("/app/api/account/export").json())
    # Gäste kommen nicht ins Admin-Fach
    for g in (a, b):
        assert g.get("/app/api/admin").status_code == 403
        assert g.post("/app/api/admin/broadcast", json={"text": "x"}).status_code == 403
        assert g.post("/app/api/admin/remove", json={"id": 1}).status_code == 403
        assert g.post("/app/api/invite").status_code == 403


def test_admin_overview_broadcast_remove(svc, settings):
    owner, _ = _owner(svc, settings)
    code = owner.post("/app/api/invite", json={"note": "Max"}).json()
    assert "/app/installieren?code=" in code["link"]
    g = _guest(owner.app, code["code"], "max@example.org", "Max")
    g.post("/app/api/action", json={"action": "todo_add", "arg": "Max privat"})
    adm = owner.get("/app/api/admin").json()
    assert adm["count"] == 1 and adm["users"][0]["name"] == "Max"
    assert "Max" in adm["users"][0]["via"]
    assert "Max privat" not in str(adm)                       # nur Verwaltungsdaten, keine Inhalte
    assert set(adm["links"]) == {"user"}                      # nur noch ein Link für alle

    r = owner.post("/app/api/admin/broadcast", json={"text": "Update heute Abend"}).json()
    assert r["sent"] == 1
    assert any("Update heute Abend" in m["text"] for m in g.get("/app/api/messages").json()["messages"])
    assert not any("Update heute Abend" in m["text"] for m in owner.get("/app/api/messages").json()["messages"])

    page = owner.get("/app/installieren?code=" + code["code"]).text
    assert code["code"] in page and "/datenschutz" in page
    assert "<script" not in owner.get("/app/installieren?code=<script>").text

    uid = adm["users"][0]["id"]
    assert owner.post("/app/api/admin/remove", json={"id": uid}).json()["ok"]
    assert g.get("/app/api/me").status_code == 401
    assert owner.get("/app/api/admin").json()["count"] == 0


def test_guest_unlocks_own_features(svc, settings, monkeypatch):
    from app import webapp
    from app.tenants import guest_denied
    settings.public_base_url = "https://ypa.example"
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Anna")
    b = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Ben")
    tenants = svc.tenants
    a_uid = a.get("/app/api/me").json()["user_id"]
    asvc, _ = tenants.get(a_uid)
    # Kurzbefehl-Funktionen sind von Anfang an bereit, Wetter erst mit Wohnort
    assert "set_alarm" not in guest_denied(asvc) and "find_connections" not in guest_denied(asvc)
    assert "get_weather" in guest_denied(asvc)
    st = a.get("/app/api/setup").json()
    url = st["links"]["wecker"]["url"]
    tok = url.split("token=")[1]
    assert tok != settings.focus_token and st["features"]["wecker"]["on"]
    r = a.get("/api/alarm", params={"token": tok})
    assert r.status_code == 200 and (r.text == "aus" or ":" in r.text)
    # Der Gast-Link öffnet nichts vom Besitzer und keine anderen Funktionen
    for path in ("/api/arrived", "/api/left", "/api/focus", "/api/focus/times", "/anruf"):
        assert a.get(path, params={"token": tok}).status_code == 403, path
    assert a.get("/api/screen", params={"token": tok, "app": "TikTok"}).status_code == 200
    assert a.post("/app/api/features", json={"key": "screen", "on": False}).json()["ok"]
    assert a.get("/api/screen", params={"token": tok, "app": "TikTok"}).status_code == 403  # ausgeschaltet
    assert "set_screen_limit" in guest_denied(tenants.get(a_uid)[0])
    assert tok not in str(b.get("/app/api/setup").json())                                    # Ben hat seinen eigenen

    # Wohnort (Prüfung über die Wetter-Geocodierung)
    async def fake_locate(self, city=None):
        return {"lat": 50.9, "lon": 6.9, "name": "Köln"}
    monkeypatch.setattr(webapp.Weather, "locate", fake_locate)
    assert a.post("/app/api/features", json={"key": "wetter", "on": True, "city": "koeln"}).json()["ok"]
    assert tenants.get(a_uid)[0].settings.home_city == "Köln"

    # Falsche Zugangsdaten werden NICHT gespeichert, richtige nur verschlüsselt
    async def bad(self, limit=10):
        raise RuntimeError("login failed")
    monkeypatch.setattr(webapp.Gmail, "unread", bad)
    r = a.post("/app/api/features", json={"key": "email", "on": True, "user": "a@gmail.com", "password": "abcd efgh"})
    assert r.status_code == 400 and "email" not in tenants.get(a_uid)[0].store.get("features")

    async def good(self, limit=10):
        return []
    monkeypatch.setattr(webapp.Gmail, "unread", good)
    assert a.post("/app/api/features", json={"key": "email", "on": True, "user": "a@gmail.com",
                                             "password": "abcd efgh ijkl mnop"}).json()["ok"]
    asvc, _ = tenants.get(a_uid)
    stored = asvc.store.get("features")["email"]
    assert "abcdefghijklmnop" not in str(stored) and asvc.gmail.password == "abcdefghijklmnop"
    assert "password" not in a.get("/app/api/setup").json()["features"]["email"]
    assert not tenants.get(b.get("/app/api/me").json()["user_id"])[0].gmail.configured

    # Ausschalten löscht Zugangsdaten und den Link
    assert a.post("/app/api/features", json={"key": "email", "on": False}).json()["ok"]
    assert not tenants.get(a_uid)[0].gmail.configured
    assert a.post("/app/api/features", json={"key": "wecker", "on": False}).json()["ok"]
    assert a.get("/api/alarm", params={"token": tok}).status_code == 403
    assert a.post("/app/api/features", json={"key": "screen", "on": False}).json()["ok"]
    assert a.get("/app/api/setup").json()["links"] == {}                   # alle aus → Link gelöscht

    # Besitzer kann hier nichts „freischalten“
    assert owner.post("/app/api/features", json={"key": "wecker", "on": True}).status_code == 400


def test_limit_errors_and_onboarding(svc, settings, monkeypatch):
    from app import errors, onboarding
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Anna")
    me = a.get("/app/api/me").json()
    assert me["limit"]["limit"] == 150 and owner.get("/app/api/me").json()["limit"] == {"used": 0, "limit": 0, "unlimited": True}

    # Admin stellt das Limit ein; Gast bekommt Hinweise und wird beim Limit gestoppt
    assert owner.post("/app/api/admin/settings", json={"limit": 5}).status_code == 400
    assert owner.post("/app/api/admin/settings", json={"limit": 12}).json()["ok"]
    assert a.post("/app/api/admin/settings", json={"limit": 999}).status_code == 403
    tenants = svc.tenants
    gsvc, _ = tenants.get(me["user_id"])
    gsvc.store.set("daily_msgs", {gsvc.now().date().isoformat(): 12})
    r = a.post("/app/api/chat", data={"text": "Hallo"}).json()
    assert "alle 12 Nachrichten" in r["reply"] and r["limit"]["left"] == 0
    gsvc.store.set("daily_msgs", {gsvc.now().date().isoformat(): 6})
    assert "Noch 6 von 12" in tenants.limit_notice(gsvc) and tenants.limit_notice(gsvc) == ""
    # Admin hat kein Limit, sieht aber, wie viele Nachrichten er heute geschrieben hat (KI-Antwort nachgespielt)
    async def fake_chat(self, *a, **k):
        self.calls += 1
        return "Hallo!"
    monkeypatch.setattr(type(svc.llm), "chat", fake_chat)
    lim = owner.post("/app/api/chat", data={"text": "Hallo"}).json().get("limit")
    assert lim["unlimited"] and lim["used"] == 1 and owner.get("/app/api/me").json()["limit"]["used"] == 1

    # Fehler eines Nutzers erscheinen beim Admin mit seinem Namen
    tok = errors.CURRENT_USER.set(me["user_id"])
    try:
        errors.record(svc, "test", RuntimeError("kaputt"))
    finally:
        errors.CURRENT_USER.reset(tok)
    errs = owner.get("/app/api/admin/errors").json()["errors"]
    assert any(e["users"] == ["Anna"] for e in errs)
    assert owner.get("/app/api/admin").json()["users"][0]["errors"] >= 1
    assert a.get("/app/api/admin/errors").status_code == 403

    # Automatische Einrichtung: Standort → Ort + Haltestelle, Schulsuche
    async def city(lat, lon):
        return "Köln"

    async def stop(base, lat, lon):
        return "Köln, Neumarkt"

    async def schools(q):
        return [{"name": "Gymnasium Musterstadt", "address": "", "server": "nessa.webuntis.com", "school": "gym-m"}]
    monkeypatch.setattr(onboarding, "reverse_city", city)
    monkeypatch.setattr(onboarding, "nearby_stop", stop)
    monkeypatch.setattr(onboarding, "untis_schools", schools)
    assert a.post("/app/api/features/locate", json={"lat": 50.93, "lon": 6.95}).json() == {
        "city": "Köln", "stop": "Köln, Neumarkt"}
    assert a.post("/app/api/features/locate", json={"lat": "x"}).status_code == 400
    assert a.get("/app/api/features/schools", params={"q": "Muster"}).json()["schools"][0]["server"] == "nessa.webuntis.com"

    # Kurzbefehl-Vorlagen (nur iCloud-Links) kommen beim Nutzer an
    assert owner.post("/app/api/admin/settings", json={"templates": {"wecker": "https://evil.example/x"}}).status_code == 400
    link = "https://www.icloud.com/shortcuts/" + "a" * 32
    assert owner.post("/app/api/admin/settings", json={"templates": {"wecker": link}}).json()["ok"]
    assert a.get("/app/api/setup").json()["templates"]["wecker"] == link



def test_overload_warns_and_loses_nothing(svc, settings, monkeypatch):
    import asyncio

    from app import load, main
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Anna")
    gsvc, gasst = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    assert gsvc.llm.pro_model == settings.gemini_model                    # Nutzer: immer das sparsame Modell
    assert svc.llm is None or svc.llm.pro_model == settings.gemini_pro_model

    # Warnung: Header an jeder App-Antwort
    monkeypatch.setattr(load, "cpu_ratio", lambda: 2.0)
    assert g.get("/app/api/me").headers["X-YPA-Load"] == "busy"
    monkeypatch.setattr(load, "cpu_ratio", lambda: 0.0)
    monkeypatch.setattr(load, "_ai_busy_at", 0.0)
    assert g.get("/app/api/me").headers["X-YPA-Load"] == "ok"

    # Nutzer-Plätze belegt → Nachricht wird angenommen und später beantwortet, nicht verworfen
    started = []

    async def fake_app_message(text, data, mime, name, voice, context="", force=False):
        started.append(text)
        return {"reply": "ok", "buttons": []}
    monkeypatch.setattr(gasst, "app_message", fake_app_message)
    monkeypatch.setattr(load, "WAIT_INLINE", 0.05)
    monkeypatch.setattr(load, "gate", load.GuestGate(slots=0))
    r = g.post("/app/api/chat", data={"text": "Bist du da?"}).json()
    assert r["queued"] and "gespeichert" in r["notice"] and r["reply"] == ""

    # Warteschlange voll (auch beim Besitzer): im Hintergrund beantworten statt „nochmal schicken“
    asst = main.Assistant(svc)
    asst.waiting = main.MAX_QUEUE
    done = []

    async def run():
        async def handle(text, attachments=None):
            done.append(text)
            return "Antwort"
        asst.handle = handle
        res = await asst.app_message("Hallo", None, None, None, False)
        assert res["queued"]
        asst.waiting = 0
        for _ in range(50):
            if done:
                break
            await asyncio.sleep(0.01)
    asyncio.run(run())
    assert done == ["Hallo"]
    assert any(m["text"] == "Hallo" for m in svc.store.history(10))


def test_guest_gate():
    import asyncio

    from app.load import GuestGate

    async def run():
        gate = GuestGate(slots=1)
        assert await gate.acquire(0.1)
        assert not await gate.acquire(0.05)   # voll
        gate.release()
        assert await gate.acquire(0.1)
        gate.release()
        assert gate.waiting == 0 and gate.active == 0
    asyncio.run(run())


def test_feedback_to_admin(svc, settings):
    import os
    owner, sent = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Anna")
    b = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Ben")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    # ohne Screenshot / mit Nicht-Bild → abgelehnt
    assert a.post("/app/api/feedback", data={"kind": "idee", "text": "Dunkler Modus bitte"}).status_code == 400
    assert a.post("/app/api/feedback", data={"kind": "idee", "text": "Dunkler Modus bitte"},
                  files=[("files", ("x.txt", b"hallo", "text/plain"))]).status_code == 400
    r = a.post("/app/api/feedback", data={"kind": "idee", "text": "Dunkler Modus bitte"},
               files=[("files", ("s.png", png, "image/png"))])
    assert r.status_code == 200, r.text
    assert owner.post("/app/api/feedback", data={"text": "xxxxx"}).status_code == 400   # Admin schickt nicht an sich

    # Admin sieht sie (mit Bild), andere Nutzer nicht
    assert owner.get("/app/api/admin").json()["feedback_new"] == 1
    items = owner.get("/app/api/admin/feedback").json()["items"]
    assert items[0]["name"] == "Anna" and items[0]["files"] == ["1.png"]
    fid = items[0]["id"]
    assert owner.get(f"/app/api/admin/feedback/{fid}/1.png").content == png
    assert owner.get(f"/app/api/admin/feedback/{fid}/..%2f..%2fassistant.sqlite3").status_code == 404
    assert b.get("/app/api/admin/feedback").status_code == 403
    assert b.get(f"/app/api/admin/feedback/{fid}/1.png").status_code == 403
    assert b.get("/app/api/feedback").json()["items"] == []
    assert len(a.get("/app/api/feedback").json()["items"]) == 1

    # Antwort landet nur in Annas Chat
    assert owner.post(f"/app/api/admin/feedback/{fid}", json={"reply": "Kommt bald!"}).json()["ok"]
    assert any("Kommt bald!" in m["text"] for m in a.get("/app/api/messages").json()["messages"])
    assert not any("Kommt bald!" in m["text"] for m in b.get("/app/api/messages").json()["messages"])
    assert a.get("/app/api/feedback").json()["items"][0]["status"] == "beantwortet"

    # Konto löschen → Nachricht und Bilder weg
    path = os.path.join(settings.data_dir, "feedback", str(fid))
    assert os.path.isdir(path)
    assert a.post("/app/api/account/delete", json={"password": PW}).json()["ok"]
    assert not os.path.isdir(path) and owner.get("/app/api/admin/feedback").json()["items"] == []


def test_gemini_saver_for_guests(svc, settings):
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "s@example.org", "Sara")
    assert owner.get("/app/api/admin").json()["saver"] is True
    gsvc, _ = svc.tenants.get(a.get("/app/api/me").json()["user_id"])
    assert gsvc.llm.saving() and svc.llm.saving()  # Sparmodus gilt für alle Konten, auch den Admin

    # „Danke“ kostet keine KI-Anfrage – „ok“ auf eine Rückfrage aber schon
    assert a.post("/app/api/chat", data={"text": "Danke!"}).json()["reply"] == "Gern! 😊"
    gsvc.store.add_message("model", "Soll ich den Termin eintragen?")
    assert a.post("/app/api/chat", data={"text": "ok"}).json()["reply"] != "👍"

    # Admin kann ihn ausschalten, Nutzer nicht
    assert a.post("/app/api/admin/settings", json={"saver": False}).status_code == 403
    assert owner.post("/app/api/admin/settings", json={"saver": False}).json()["ok"]
    assert owner.get("/app/api/admin").json()["saver"] is False and not gsvc.llm.saving() and not svc.llm.saving()
    assert a.post("/app/api/chat", data={"text": "Danke!"}).json()["reply"] != "Gern! 😊"


def test_signup_without_code_needs_admin_approval(svc, settings):
    owner, sent = _owner(svc, settings)
    g = TestClient(owner.app, base_url="https://testserver")
    assert g.get("/app/api/signup").json() == {"open": True, "approval": True}
    body = {"name": "Mia", "email": "mia@example.org", "password": PW, "accept": True, "birth": "1990-05-01"}
    r = g.post("/app/api/register", json=body)
    assert r.status_code == 200 and r.json()["pending"]
    assert any("Neue Anmeldung" in m["text"] and "Mia" not in m["text"] for m in sent)  # ohne Namen
    # Wartet: kein Zugriff, kein Tresor, nicht in Hintergrund-Jobs oder der Kontenliste
    assert g.get("/app/api/me").status_code == 403
    assert g.post("/app/api/chat", data={"text": "Hallo"}).status_code == 403
    assert g.get("/app/api/register/status").json()["status"] == "wartet"
    assert svc.tenants.guest_accounts() == []
    adm = owner.get("/app/api/admin").json()
    assert adm["count"] == 0 and [p["name"] for p in adm["pending"]] == ["Mia"]
    assert [p["name"] for p in owner.get("/app/api/admin/pending").json()["pending"]] == ["Mia"]
    assert g.get("/app/api/admin/pending").status_code == 403          # nur der Admin
    uid = adm["pending"][0]["id"]
    # Passwort-Login während des Wartens führt auch nur zur Warte-Seite
    g2 = TestClient(owner.app, base_url="https://testserver")
    assert g2.post("/app/api/login/password", json={"email": "mia@example.org", "password": PW}).json()["pending"]
    # Nur der Admin darf freigeben
    assert g.post("/app/api/admin/approve", json={"id": uid, "ok": True}).status_code == 403
    assert owner.post("/app/api/admin/approve", json={"id": uid, "ok": True}).json()["approved"]
    assert g.get("/app/api/register/status").json()["status"] == "aktiv"
    me = g.get("/app/api/me").json()
    assert me["guest"] and me["name"] == "Mia"
    assert owner.get("/app/api/admin").json()["count"] == 1

    # Ablehnen löscht das Konto; die Warte-Seite erfährt es
    h = TestClient(owner.app, base_url="https://testserver")
    h.post("/app/api/register", json={**body, "name": "Spam", "email": "spam@example.org"})
    sid = owner.get("/app/api/admin").json()["pending"][0]["id"]
    assert not owner.post("/app/api/admin/approve", json={"id": sid, "ok": False}).json()["approved"]
    assert h.get("/app/api/register/status").json()["status"] == "abgelehnt"
    assert not svc.store.query("SELECT id FROM app_users WHERE email = 'spam@example.org'")
    assert owner.post("/app/api/admin/approve", json={"id": sid, "ok": True}).status_code == 404
    # Nicht gesperrt: mit derselben E-Mail neu anmelden geht
    h2 = TestClient(owner.app, base_url="https://testserver")
    r = h2.post("/app/api/register", json={**body, "name": "Spam", "email": "spam@example.org"})
    assert r.status_code == 200 and r.json()["pending"]
    assert [p["name"] for p in owner.get("/app/api/admin/pending").json()["pending"]] == ["Spam"]
    owner.post("/app/api/admin/approve", json={"id": owner.get("/app/api/admin/pending").json()["pending"][0]["id"],
                                              "ok": False})

    # Mit gültigem Code bleibt es wie bisher sofort aktiv – ein falscher Code wird nicht still ignoriert
    k = TestClient(owner.app, base_url="https://testserver")
    assert k.post("/app/api/register", json={**body, "email": "k@example.org", "invite": "ZZZZ-9999"}).status_code == 400
    code = owner.post("/app/api/invite").json()["code"]
    assert "pending" not in k.post("/app/api/register", json={**body, "email": "k@example.org", "invite": code}).json()
    assert k.get("/app/api/me").status_code == 200


def test_usage_chosen_once_after_signup(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "u@example.org", "Uli")
    assert g.get("/app/api/me").json()["usage"] is None            # App fragt nach der Nutzung
    assert g.post("/app/api/usage", json={"usage": "chef"}).status_code == 400
    assert g.post("/app/api/usage", json={"usage": "beruf"}).json()["usage"] == "beruf"
    assert g.get("/app/api/me").json()["usage"] == "beruf"
    r = g.post("/app/api/usage", json={"usage": "schueler"})       # fest verknüpft
    assert r.status_code == 409 and "nicht mehr geändert" in r.json()["detail"]
    assert g.get("/app/api/me").json()["usage"] == "beruf"
    r = g.post("/app/api/features", json={"key": "stundenplan", "on": True, "server": "x", "school": "y"})
    assert r.status_code == 400 and "Variante" in r.json()["detail"]   # kein Untis für Berufstätige
    assert owner.post("/app/api/usage", json={"usage": "privat"}).status_code == 400


def test_premium_unlocks_everything_without_limit(svc, settings):
    owner, sent = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "p@example.org", "Pia")
    assert g.post("/app/api/usage", json={"usage": "premium"}).json()["usage"] == "premium"
    me = g.get("/app/api/me").json()
    assert me["premium"]["active"] and me["premium"]["trial"]                  # 7 Tage kostenlos
    assert me["premium"]["until"] == (svc.now().date() + __import__("datetime").timedelta(days=7)).isoformat()
    assert any("testet Pro" in m["text"] for m in sent)
    assert g.post("/app/api/premium/trial").status_code == 409                # Test nur einmal
    g.post("/app/api/premium/request")                                         # „Weiter nutzen“
    assert any("Pro-Anfrage" in m["text"] for m in sent)
    adm = owner.get("/app/api/admin").json()
    uid = adm["users"][0]["id"]
    assert adm["users"][0]["premium"]["trial"]
    # Nur der Admin schaltet frei – ein Nutzer kann sich nicht selbst Premium geben
    assert g.post("/app/api/admin/premium", json={"id": uid, "action": "month"}).status_code == 403
    r = owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"}).json()
    assert r["premium"]["active"] and not r["premium"]["trial"]               # bezahlt: Monat ab heute
    assert r["premium"]["until"] > svc.now().date().isoformat()
    first = r["premium"]["until"]
    assert owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"}).json()["premium"]["until"] > first
    me = g.get("/app/api/me").json()
    assert me["premium"]["active"] and me["limit"]["unlimited"]
    # Kein Tageslimit
    gsvc, _ = svc.tenants.get(uid)
    svc.store.set("guest_daily_limit", 1)
    assert all(svc.tenants.allow_message(gsvc) for _ in range(5))
    # Beenden: wieder mit Limit
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "end"})
    assert not g.get("/app/api/me").json()["premium"]["active"]
    assert "unlimited" not in svc.tenants.usage(gsvc)


def test_premium_shows_hidden_features(svc, settings):
    from app.tenants import hidden_features
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Ben")
    g.post("/app/api/usage", json={"usage": "beruf"})
    uid = owner.get("/app/api/admin").json()["users"][0]["id"]
    gsvc, _ = svc.tenants.get(uid)
    assert "stundenplan" in hidden_features(svc, gsvc)
    g.post("/app/api/premium/request")
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"})
    assert hidden_features(svc, gsvc) == set()                 # Premium: Stundenplan auch für Berufstätige


def test_premium_trial_once_per_email(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "t@example.org", "Tim")
    g.post("/app/api/usage", json={"usage": "privat"})
    assert g.post("/app/api/premium/trial").json()["premium"]["trial"]
    folder = svc.tenants.guest_folders()[0]
    # Test vorbei: endet von selbst
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = "2000-01-01"
    svc.store.set("premium_accounts", allp)
    assert not g.get("/app/api/me").json()["premium"]["active"]
    # Konto löschen und mit derselben E-Mail neu: kein zweiter Gratis-Test
    g.post("/app/api/account/delete", json={"password": PW})
    g2 = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "t@example.org", "Tim")
    r = g2.post("/app/api/premium/trial")
    assert r.status_code == 409 and "schon genutzt" in r.json()["detail"]


def test_premium_without_payment_is_locked_everywhere(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "l@example.org", "Lia")
    g.post("/app/api/usage", json={"usage": "premium"})               # Test läuft: alles offen
    assert not g.get("/app/api/me").json()["locked"]
    assert g.get("/app/api/todos").status_code == 200
    folder = svc.tenants.guest_folders()[0]
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = "2000-01-01"                                   # Test vorbei, nicht bezahlt
    svc.store.set("premium_accounts", allp)
    me = g.get("/app/api/me").json()
    assert me["locked"]
    for path in ("/app/api/todos", "/app/api/today", "/app/api/messages", "/app/api/setup"):
        r = g.get(path)
        assert r.status_code == 402 and "Zahlungsbestätigung" in r.json()["detail"], path
    r = g.post("/app/api/chat", data={"text": "Hallo"})
    assert r.status_code == 402
    gsvc, _ = svc.tenants.open(folder)
    assert not svc.tenants.allow_message(gsvc)                             # auch Kurzbefehle
    assert g.post("/app/api/premium/request").json()["ok"]                # Zahlungsinfos anfordern geht
    uid = owner.get("/app/api/admin").json()["premium_requests"][0]["id"]
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"})   # bezahlt
    assert not g.get("/app/api/me").json()["locked"]
    assert g.get("/app/api/todos").status_code == 200


def test_nightly_backup_includes_every_guest(svc, settings):
    import sqlite3

    from app.jobs import backup_guests
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Bea")
    gsvc, _ = svc.tenants.get(a.get("/app/api/me").json()["user_id"])
    gsvc.store.add_message("user", "Bitte sichern")
    d = os.path.join(settings.data_dir, "backups")
    assert backup_guests(svc.tenants, d, "2026-01-01") == 1
    folder = svc.tenants.guest_folders()[0]
    f = os.path.join(d, "users", folder, "assistant-2026-01-01.db")
    con = sqlite3.connect(f)
    texts = [r[0] for r in con.execute("SELECT text FROM messages")]
    con.close()
    assert "Bitte sichern" in texts
    for day in range(2, 11):  # nur 7 Tage bleiben liegen
        backup_guests(svc.tenants, d, f"2026-01-{day:02d}")
    assert len(os.listdir(os.path.join(d, "users", folder))) == 2  # nur die letzten 2 Tage
    svc.tenants.delete(folder)  # gelöschtes Konto: auch die Sicherungen sind weg
    assert not os.path.exists(os.path.join(d, "users", folder))


def test_delete_account_while_something_still_writes(svc, settings, monkeypatch):
    """Schreibt beim Löschen noch ein Hintergrund-Dienst in den Ordner, wird es erneut versucht."""
    import shutil
    owner, _ = _owner(svc, settings)
    _guest(owner.app, owner.post("/app/api/invite").json()["code"], "w@example.org", "Wanda")
    folder = svc.tenants.guest_folders()[0]
    d, echt, n = svc.tenants.path(folder), shutil.rmtree, []

    def rmtree(p, ignore_errors=False, **k):
        echt(p, ignore_errors=ignore_errors, **k)
        if p == d and len(n) < 2:  # zweimal taucht sofort wieder eine Datei auf
            n.append(1)
            os.makedirs(d)
            open(os.path.join(d, "assistant.sqlite3-wal"), "w").close()
    monkeypatch.setattr(shutil, "rmtree", rmtree)
    svc.tenants.delete(folder)
    assert len(n) == 2 and not os.path.exists(d)


def test_minute_tick_skips_quiet_accounts(svc, settings):
    import asyncio
    from datetime import timedelta

    from app import jobs, reminders
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "q@example.org", "Quentin")
    uid = a.get("/app/api/me").json()["user_id"]
    gsvc, _ = svc.tenants.get(uid)
    folder = svc.tenants.folder_of(uid)
    now = svc.now().replace(hour=23, minute=0, second=0, microsecond=0)   # nachts: keine To-do-Nachfragen
    # nichts fällig -> 10 Minuten Ruhe; Erinnerung in 3 Minuten -> genau dann wieder prüfen
    assert jobs.guest_next_due(svc, gsvc, uid, now) == now + jobs.QUIET_MAX
    reminders.add_reminder(gsvc, "Tee", now + timedelta(minutes=3))
    assert jobs.guest_next_due(svc, gsvc, uid, now) == now + timedelta(minutes=3)

    opened = []
    real_open = svc.tenants.open
    svc.tenants.open = lambda f, tick=False: (opened.append(f), real_open(f, tick))[1]
    try:
        asyncio.run(jobs.minute_tick(svc))                 # erster Takt: Konto wird geprüft
        assert opened == [folder] and folder in svc.tenants.quiet
        svc.tenants.quiet[folder] = svc.now() + timedelta(minutes=5)
        asyncio.run(jobs.minute_tick(svc))                 # ruhig -> nicht einmal geöffnet
        assert opened == [folder]
    finally:
        svc.tenants.open = real_open
    a.get("/app/api/me")                                    # Nutzer macht etwas -> sofort wieder wach
    assert folder not in svc.tenants.quiet


def test_minute_tick_admin_test_accounts_only_reminders(svc, settings):
    import asyncio
    from datetime import timedelta

    from app import jobs, reminders
    owner, _ = _owner(svc, settings)
    assert owner.post("/app/api/admin/view", json={"module": "schueler"}).json()["ok"]
    test_folder = svc.store.query("SELECT folder FROM app_users WHERE test IS NOT NULL")[0]["folder"]
    gsvc, _ = svc.tenants.open(test_folder)
    rid = reminders.add_reminder(gsvc, "Tee", svc.now() - timedelta(minutes=1))
    from app import webapp
    pushed = []

    async def fake_push(s, text, title="Assistent", url="/app/#chat"):
        if "Tee" in text:   # nur die Erinnerung zählen (das Besitzer-Konto kann je nach Uhrzeit Eigenes schicken)
            pushed.append((s, title))
        return 0 if s is gsvc else 1
    real_push, webapp.push_all = webapp.push_all, fake_push
    called = []
    real_tick = reminders.tick

    async def fake_tick(s, now):
        called.append(s)
    reminders.tick = fake_tick   # Testkonto: sonst nichts von selbst
    try:
        asyncio.run(jobs.minute_tick(svc))
    finally:
        reminders.tick = real_tick
        webapp.push_all = real_push
    assert all(c is svc for c in called)
    # Banner: Testkonto hat kein Gerät -> geht an die Geräte des Besitzers
    assert [t for _, t in pushed] == ["Assistent", "Testkonto"] and pushed[1][0] is svc   # nur das Besitzer-Konto
    # selbst angelegte Erinnerung ist zugestellt (nicht mehr aktiv)
    row = gsvc.store.query("SELECT active FROM reminders WHERE id = ?", (rid,))
    assert row and not row[0]["active"]


def test_admin_unlocks_pro_and_counts_tiers(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "r@example.org", "Rita")
    uid = owner.get("/app/api/admin").json()["users"][0]["id"]
    # Ohne Modul gibt es kein Pro
    r = owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"})
    assert r.status_code == 400 and "Modul" in r.json()["detail"]
    g.post("/app/api/usage", json={"usage": "schueler"})
    assert owner.get("/app/api/admin").json()["tiers"] == {"free": 1, "pro": 0, "premium": 0}
    # Nur der Admin schaltet frei
    assert g.post("/app/api/admin/pro", json={"id": uid, "action": "month"}).status_code == 403
    r = owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"}).json()
    assert r["pro"]["active"] and not r["premium"]["active"]
    first = r["pro"]["until"]
    assert owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"}).json()["pro"]["until"] > first
    me = g.get("/app/api/me").json()
    assert me["pro"]["active"] and me["limit"]["unlimited"]
    adm = owner.get("/app/api/admin").json()
    assert adm["tiers"] == {"free": 0, "pro": 1, "premium": 0}
    # „Premium beenden“ darf ein Pro nicht beenden
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "end"})
    assert g.get("/app/api/me").json()["pro"]["active"]
    # Premium freischalten macht aus Pro Premium; Pro geht dann nicht zusätzlich
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"})
    me = g.get("/app/api/me").json()
    assert me["premium"]["active"] and not me["pro"]["active"]
    assert owner.get("/app/api/admin").json()["tiers"] == {"free": 0, "pro": 0, "premium": 1}
    r = owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"})
    assert r.status_code == 400 and "Pro" in r.json()["detail"]
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "end"})
    owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"})
    assert g.get("/app/api/me").json()["pro"]["active"]
    owner.post("/app/api/admin/pro", json={"id": uid, "action": "end"})
    me = g.get("/app/api/me").json()
    assert not me["pro"]["active"] and not me["premium"]["active"]


def test_admin_views_module_as_user_and_returns(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "v@example.org", "Vera")
    # Nur der Admin kann ein Modul ansehen
    assert g.post("/app/api/admin/view", json={"module": "schueler"}).status_code == 403
    assert owner.post("/app/api/admin/view", json={"module": "x"}).status_code == 400
    assert owner.post("/app/api/admin/view", json={"module": "schueler", "tier": "pro"}).json()["ok"]
    me = owner.get("/app/api/me").json()
    assert me["guest"] and me["usage"] == "schueler" and me["viewing"] == {"module": "schueler"}
    assert me["pro"]["active"] and not me["premium"]["active"]
    assert not g.get("/app/api/me").json().get("viewing")
    # In der Testansicht gibt es keine Admin-Rechte und kein Löschen des Testkontos
    assert owner.get("/app/api/admin").status_code == 403
    assert owner.post("/app/api/account/delete", json={}).status_code == 400
    assert owner.post("/app/api/push/subscribe", json={}).json().get("viewing")
    # Ein Gast kann nicht „zurück“
    assert g.post("/app/api/view/back").status_code == 400
    assert owner.post("/app/api/view/back").json()["ok"]
    me = owner.get("/app/api/me").json()
    assert not me["guest"] and me["viewing"] is None
    # Testkonten tauchen nicht in Liste, Kennzahlen oder bei Mitteilungen auf
    adm = owner.get("/app/api/admin").json()
    assert [u["name"] for u in adm["users"]] == ["Vera"] and adm["tiers"]["pro"] == 0
    assert owner.post("/app/api/admin/broadcast", json={"text": "Hallo"}).json()["sent"] == 1
    # Gleiches Modul -> gleiches Testkonto; Stufe umstellbar; Abmelden heißt nur „zurück“
    owner.post("/app/api/admin/view", json={"module": "schueler", "tier": "premium"})
    me = owner.get("/app/api/me").json()
    assert me["premium"]["active"] and me["viewing"]
    assert owner.post("/app/api/logout").json().get("back")
    assert not owner.get("/app/api/me").json()["guest"]
    owner.post("/app/api/admin/view", json={"module": "beruf"})
    me = owner.get("/app/api/me").json()
    assert me["usage"] == "beruf" and not me["premium"]["active"] and not me["pro"]["active"]
    owner.post("/app/api/view/back")
    n = len(svc.store.query("SELECT id FROM app_users WHERE test IS NOT NULL"))
    assert n == 2
    owner.post("/app/api/admin/view", json={"module": "beruf", "reset": True})
    owner.post("/app/api/view/back")
    assert len(svc.store.query("SELECT id FROM app_users WHERE test IS NOT NULL")) == 2


def test_admin_view_copies_connected_services(svc, settings):
    import dataclasses
    owner, _ = _owner(svc, settings)
    svc.settings = dataclasses.replace(svc.settings, icloud_user="a@icloud.com", icloud_app_password="geheim-123",
                                       untis_server="s.webuntis.com", untis_school="x", untis_user="u",
                                       untis_password="pw-untis", home_city="Berlin")
    owner.post("/app/api/admin/view", json={"module": "privat"})
    feats = owner.get("/app/api/me").json()["features"]
    assert "kalender" in feats and "wetter" in feats and "stundenplan" not in feats  # Privat: kein Stundenplan
    uid = svc.store.query("SELECT id FROM app_users WHERE test = 'privat'")[0]["id"]
    gsvc, _ = svc.tenants.get(uid)
    stored = gsvc.store.get("features")
    assert "geheim-123" not in str(stored) and gsvc.calendar.configured
    owner.post("/app/api/view/back")
    owner.post("/app/api/admin/view", json={"module": "schueler"})
    assert "stundenplan" in owner.get("/app/api/me").json()["features"]


def test_soft_limit_short_mode_and_free_everyday_tools(svc, settings):
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "s@example.org", "Sina")
    me = a.get("/app/api/me").json()
    assert me["limit"]["soft"] == 30 and not me["limit"]["light"]
    assert owner.post("/app/api/admin/settings", json={"soft": 3}).status_code == 400
    assert owner.post("/app/api/admin/settings", json={"soft": 10}).json()["ok"]
    assert a.post("/app/api/admin/settings", json={"soft": 99}).status_code == 403
    assert owner.get("/app/api/admin").json()["soft"] == 10
    tenants = svc.tenants
    gsvc, _ = tenants.get(me["user_id"])
    today = gsvc.now().date().isoformat()
    # bis zur 10. Nachricht ausführlich, ab der 11. Kurzmodus (die aktuelle ist schon mitgezählt)
    gsvc.store.set("daily_msgs", {today: 10})
    assert not tenants.light_mode(gsvc) and gsvc.llm.lighting() is False
    assert "ausführliche Antwort" in tenants.limit_notice(gsvc) and tenants.limit_notice(gsvc) == ""
    gsvc.store.set("daily_msgs", {today: 11})
    assert tenants.light_mode(gsvc) and gsvc.llm.lighting()
    assert tenants.usage(gsvc)["light"] and tenants.usage(gsvc)["left"] > 0
    # Nur Alltagsfunktionen -> zählt nicht; sonst schon
    # Alltagsnachricht: zählt nicht zu den ausführlichen Antworten, aber zur Obergrenze
    assert tenants.refund(gsvc, ["add_todo", "add_reminder"])
    u = tenants.usage(gsvc)
    assert u["used"] == 11 and u["soft_used"] == 10 and not tenants.light_mode(gsvc)
    assert not tenants.refund(gsvc, ["add_todo", "web_search"]) and tenants.usage(gsvc)["soft_used"] == 10
    assert not tenants.refund(gsvc, []) and not tenants.refund(svc, ["add_todo"])
    # Pro/Premium: kein Kurzmodus
    owner.post("/app/api/admin/premium", json={"id": me["user_id"], "action": "month"})
    gsvc.store.set("daily_msgs", {today: 500})
    assert not tenants.light_mode(gsvc)


async def test_light_mode_filters_tools_and_skips_pro(svc):
    from app.llm import LIGHT_DROP, Gemini

    class Tools:
        declarations = [{"name": "web_search"}, {"name": "add_todo"}]
        svc = None

    g = Gemini("k", "m", Tools())
    sent = []

    async def post(body, attr="model"):
        sent.append((attr, [d["name"] for d in body["tools"][0]["functionDeclarations"]]))
        return {}
    g._post = post
    g._light_now = True
    await g._generate([], "s")
    assert sent[-1] == ("model", ["add_todo"]) and "web_search" in LIGHT_DROP
    g._light_now = False
    await g._generate([], "s")
    assert sent[-1][1] == ["web_search", "add_todo"]


def test_tool_selection_groups_and_cache_order(svc):
    from app import toolsel
    from app.llm import DECLARATIONS
    svc.store.set("tool_groups_recent", {})
    assert toolsel.pick_groups(svc.store, "Erinnere mich morgen um 7 an Mathe", []) == set()
    assert "boerse" in toolsel.pick_groups(svc.store, "Wie steht die Apple-Aktie?", [])
    hist = [{"role": "user", "text": "Mach mir Lernkarten zu Bio"}, {"role": "model", "text": "Fertig"}]
    assert "lernen" in toolsel.pick_groups(svc.store, "noch drei mehr bitte", hist)
    toolsel.remember_groups(svc.store, ["licht"])
    assert "licht" in toolsel.pick_groups(svc.store, "und jetzt blau", [])
    # Jede Werkzeug-Gruppe nennt nur echte Werkzeuge
    names = {d["name"] for d in DECLARATIONS}
    assert toolsel.GROUPED <= names
    # Grundausstattung zuerst und immer gleich; Gruppen hängen hinten dran; load_tools ganz am Ende
    base = toolsel.select(DECLARATIONS, set())
    more = toolsel.select(DECLARATIONS, {"boerse"})
    assert [d["name"] for d in more[:len(base) - 1]] == [d["name"] for d in base[:-1]]
    assert base[-1]["name"] == "load_tools" and "add_todo" in {d["name"] for d in base}
    assert "get_stock_quote" not in {d["name"] for d in base} and "get_stock_quote" in {d["name"] for d in more}
    assert len(toolsel.select(DECLARATIONS, set(toolsel.GROUPS))) == len(DECLARATIONS)  # alles da: kein load_tools


def test_instructions_start_identical_for_caching(svc):
    from datetime import timedelta

    from app.llm import system_prompt
    a = system_prompt(svc.now(), ["Schule"], [{"id": 1, "text": "mag Pizza"}], {"name": "Max"})
    b = system_prompt(svc.now() + timedelta(minutes=7), None, [], None)
    cut = a.index("Aktuelle Lage:")
    assert a[:cut] == b[:cut] and len(a[:cut]) > 10000


async def test_ai_loads_missing_tool_group(svc):
    from app.llm import Gemini

    class Tools:
        declarations = [{"name": "add_todo"}, {"name": "get_stock_quote"}]

        def __init__(self, s):
            self.svc = s
            self.ran = []

        async def run(self, name, args):
            self.ran.append(name)
            return {"ok": True}

    tools = Tools(svc)
    g = Gemini("k", "m", tools)
    misses, sent = [], []
    g.miss_hook = misses.append
    g._groups = set()
    replies = [{"candidates": [{"content": {"parts": [{"functionCall": {"name": "load_tools", "args": {"group": "boerse"}}}]}}]},
               {"candidates": [{"content": {"parts": [{"functionCall": {"name": "get_stock_quote", "args": {}}}]}}]},
               {"candidates": [{"content": {"parts": [{"text": "Apple steht bei 200 $."}]}}]}]

    async def post(body, attr="model"):
        sent.append([d["name"] for d in body["tools"][0]["functionDeclarations"]])
        return replies[len(sent) - 1]
    g._post = post
    out = await g._gemini_chat([], "Apple?", None, "sys", "model", [])
    assert out.startswith("Apple") and misses == ["boerse"] and tools.ran == ["get_stock_quote"]
    assert "get_stock_quote" not in sent[0] and "get_stock_quote" in sent[1]


def test_free_upgrade_before_launch(svc, settings, monkeypatch):
    from app.tenants import tier
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "f@example.org", "Finn")
    me = a.get("/app/api/me").json()
    gsvc, _ = svc.tenants.get(me["user_id"])
    assert a.get("/app/api/pay/config").json()["free"] and owner.get("/app/api/admin").json()["free_upgrades"]
    from app import webapp
    from app.integrations.gmail import Gmail
    sent = []
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append(msg))
    svc.gmail = Gmail("ypa@example.org", "pw")
    r = a.post("/app/api/pay/free", json={"plan": "premium"}).json()
    fid = r["free_id"]
    assert r["premium"]["active"] and r["premium"]["free"] and tier(svc, gsvc) == "premium"
    assert r["mail_sent"] and sent[-1]["To"] == "f@example.org" and fid in sent[-1]["Subject"]
    assert fid in sent[-1].get_body(("plain",)).get_content() and "Kündigen" in sent[-1].get_body(("plain",)).get_content()
    assert a.get("/app/api/me").json()["premium"]["free_id"] == fid
    assert a.get("/app/api/me").json()["limit"]["unlimited"]
    # Bestätigung nochmal schicken (mit Sperre gegen Dauerklicken)
    assert a.post("/app/api/pay/free/resend", json={}).json()["mail_sent"] and fid in sent[-1]["Subject"]
    assert a.post("/app/api/pay/free/resend", json={}).status_code == 429
    assert a.get("/app/api/me").json()["premium"]["since"] == svc.now().date().isoformat()
    # Kündigen nur mit der richtigen Abo-ID
    assert a.post("/app/api/pay/free", json={"plan": "free", "sub_id": "YPA-XXXX-XXXX"}).status_code == 400
    r = a.post("/app/api/pay/free", json={"plan": "free", "sub_id": fid.lower()}).json()
    assert not r["premium"]["active"] and tier(svc, gsvc) == "free" and "Kündigung bestätigt" in sent[-1]["Subject"]
    # auch über die öffentliche Kündigungsseite
    fid = a.post("/app/api/pay/free", json={"plan": "premium"}).json()["free_id"]
    owner.post("/kuendigen", data={"name": "Finn", "email": "f@example.org", "sub": fid, "art": "ordentlich"})
    assert tier(svc, gsvc) == "free"
    assert a.post("/app/api/pay/free", json={"plan": "free"}).status_code == 400
    assert owner.post("/app/api/pay/free", json={"plan": "premium"}).status_code == 400
    # Admin schaltet es vor dem Start ab
    assert owner.post("/app/api/admin/settings", json={"free_upgrades": False}).json()["ok"]
    assert not a.get("/app/api/pay/config").json()["free"]
    assert a.post("/app/api/pay/free", json={"plan": "premium"}).status_code == 403


def test_password_forgot_and_reset(svc, settings, monkeypatch):
    import re as _re

    from app import webapp
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "vergessen@example.org", "Vera")
    anon = TestClient(owner.app, base_url="https://testserver")
    # Ohne verbundenes Postfach: ehrlicher Hinweis
    r = anon.post("/app/api/password/forgot", json={"email": "vergessen@example.org"})
    assert r.status_code == 400 and "nicht möglich" in r.json()["detail"]
    sent = []
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append(msg))
    svc.gmail = Gmail("ypa@example.org", "pw")
    # Unbekannte Adresse: gleiche Antwort, aber keine Mail
    assert anon.post("/app/api/password/forgot", json={"email": "gibtsnicht@example.org"}).json()["ok"] and not sent
    assert anon.post("/app/api/password/forgot", json={"email": "Vergessen@example.org"}).json()["ok"]
    assert sent[-1]["To"] == "vergessen@example.org"
    code = _re.search(r"\b(\d{6})\b", sent[-1].get_content()).group(1)
    wrong = "000000" if code != "000000" else "111111"
    body = {"email": "vergessen@example.org", "new": "neuesPasswort9"}
    assert anon.post("/app/api/password/reset", json={**body, "code": wrong}).status_code == 400
    assert anon.post("/app/api/password/reset", json={**body, "code": code, "new": "kurz"}).status_code == 400
    assert anon.post("/app/api/password/reset", json={**body, "code": code}).json()["ok"]
    assert anon.get("/app/api/me").status_code == 200          # direkt angemeldet
    assert a.get("/app/api/me").status_code == 401             # alte Geräte abgemeldet
    assert anon.post("/app/api/password/reset", json={**body, "code": code}).status_code == 400  # nur einmal
    fresh = TestClient(owner.app, base_url="https://testserver")
    assert fresh.post("/app/api/login/password", json={"email": "vergessen@example.org",  # neues Gerät: Code
                                                      "password": "neuesPasswort9"}).status_code == 412
    # Höchstens 10 Codes pro Stunde
    for _ in range(9):
        anon.post("/app/api/password/forgot", json={"email": "vergessen@example.org"})
    assert anon.post("/app/api/password/forgot", json={"email": "vergessen@example.org"}).status_code == 429


def test_links_home_and_wishes(svc, settings):
    from app import links
    owner, sent = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "l@example.org", "Lea")
    # Kostenlos: Apple Home nur für Licht (Lernmodus ist keine Lampe), keine Wünsche
    d = g.get("/app/api/links").json()
    assert d["home_level"] == "licht" and not d["can_wish"]
    assert g.post("/app/api/links/home", json={"name": "Lernmodus"}).status_code == 403
    assert g.post("/app/api/links/wish", json={"name": "Spotify"}).status_code == 400
    # Admin-Endpunkte nur für den Besitzer
    assert g.get("/app/api/admin/links").status_code == 403
    assert g.post("/app/api/admin/links", json={"key": "spotify", "modules": ["privat"]}).status_code == 403
    # Premium: Apple Home erlaubt
    g.post("/app/api/usage", json={"usage": "premium"})
    d = g.get("/app/api/links").json()
    assert d["home_allowed"] and d["can_wish"]
    r = g.post("/app/api/links/home", json={"name": "Lernmodus"}).json()
    assert r["kurzbefehl"] == "YPA Lernmodus"
    assert g.get("/app/api/links").json()["actions"] == [{"name": "Lernmodus", "shortcut": "YPA Lernmodus"}]
    # Wunsch landet beim Admin als NEU
    w = g.post("/app/api/links/wish", json={"name": "Spotify", "purpose": "Musik beim Lernen"}).json()
    assert w["ok"] and w["einfacher"] == "Wunsch ans Team"
    adm = owner.get("/app/api/admin/links").json()
    sp = next(i for i in adm["items"] if i["key"] == "spotify")
    assert adm["new"] == 1 and sp["new"] and sp["accounts"] == 1 and sp["purpose"] == ["Musik beim Lernen"]
    assert owner.get("/app/api/admin").json()["links_new"] == 1
    assert g.get("/app/api/links").json()["wishes"][0]["status"] == "neu"
    # Admin baut und gibt nur für Berufstätig frei -> Premium-Nutzer noch nicht „bereit“
    assert owner.post("/app/api/admin/links", json={"key": "spotify", "seen": True, "status": "fertig",
                                                     "modules": ["beruf", "quatsch"]}).json()["ok"]
    adm = owner.get("/app/api/admin/links").json()
    assert adm["new"] == 0 and next(i for i in adm["items"] if i["key"] == "spotify")["modules"] == ["beruf"]
    assert g.get("/app/api/links").json()["wishes"][0]["status"] == "fertig"
    ready = lambda: [m for m in g.get("/app/api/messages").json()["messages"] if "Spotify* ist fertig" in m["text"]
                     or "Spotify ist fertig" in m["text"]]
    assert not ready()                                              # noch nicht für Premium freigegeben
    assert owner.post("/app/api/admin/links", json={"key": "spotify", "modules": ["premium"]}).json()["notified"] == 1
    assert g.get("/app/api/links").json()["wishes"][0]["status"] == "bereit"
    assert len(ready()) == 1                                        # Nachricht im Chat
    assert owner.post("/app/api/admin/links", json={"key": "spotify", "modules": ["premium"]}).json()["notified"] == 0
    # Eingebautes: Status fest, Freigabe änderbar; Admin darf immer
    assert owner.post("/app/api/admin/links", json={"key": "apple_home", "status": "neu"}).status_code == 400
    owner.post("/app/api/admin/links", json={"key": "apple_home", "modules": []})
    assert not g.get("/app/api/links").json()["home_allowed"]
    assert links.allowed(svc, svc, "apple_home")  # Admin immer


async def test_home_action_tool_adds_button(svc):
    from app.tools import ToolRunner
    tb = ToolRunner(svc)
    svc.home_runs = []
    assert (await tb.run("add_home_action", {"name": "Licht aus"}))["kurzbefehl"] == "YPA Licht aus"
    r = await tb.run("run_home_action", {"name": "licht"})
    assert r.get("ok") and svc.home_runs == [{"name": "Licht aus", "shortcut": "YPA Licht aus"}]
    assert "error" in await tb.run("run_home_action", {"name": "Kino"})


def test_links_advice_says_easier_way_and_time():
    from app import links
    a = links.advice("Philips Hue", "Licht beim Lernen")
    assert a["einfacher"] == "Apple Home" and "sofort" in a["dauer_apple_home"] and "1–3 Wochen" in a["dauer_wunsch"]
    b = links.advice("Spotify", "Musik")
    assert b["einfacher"] == "Wunsch ans Team" and "1–3 Wochen" in b["dauer_wunsch"]


def _premium_guest(svc, settings, email="prem@example.org", name="Pia"):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], email, name)
    return owner, g


def test_premium_features_gated_and_settings(svc, settings):
    owner, g = _premium_guest(svc, settings)
    assert not g.get("/app/api/premium/features").json()["has"]
    for path, body in (("/app/api/premium/proactive", {"abend": False}), ("/app/api/assistant", {"name": "Max"}),
                       ("/app/api/speak", {"text": "Hallo"})):
        assert g.post(path, json=body).status_code == 403
    assert g.get("/app/api/docs").status_code == 403 and g.get("/app/api/learn/progress").status_code == 403
    g.post("/app/api/usage", json={"usage": "premium"})
    f = g.get("/app/api/premium/features").json()
    assert f["has"] and f["proactive"]["abend"] and f["assistant"]["stimme"] == "Kore"
    assert g.post("/app/api/premium/proactive", json={"abend_zeit": "03:00"}).status_code == 400
    assert g.post("/app/api/premium/proactive", json={"abend_zeit": "20:15", "woche": False}).json()["woche"] is False
    a = g.post("/app/api/assistant", json={"name": "Max", "charakter": "witzig", "stimme": "Puck",
                                           "vorlesen": True}).json()
    assert a["name"] == "Max" and a["charakter"] == "witzig" and a["stimme"] == "Puck" and a["vorlesen"]
    assert g.post("/app/api/assistant", json={"charakter": "eigen", "eigener_stil": ""}).status_code == 400
    a = g.post("/app/api/assistant", json={"charakter": "eigen", "eigener_stil": "wie ein Pirat"}).json()
    assert a["charakter"] == "eigen" and a["eigener_stil"] == "wie ein Pirat"
    assert owner.get("/app/api/premium/features").json()["has"]    # Admin immer


async def test_evening_check_only_when_something_is_up(svc):
    from datetime import timedelta

    from app import premium
    now = svc.now()
    assert await premium.evening_check(svc, now) is None              # nichts los -> keine Nachricht
    tmr = (now.date() + timedelta(days=1)).isoformat()
    svc.store.add_todo("Mathe-Arbeit lernen", due=tmr)
    text = await premium.evening_check(svc, now)
    assert text and "Mathe-Arbeit" in text and "abfragen" in text


def test_learning_progress_and_streak(svc):
    from datetime import timedelta

    from app import coach, premium
    coach.ensure(svc)
    today = svc.now().date()
    for i, (front, box) in enumerate((("a", 5), ("b", 0), ("c", 4), ("d", 1))):
        svc.store.execute("INSERT INTO cards(deck, front, back, box, due) VALUES(?, ?, ?, ?, ?)",
                          ("Englisch", front, front.upper(), box, (today - timedelta(days=i % 2)).isoformat()))
    svc.store.set(premium.STUDY_KEY, {(today - timedelta(days=1)).isoformat(): 3,
                                      (today - timedelta(days=2)).isoformat(): 1})
    p = premium.progress(svc)
    assert p["serie"] == 2 and p["stapel"][0]["prozent"] == 50 and p["gesamt"] == 4
    coach.grade_card(svc, svc.store.query("SELECT id FROM cards LIMIT 1")[0]["id"], True)
    p = premium.progress(svc)
    assert p["serie"] == 3 and p["heute"] == 1 and len(p["tage"]) == 14


def test_documents_and_export_zip(svc, settings):
    import io
    import json
    import zipfile
    _, g = _premium_guest(svc, settings, "doc@example.org", "Dora")
    g.post("/app/api/usage", json={"usage": "premium"})
    r = g.post("/app/api/docs/upload", files={"file": ("brief.txt", b"Ausflug am Freitag nach Mainz", "text/plain")})
    doc = r.json()["doc"]
    assert doc["title"] == "brief.txt" and doc["file"].startswith("/app/files/")
    lst = g.get("/app/api/docs").json()["docs"]
    assert lst[0]["titel"] == "brief.txt" and "Mainz" in lst[0]["ausschnitt"]
    assert g.post("/app/api/docs/edit", json={"id": doc["id"], "title": "Elternbrief"}).json()["ok"]
    assert g.get(f"/app/api/docs/{doc['id']}").json()["title"] == "Elternbrief"
    g.post("/app/api/action", json={"action": "todo_add", "arg": "Doras Aufgabe"})
    z = zipfile.ZipFile(io.BytesIO(g.get("/app/api/account/export.zip").content))
    names = z.namelist()
    assert "chat.html" in names and "daten.json" in names and any(n.startswith("dateien/") for n in names)
    data = json.loads(z.read("daten.json"))
    assert data["konto"]["name"] == "Dora" and "Doras Aufgabe" in str(data["todos"])
    assert "features" not in data["einstellungen"] and "Elternbrief" in str(data["documents"])
    assert g.post("/app/api/docs/edit", json={"id": doc["id"], "delete": True}).json()["ok"]
    assert g.get("/app/api/docs").json()["docs"] == []


def test_home_action_schedule(svc):
    from app import links
    links.add_home_action(svc, "Lernmodus")
    assert "error" in links.schedule_home_action(svc, "Lernmodus", "25:00")
    r = links.schedule_home_action(svc, "lern", "16.00", "werktags")
    assert r["zeit"] == "16:00" and r["tage"] == "Mo–Fr" and any("YPA Lernmodus" in x for x in r["anleitung"])
    assert links.home_actions(svc)[0]["plan"] == {"at": "16:00", "days": "werktags"}
    links.add_home_action(svc, "Lernmodus", "YPA Lernen")      # Plan bleibt beim Ändern erhalten
    assert links.home_actions(svc)[0]["plan"]["at"] == "16:00"
    links.unschedule_home_action(svc, "Lernmodus")
    assert "plan" not in links.home_actions(svc)[0]


def test_family_subscription_and_single_use_links(svc, settings):
    from app.tenants import FAMILY_KEY
    owner, _ = _owner(svc, settings)
    head = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "mama@example.org", "Mara")
    head.post("/app/api/usage", json={"usage": "privat"})
    assert head.get("/app/api/family").json()["role"] == "none"
    assert head.post("/app/api/family/invite", json={}).status_code == 400          # erst Abo abschließen
    r = head.post("/app/api/pay/free", json={"plan": "familie"}).json()
    assert r["premium"]["active"] and r["premium"]["family"] == "familie"
    f = head.get("/app/api/family").json()
    assert f["role"] == "head" and f["slots"] == 4 and f["free"] == 3
    # drei Links gehen, der vierte nicht (4 Konten = du + 3)
    for n in ("Lea", "Ben", "Oma"):
        f = head.post("/app/api/family/invite", json={"note": n}).json()
    assert f["free"] == 0 and len(f["invites"]) == 3 and "installieren?code=F" in f["invites"][0]["link"]
    assert head.post("/app/api/family/invite", json={}).status_code == 400
    lea_code = next(i["code"] for i in f["invites"] if i["note"] == "Lea")
    # Anmeldung mit dem Link: sofort Premium, ohne Admin-Freigabe
    lea = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Lea", "email": "lea2@example.org", "password": PW, "invite": lea_code, "accept": True,
            "birth": "2010-05-01", "parent_email": "papa@example.org"}
    assert lea.post("/app/api/register", json=body).status_code == 200
    me = lea.get("/app/api/me").json()
    assert me["premium"]["active"] and me["premium"]["family_member"] and me["usage"] == "premium"
    assert me["premium"]["free_id"] is None and me["limit"]["unlimited"]
    assert lea.get("/app/api/family").json()["role"] == "member"
    # Link ist verbraucht – eine zweite Anmeldung damit geht nicht
    other = TestClient(owner.app, base_url="https://testserver")
    r = other.post("/app/api/register", json={**body, "email": "x@example.org"})
    assert r.status_code == 400 and "schon benutzt" in r.json()["detail"]
    f = head.get("/app/api/family").json()
    used = next(i for i in f["invites"] if i["code"] == lea_code)
    assert used["used"] and used["used_name"] == "Lea" and len(f["members"]) == 1
    # Mitglied kann nicht einladen; Hauptkonto entfernt Mitglied -> Premium weg, Konto bleibt (Modul neu wählen)
    assert lea.post("/app/api/family/invite", json={}).status_code == 400
    assert head.post("/app/api/family/revoke", json={"code": lea_code}).status_code == 400  # benutzt
    head.post("/app/api/family/revoke", json={"code": next(i["code"] for i in f["invites"] if i["note"] == "Ben")})
    assert head.get("/app/api/family").json()["free"] == 1
    head.post("/app/api/family/remove", json={"id": f["members"][0]["id"]})
    me = lea.get("/app/api/me").json()
    assert not me["premium"]["active"] and me["locked"] and me["family_ended"]
    assert lea.post("/app/api/usage", json={"usage": "schueler"}).json()["usage"] == "schueler"
    assert not svc.store.get(FAMILY_KEY)
    # Ende des Familien-Abos: offene Links gelten nicht mehr
    oma = next(i["code"] for i in head.get("/app/api/family").json()["invites"] if i["note"] == "Oma")
    sid = head.post("/app/api/pay/free", json={"plan": "familie"}).json()["free_id"]
    head.post("/app/api/pay/free", json={"plan": "free", "sub_id": sid})
    r = other.post("/app/api/register", json={**body, "email": "y@example.org", "invite": oma})
    assert r.status_code == 400


def test_family_plus_has_six_slots_and_price(svc, settings):
    owner, _ = _owner(svc, settings)
    head = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "papa@example.org", "Paul")
    head.post("/app/api/usage", json={"usage": "beruf"})
    head.post("/app/api/pay/free", json={"plan": "familie_plus"})
    f = head.get("/app/api/family").json()
    assert f["slots"] == 6 and f["free"] == 5 and f["plan_name"] == "Familie Plus"
    c = head.get("/app/api/pay/config").json()
    assert c["family"]["familie"]["price"] == "40.00" and c["family"]["familie_plus"]["price"] == "50.00"


def test_donate_needs_consent_privacy_and_admin_confirmation(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "d@example.org", "Lea")
    d = g.get("/app/api/donate").json()
    assert d["enabled"] and not d["ready"] and d["count"] == 0 and d["percent"] is None
    assert "keine Anteile oder Rechte" in d["consent"] and "17 Jahre" in d["about"]
    assert "ganz allein" in d["story"]
    assert owner.post("/app/api/admin/donate", json={"config": {"story": "Erster Absatz.\n\nZweiter."}}).json()["ok"]
    assert g.get("/app/api/donate").json()["story"] == "Erster Absatz.\n\nZweiter."
    # Ohne Bestätigung geht es nicht weiter
    r = g.post("/app/api/donate/start", json={"consent": False})
    assert r.status_code == 400 and "bestätige" in r.json()["detail"]
    # Noch kein Link: freundlicher Hinweis, nichts gespeichert
    r = g.post("/app/api/donate/start", json={"consent": True}).json()
    assert r["url"] is None and "eingerichtet" in r["message"]
    # Nur der Admin darf einstellen; Link muss https sein
    assert g.post("/app/api/admin/donate", json={"config": {"url": "https://x.example"}}).status_code == 403
    assert owner.post("/app/api/admin/donate", json={"config": {"url": "http://x.example"}}).status_code == 400
    assert owner.post("/app/api/admin/donate", json={"config": {"url": "https://x.example/ypa", "goal_eur": "500",
                                                                 "raised_eur": "125,50"}}).json()["ok"]
    assert g.get("/app/api/donate").json()["percent"] == 25
    assert g.get("/app/api/donate").json()["url"] == "https://x.example/ypa"  # echter Link zum Antippen
    # Öffentlich nur mit Namen; privat ist Standard
    assert g.post("/app/api/donate/start", json={"consent": True, "public": True, "name": " "}).status_code == 400
    r = g.post("/app/api/donate/start", json={"consent": True, "public": True, "name": "Lea", "greet": "Weiter so!"}).json()
    assert r["url"] == "https://x.example/ypa"
    # Erst nach Bestätigung durch den Admin sichtbar
    assert g.get("/app/api/donate").json()["count"] == 0
    adm = owner.get("/app/api/admin/donate").json()
    assert adm["open"] == 1 and owner.get("/app/api/admin").json()["donate_open"] == 1
    assert "acct" not in adm["items"][0]
    owner.post("/app/api/admin/donate", json={"id": adm["items"][0]["id"], "status": "ok"})
    owner.post("/app/api/admin/donate", json={"add": True, "public": False, "name": "Geheim", "greet": "psst"})
    d = g.get("/app/api/donate").json()
    assert d["count"] == 2
    names = sorted((s["name"] or "", s["greet"]) for s in d["supporters"])
    assert names == [("", ""), ("Lea", "Weiter so!")]  # Privat: weder Name noch Gruß
    assert "eur" not in str(d["supporters"])  # nie Beträge
    # Admin kann nur auf privat stellen
    lea = next(x for x in owner.get("/app/api/admin/donate").json()["items"] if x["name"] == "Lea")
    owner.post("/app/api/admin/donate", json={"id": lea["id"], "private": True})
    assert all(s["name"] is None for s in g.get("/app/api/donate").json()["supporters"])
    # Ausschalten
    owner.post("/app/api/admin/donate", json={"config": {"enabled": False}})
    aus = g.get("/app/api/donate").json()
    assert not aus["enabled"] and aus["url"] == ""
    assert g.post("/app/api/donate/start", json={"consent": True}).status_code == 400


def test_donate_on_waiting_screen(svc, settings):
    owner, _ = _owner(svc, settings)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Mia", "email": "mia2@example.org", "password": PW, "accept": True, "birth": "1990-05-01"}
    assert g.post("/app/api/register", json=body).json()["pending"]
    assert g.get("/app/api/donate").status_code == 403  # normale Adresse bleibt gesperrt
    d = g.get("/app/api/donate/pending").json()
    assert d["enabled"] and "story" in d and "keine Anteile" in d["consent"]
    assert g.post("/app/api/donate/pending/start", json={"consent": False}).status_code == 400
    owner.post("/app/api/admin/donate", json={"config": {"url": "https://x.example/ypa"}})
    r = g.post("/app/api/donate/pending/start", json={"consent": True, "public": True, "name": "Mia"}).json()
    assert r["url"] == "https://x.example/ypa"
    assert owner.get("/app/api/admin/donate").json()["open"] == 1
    # Ohne Anmeldung oder mit freigeschaltetem Konto: nicht über die Warte-Adresse
    assert TestClient(owner.app, base_url="https://testserver").get("/app/api/donate/pending").status_code == 401
    assert owner.get("/app/api/donate/pending").status_code == 401


# --- Premium: Abo- und Fristen-Wächter, Tagesplan, Morgen, Rückwärts planen, gesparte Zeit ------------------
async def test_watch_items_remind_once_per_stage(svc, berlin, monkeypatch):
    from app import planner
    now = berlin(2026, 12, 12, 9, 30)
    monkeypatch.setattr(svc, "now", lambda: now)
    planner.add_item(svc, "probe", "Streaming", "2026-12-15", cost="9,99", period="monat")
    planner.add_item(svc, "vertrag", "Handy", "2027-03-31", notice_days=90, cost=20, period="monat")
    planner.add_item(svc, "frist", "Rechnung Strom", "2026-12-14", cost=48.5)
    planner.add_item(svc, "abo", "Musik", cost=10.99, period="monat")
    s = planner.summary(svc)
    assert s["pro_monat"] == round(9.99 + 20 + 10.99, 2)       # Fristen zählen nicht als Kosten
    hand = next(x for x in s["liste"] if x["name"] == "Handy")
    assert hand["handeln_bis"] == "2026-12-31"                  # 31.03. minus 90 Tage
    sent = []

    async def send(text, *a, **kw):
        sent.append(text)
        return True
    monkeypatch.setattr(svc.wa, "send", send)
    await planner.tick(svc, now)
    assert len(sent) == 1 and "Streaming" in sent[0] and "Rechnung Strom" in sent[0] and "Handy" not in sent[0]
    await planner.tick(svc, now)                                # am selben Tag nicht nochmal
    assert len(sent) == 1
    now = berlin(2026, 12, 13, 9, 30)                           # nächster Tag: nur neue Stufen
    await planner.tick(svc, now)
    assert len(sent) == 1                                       # Streaming 2 Tage vorher: Stufe p3 schon gemeldet
    now = berlin(2026, 12, 14, 10, 0)
    await planner.tick(svc, now)
    assert len(sent) == 2 and "Streaming" in sent[1] and "Rechnung Strom" in sent[1] and "heute" in sent[1]
    # Abgelaufen: Probe/Frist erledigt, Vertrag verlängert sich
    planner.add_item(svc, "vertrag", "Studio", "2026-12-01", notice_days=30, period="jahr")
    planner.roll_over(svc, berlin(2026, 12, 20).date())
    names = {x["name"]: x for x in planner.items(svc)}
    assert names["Studio"]["ende"] == "2027-12-01" and "Streaming" not in names


def test_watch_item_validation(svc):
    import pytest
    from app import planner
    with pytest.raises(ValueError):
        planner.add_item(svc, "probe", "X")                     # Probe ohne Datum
    with pytest.raises(ValueError):
        planner.add_item(svc, "quatsch", "X", "2027-01-01")
    with pytest.raises(ValueError):
        planner.add_item(svc, "frist", "X", "31.02.2027")
    v = planner.add_item(svc, "frist", "Widerspruch", "15.01.2027")
    assert v["ende"] == "2027-01-15"


def test_day_plan_fills_gaps(svc, berlin):
    from app import planner
    now = berlin(2026, 12, 14, 7, 0)
    day = {"lessons": [{"start": "08:00", "end": "13:15"}],
           "events": [{"title": "Training", "time": "17:00", "end": "18:30", "all_day": False}]}
    todos = [{"id": 1, "text": "Mathe lernen", "due": "2026-12-14", "kind": None},
             {"id": 2, "text": "📝 Deutsch Aufsatz", "due": "2026-12-15", "kind": "hausaufgabe"},
             {"id": 3, "text": "Oma anrufen", "due": "2026-12-14", "due_time": "19:00", "kind": None},
             {"id": 4, "text": "Später", "due": "2026-12-20", "kind": None}]
    p = planner.build_plan(day, todos, now)
    arts = [(b["von"], b["titel"]) for b in p["bloecke"]]
    assert ("08:00", "Schule") in arts and ("17:00", "Training") in arts and ("19:00", "Oma anrufen") in arts
    hw = next(b for b in p["bloecke"] if b["titel"] == "Deutsch Aufsatz")
    assert hw["von"] >= "13:25"                                 # nach der Schule + Puffer
    assert all(b["titel"] != "Später" for b in p["bloecke"])
    for a, b in zip(p["bloecke"], p["bloecke"][1:]):
        assert a["bis"] <= b["von"], (a, b)                     # nichts überlappt


async def test_backward_plan_and_tomorrow(svc, berlin, monkeypatch):
    from app import planner
    from app.tools import AskUser, ToolRunner
    now = berlin(2026, 12, 12, 10, 0)
    monkeypatch.setattr(svc, "now", lambda: now)
    r = ToolRunner(svc)
    res = await r.run("plan_backwards", {"title": "Mathe-Prüfung", "deadline": "2026-12-20", "steps": [
        {"text": "Themen sammeln", "date": "2026-12-13"}, {"text": "Probeklausur", "date": "2026-12-18"},
        {"text": "Alte Sache", "date": "2026-11-01"}]})
    assert res["ok"] and res["schritte"][0]["datum"] == "2026-12-12"   # Vergangenheit -> heute
    p = planner.plans(svc)
    assert p[0]["gesamt"] == 3 and p[0]["naechster"]["text"] == "Alte Sache"
    t = planner.tomorrow(svc, {"lessons": [], "events": [{"title": "Zahnarzt", "time": "10:00"}]},
                         svc.store.open_todos(), now)
    titles = [e["titel"] for e in t["eintraege"]]
    assert "Zahnarzt" in titles and any("Themen sammeln" in x for x in titles) and t["wochentag"] == "Sonntag"
    bad = await r.run("plan_backwards", {"title": "X", "deadline": "2020-01-01", "steps": []})
    assert bad.get("rueckfrage")
    assert planner.saved(svc)["minuten"] >= 10                  # Rückwärts planen zählt als gesparte Zeit
    assert planner.delete_plan(svc, p[0]["id"]) and not planner.plans(svc)
    assert AskUser


def test_premium_tools_only_for_premium(svc, settings):
    from app.tenants import PREMIUM_TOOLS, guest_denied
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "p@example.org", "Pia")
    g.post("/app/api/usage", json={"usage": "privat"})
    uid = owner.get("/app/api/admin").json()["users"][0]["id"]
    gsvc, _ = svc.tenants.get(uid)
    assert PREMIUM_TOOLS <= guest_denied(gsvc)
    assert g.get("/app/api/premium/watch").status_code == 403
    assert "prem" not in g.get("/app/api/today").json()
    g.post("/app/api/premium/request")
    owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"})
    assert not (PREMIUM_TOOLS & guest_denied(gsvc))
    r = g.post("/app/api/premium/watch", json={"add": {"kind": "frist", "name": "Steuer", "end_date": "2099-05-31"}})
    assert r.status_code == 200 and r.json()["liste"][0]["name"] == "Steuer"
    assert g.post("/app/api/premium/watch", json={"add": {"kind": "probe", "name": "X"}}).status_code == 400
    iid = r.json()["liste"][0]["id"]
    assert g.post("/app/api/premium/watch", json={"id": iid, "done": True}).json()["liste"] == []
    d = g.get("/app/api/today").json()
    assert {"plan", "morgen", "fristen", "plaene", "gespart"} <= set(d["prem"])
    # Owner (Admin) hat es immer
    assert "prem" in owner.get("/app/api/today").json()


def test_usage_switch_wipes_data_keeps_login(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "w@example.org", "Wim")
    g.post("/app/api/usage", json={"usage": "schueler"})
    tenants = svc.tenants
    gs, _ = tenants.open(tenants.guest_folders()[0])
    gs.store.set("marker", "alt")
    assert g.post("/app/api/usage/switch", json={"usage": "premium", "confirm": "WECHSELN"}).status_code == 400
    assert g.post("/app/api/usage/switch", json={"usage": "beruf", "confirm": "ja"}).status_code == 400
    assert g.post("/app/api/usage/switch", json={"usage": "beruf", "confirm": "wechseln"}).json()["usage"] == "beruf"
    assert g.get("/app/api/me").json()["usage"] == "beruf"            # weiter angemeldet, neues Modul
    gs, _ = tenants.open(tenants.guest_folders()[0])
    assert gs.store.get("marker") is None                              # alte Daten weg
    assert owner.post("/app/api/usage/switch", json={"usage": "privat", "confirm": "WECHSELN"}).status_code == 400


def test_data_ack_once_and_versioned(svc, settings, monkeypatch):
    from app import legal
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "d@example.org", "Dana")
    assert g.get("/app/api/me").json()["data_ack"] is True            # Häkchen bei der Registrierung zählt
    r = g.get("/app/api/data_ack").json()
    assert r["ok"] and any("Gemini" in x["name"] for x in r["recipients"])
    monkeypatch.setattr(legal, "DATA_ACK_VERSION", "2099-01-01")      # neuer Empfänger -> neu bestätigen
    assert g.get("/app/api/me").json()["data_ack"] is False
    assert g.post("/app/api/chat", data={"text": "Hallo"}).status_code == 428
    assert g.post("/app/api/data_ack", json={"ok": False}).status_code == 400
    assert g.post("/app/api/data_ack", json={"ok": True}).json()["ok"]
    assert g.get("/app/api/me").json()["data_ack"] is True
    assert owner.get("/app/api/me").json()["data_ack"] is True          # Admin wird nicht gefragt


def test_app_sender_noreply_via_smtp_service(svc, settings, monkeypatch):
    """Eigener Absender (z. B. noreply@… über Brevo): geprüft, verschlüsselt gespeichert, für App-Mails genutzt."""
    from app import webapp
    owner, _ = _owner(svc, settings)
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "kunde@example.org", "Kim")
    logins, sent = [], []
    monkeypatch.setattr(webapp, "smtp_check", lambda h, p, u, pw: logins.append((h, p, u, pw)))
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append((user, pw, msg)))
    # unvollständig → Fehler, nichts gespeichert
    assert owner.post("/app/api/admin/services", json={"key": "absender", "host": "smtp-relay.brevo.com"}).status_code == 400
    assert a.post("/app/api/admin/services", json={"key": "absender"}).status_code in (401, 403)
    r = owner.post("/app/api/admin/services", json={"key": "absender", "host": "smtp-relay.brevo.com", "port": "587",
                                                    "user": "login@smtp-brevo.com", "password": "geheim-123",
                                                    "from": "noreply@ypa-beispiel.de", "name": "YPA"}).json()
    assert r["ok"] and logins == [("smtp-relay.brevo.com", 587, "login@smtp-brevo.com", "geheim-123")]
    view = r["services"]["absender"]
    assert view["on"] and view["from"] == "noreply@ypa-beispiel.de" and "password" not in view
    assert "geheim-123" not in str(svc.store.get(webapp.ADMIN_SVC_KEY))  # verschlüsselt
    # „Passwort vergessen“ geht jetzt auch ohne Gmail – über den eigenen Absender
    from fastapi.testclient import TestClient
    anon = TestClient(owner.app, base_url="https://testserver")
    assert anon.post("/app/api/password/forgot", json={"email": "kunde@example.org"}).status_code == 200
    user, pw, msg = sent[-1]
    assert (user, pw) == ("login@smtp-brevo.com", "geheim-123") and msg["To"] == "kunde@example.org"
    assert "noreply@ypa-beispiel.de" in msg["From"] and "YPA" in msg["From"]
    # falscher Port wird abgewiesen
    assert owner.post("/app/api/admin/services", json={"key": "absender", "host": "smtp.x.de", "port": "22", "user": "u",
                                                       "password": "p", "from": "noreply@x.de"}).status_code == 400


def test_rejected_signup_is_deleted_and_can_register_again(svc, settings):
    import os
    owner, _ = _owner(svc, settings)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Rio", "email": "rio@example.org", "password": PW, "accept": True, "birth": "1990-05-01"}
    assert g.post("/app/api/register", json=body).json()["pending"]
    uid = owner.get("/app/api/admin/pending").json()["pending"][0]["id"]
    folder = svc.tenants.folder_of(uid)
    svc.tenants.open(folder)
    assert owner.post("/app/api/admin/approve", json={"id": uid, "ok": False}).json()["approved"] is False
    assert not os.path.isdir(svc.tenants.path(folder))                              # Tresor gelöscht
    assert g.get("/app/api/register/status").json()["status"] == "abgelehnt"
    other = TestClient(owner.app, base_url="https://testserver")
    r = other.post("/app/api/login/password", json={"email": "rio@example.org", "password": PW})
    assert r.status_code == 400 and "nicht bestätigt" in r.json()["detail"]          # klare Meldung
    r = other.post("/app/api/login/password", json={"email": "rio@example.org", "password": "falsch123"})
    assert r.json()["detail"] == "E-Mail oder Passwort falsch."                     # ohne Passwort nichts verraten
    assert other.post("/app/api/register", json=body).json()["pending"]           # neues Konto geht
