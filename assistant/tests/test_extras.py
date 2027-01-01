"""Geburtstag, wichtige E-Mails auf „Heute“, mehrere Chats, Pro-Erweiterungen und Schutz beim Webseiten-Abruf."""
import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import brain
from tests.test_payments import _add_method, _setup_shop, all_texts, pp  # noqa: F401 – Fixture
from tests.test_tenants import PW, _owner


def _reg(owner, email, name, birth, usage=None, mails=None):
    g = TestClient(owner.app, base_url="https://testserver")
    code = owner.post("/app/api/invite").json()["code"]
    body = {"name": name, "email": email, "password": PW, "invite": code, "accept": True, "birth": birth}
    r = g.post("/app/api/register", json=body)
    if r.status_code == 412 and mails:  # E-Mail-Versand eingerichtet: erst den Code aus der Mail eingeben
        import re
        r = g.post("/app/api/register", json={**body, "code": re.search(r"\b(\d{6})\b", mails[-1].get_content())[1]})
    assert r.status_code == 200, r.text
    if usage:
        g.post("/app/api/usage", json={"usage": usage})
    return g


def test_birthday_greeting_on_today_and_in_chat(svc, settings):
    owner, _ = _owner(svc, settings)
    today = svc.now().date()
    g = _reg(owner, "b@example.org", "Bea Beispiel", f"{today.year - 20}-{today:%m-%d}", "beruf")
    d = g.get("/app/api/today").json()
    assert d["birthday"] == {"name": "Bea", "age": 20}
    g.get("/app/api/today")
    msgs = [t for t in all_texts(g) if "Geburtstag" in t]
    assert len(msgs) == 1 and "20. Geburtstag, Bea" in msgs[0]                 # nur einmal gratuliert
    other = _reg(owner, "c@example.org", "Cem", "1990-01-01" if f"{today:%m-%d}" != "01-01" else "1990-02-02",
                 "beruf")
    assert other.get("/app/api/today").json()["birthday"] is None


def test_important_mails_on_today_can_be_ticked_off(svc, settings):
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "m@example.org", "Mo", "1990-05-01", "beruf")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    gsvc.gmail = Gmail("mo@example.org", "app-pw")
    gsvc.store.set("mail_important", {"ts": svc.now().isoformat(), "list": [
        {"uid": "11", "from": "Schule", "subject": "Elternabend", "kurz": "Termin bestätigen"},
        {"uid": "12", "from": "Bank", "subject": "Neue Rechnung", "kurz": "Zahlung fällig"}]})
    d = g.get("/app/api/today").json()
    assert [m["uid"] for m in d["mails"]["list"]] == ["11", "12"]
    assert g.post("/app/api/mails/done", json={"uid": "11"}).status_code == 200
    assert [m["uid"] for m in g.get("/app/api/today").json()["mails"]["list"]] == ["12"]


def test_multiple_chats_new_switch_delete(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "c2@example.org", "Cleo", "1990-05-01", "beruf")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    first = g.get("/app/api/messages").json()["chat"]
    gsvc.store.add_message("user", "Rezept für Pfannkuchen?")
    gsvc.store.add_message("model", "Klar: Mehl, Milch, Eier …")
    new = g.post("/app/api/chats/new").json()["id"]
    assert new != first and g.get("/app/api/messages").json()["messages"] == []
    assert g.post("/app/api/chats/new").json()["id"] == new                       # leerer Chat bleibt
    gsvc.store.add_message("user", "Wie wird das Wetter?")
    assert [h["text"] for h in gsvc.store.history()] == ["Wie wird das Wetter?"]  # KI sieht nur diesen Chat
    lst = g.get("/app/api/chats").json()
    assert lst["current"] == new and lst["chats"][0]["title"] == "Wie wird das Wetter?"
    assert any(c["title"] == "Rezept für Pfannkuchen?" for c in lst["chats"])
    assert g.post("/app/api/chats/switch", json={"id": first}).status_code == 200
    assert "Pfannkuchen" in g.get("/app/api/messages").json()["messages"][-2]["text"]
    r = g.post("/app/api/chats/delete", json={"id": first}).json()
    assert r["deleted"] >= 2 and r["current"] != first
    assert all(c["id"] != first for c in g.get("/app/api/chats").json()["chats"])
    assert g.post("/app/api/chats/switch", json={"id": first}).status_code == 404


def test_pro_plan_buy_extras_limits_and_upgrade(svc, settings, pp):  # noqa: F811
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _reg(owner, "p@example.org", "Pia", "1990-05-01", "schueler")
    uid = g.get("/app/api/me").json()["user_id"]
    gsvc, _ = svc.tenants.get(uid)
    from app.tenants import guest_denied, tier
    me = g.get("/app/api/me").json()
    # seit 2027 wird das alte Pro nicht mehr angeboten (nur Kostenlos/Pro = früheres Premium); der Kauf-Weg bleibt technisch erhalten
    assert not me["pro"]["available"] and me["pro"]["name"] == "Schüler-Pro" and not me["pro"]["active"]
    assert "add_ai_routine" in guest_denied(gsvc) and not me["limit"].get("unlimited")
    mid = _add_method(g, "card").json()["method"]["id"]
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "pro"})
    r = g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"})
    assert r.status_code == 200, r.text
    assert pp.charges[-1][1] == "7.00"                                   # Schülerpreis (−30 %)
    me = g.get("/app/api/me").json()
    assert me["pro"]["active"] and not me["premium"]["active"] and me["limit"]["unlimited"]
    assert tier(svc, gsvc) == "pro" and me["sub"]["plan"] == "pro"
    denied = guest_denied(gsvc)
    assert "add_ai_routine" not in denied and "start_background_task" not in denied
    assert "watch_webpage" in denied                                            # nicht im Schüler-Pro
    assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"}).status_code == 409
    assert g.post("/app/api/premium/trial").status_code == 409                  # Test nicht neben Pro
    # Monatsabbuchung für Pro: 7 € (Schülerpreis)
    folder = svc.tenants.folder_of(uid)
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = svc.now().date().isoformat()
    svc.store.set("premium_accounts", allp)
    assert asyncio.run(svc.run_billing()) == {"ok": 1}
    assert pp.charges[-1][1] == "7.00"
    # Wechsel zu Premium: ungenutzter Pro-Monat wird angerechnet
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "premium"})
    r = g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "premium"})
    assert r.status_code == 200, r.text
    assert 7.0 <= float(pp.charges[-1][1]) < 14.0                           # Schüler-Premium 14 € minus Pro-Rest
    me = g.get("/app/api/me").json()
    assert me["premium"]["active"] and not me["pro"]["active"] and tier(svc, gsvc) == "premium"
    assert "watch_webpage" not in guest_denied(gsvc)                            # Premium: alle Extras
    assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"}).status_code in (400, 409)


def test_premium_module_cannot_buy_pro_and_support_order(svc, settings, pp):  # noqa: F811
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    prem = _reg(owner, "q@example.org", "Quinn", "1990-05-01", "premium")
    mid = _add_method(prem, "paypal").json()["method"]["id"]
    prem.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "pro"})
    assert prem.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"}).status_code == 400
    pro = _reg(owner, "r@example.org", "Rik", "1990-05-01", "beruf")
    mid2 = _add_method(pro, "paypal").json()["method"]["id"]
    pro.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "pro"})
    assert pro.post("/app/api/pay/buy", json={"method_id": mid2, "plan": "pro"}).status_code == 200
    free = _reg(owner, "s@example.org", "Sam", "1990-05-01", "beruf")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    for c in (free, pro):  # Kostenlos & Pro: Support per E-Mail (Adresse aus dem Impressum), nicht in der App
        r = c.post("/app/api/feedback", data={"kind": "frage", "text": "Wie geht das bitte?"},
                   files=[("files", ("s.png", png, "image/png"))])
        assert r.status_code == 403 and "E-Mail" in r.json()["detail"], r.text
    prem.post("/app/api/premium/trial")
    r = prem.post("/app/api/feedback", data={"kind": "frage", "text": "Premium fragt etwas"})
    assert r.status_code == 200 and r.json()["level"] == "premium"
    items = owner.get("/app/api/admin/feedback").json()["items"]
    assert [i["name"] for i in items] == ["Quinn"]                                # nur Premium direkt in der App


def test_read_url_blocks_internal_addresses():
    for url in ("http://127.0.0.1:8765/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/",
                "http://[::1]/", "file:///etc/passwd"):
        with pytest.raises(brain.BlockedURL):
            asyncio.run(brain.read_url(url))



def test_read_url_pins_public_ip_and_caps_size():
    import httpx
    # Netzwerk-Schicht selbst lehnt interne Ziele ab – auch wenn die Vorab-Prüfung umgangen würde (DNS-Rebinding)
    async def direct():
        async with brain.safe_client(5) as c:
            await c.get("http://127.0.0.1:9/")
    with pytest.raises(brain.BlockedURL):
        asyncio.run(direct())
    # Riesenseiten werden nur bis zur Grenze gelesen, normale Seiten bleiben vollständig lesbar
    big = b"<html><title>Gross</title><body>" + b"x " * (brain.MAX_PAGE_BYTES)
    def handler(req):
        body = big if req.url.path == "/big" else "<html><title>Rezept</title><p>Mehl, Zucker, Eier</p></html>".encode()
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=body)
    async def run(path):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await brain.read_url("https://seite.example" + path, client=c)
    small = asyncio.run(run("/rezept"))
    assert small["title"] == "Rezept" and "Zucker" in small["text"] and not small["gekürzt"]
    r = asyncio.run(run("/big"))
    assert r["title"] == "Gross" and r["gekürzt"]


def test_pro_morning_brief_for_guest(svc, settings, pp):  # noqa: F811
    from app import pro
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _reg(owner, "t@example.org", "Tom", "1990-05-01", "beruf")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    gsvc.store.add_todo("Müll rausbringen", svc.now().date().isoformat())
    now = svc.now().replace(hour=6, minute=45)
    asyncio.run(pro.tick(svc, gsvc, now))
    assert not any("Guten Morgen" in t for t in all_texts(g))  # ohne Pro
    mid = _add_method(g, "paypal").json()["method"]["id"]
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "pro"})
    assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"}).status_code == 200
    asyncio.run(pro.tick(svc, gsvc, now))
    asyncio.run(pro.tick(svc, gsvc, now + timedelta(minutes=1)))
    briefs = [t for t in all_texts(g) if "Guten Morgen" in t]
    assert len(briefs) == 1 and "Müll rausbringen" in briefs[0] and "Küchendienst" not in briefs[0]
    assert isinstance(now, datetime)


def test_pro_to_premium_and_back_keeps_data(svc, settings, pp):  # noqa: F811
    """Schüler-Pro → Premium (Pro endet automatisch) → Premium endet → Schüler kostenlos → wieder Schüler-Pro."""
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _reg(owner, "u@example.org", "Uli", "1990-05-01", "schueler")
    uid = g.get("/app/api/me").json()["user_id"]
    gsvc, _ = svc.tenants.get(uid)
    gsvc.store.add_todo("Referat vorbereiten", None)
    mid = _add_method(g, "paypal").json()["method"]["id"]
    for plan in ("pro", "premium"):
        g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": plan})
        assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": plan}).status_code == 200
    me = g.get("/app/api/me").json()
    assert me["premium"]["active"] and not me["pro"]["active"] and me["usage"] == "schueler"
    # Premium kündigen und auslaufen lassen
    assert g.post("/app/api/pay/cancel").status_code == 200
    folder = svc.tenants.folder_of(uid)
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = (svc.now().date() - timedelta(days=1)).isoformat()
    svc.store.set("premium_accounts", allp)
    me = g.get("/app/api/me").json()
    assert not me["premium"]["active"] and not me["locked"] and me["usage"] == "schueler"
    assert not me["limit"].get("unlimited")                                     # wieder kostenlos
    gsvc, _ = svc.tenants.get(uid)
    assert any(t["text"] == "Referat vorbereiten" for t in gsvc.store.open_todos())  # Daten sind noch da
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "pro"})
    assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "pro"}).status_code == 200
    me = g.get("/app/api/me").json()
    assert me["pro"]["active"] and me["pro"]["name"] == "Schüler-Pro" and pp.charges[-1][1] == "7.00"


def test_admin_today_mails_connect_in_app(svc, settings, monkeypatch):
    from app import webapp
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    svc.gmail = Gmail("", "")
    assert owner.get("/app/api/today").json()["mails"] == {"setup": True, "list": []}
    async def bad(self, limit=10):
        raise OSError("login failed")
    monkeypatch.setattr(Gmail, "unread", bad)
    r = owner.post("/app/api/admin/mail", json={"user": "chef@example.org", "password": "abcd efgh ijkl mnop"})
    assert r.status_code == 400 and not svc.gmail.configured
    async def ok(self, limit=10):
        return [{"uid": "7", "from": "Schule <s@example.org>", "subject": "Zeugnis", "text": "bitte unterschreiben"}]
    monkeypatch.setattr(Gmail, "unread", ok)
    r = owner.post("/app/api/admin/mail", json={"user": "chef@example.org", "password": "abcd efgh ijkl mnop"})
    assert r.status_code == 200 and svc.gmail.user == "chef@example.org" and svc.gmail.password == "abcdefghijklmnop"
    assert "abcdefghijklmnop" not in str(svc.store.get(webapp.ADMIN_MAIL_KEY))   # nur verschlüsselt gespeichert
    svc.gmail = Gmail("", "")
    webapp.apply_admin_mail(svc)                                                 # nach Neustart wieder da
    assert svc.gmail.user == "chef@example.org"
    svc.store.set("mail_important", {"ts": svc.now().isoformat(), "list": []})
    m = owner.get("/app/api/today").json()["mails"]
    assert m["list"] == [] and not m["pending"] and not m.get("setup")            # „Keine wichtigen …“
    mails = []
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda u, pw, msg: mails.append(msg))
    g = _reg(owner, "w@example.org", "Wim", "1990-05-01", "beruf", mails)
    assert "Konto bestätigen" in mails[0]["Subject"]
    assert g.get("/app/api/today").json()["mails"]["setup"]                       # Gast: eigenes Postfach
    assert g.post("/app/api/admin/mail", json={"off": True}).status_code in (403, 400)
    assert owner.post("/app/api/admin/mail", json={"off": True}).json()["ok"]
    assert owner.get("/app/api/today").json()["mails"]["setup"]


def test_admin_services_connect_in_app(svc, settings, monkeypatch):
    from app import webapp
    from app.integrations.govee import Govee
    from app.integrations.icloud_calendar import ICloudCalendar
    from app.integrations.untis import Untis
    from app.integrations.weather import Weather
    owner, _ = _owner(svc, settings)

    async def names(self):
        return ["Privat", "Schule"]

    async def tt(self, start, end=None):
        return []

    async def devs(self, refresh=False):
        return [{"deviceName": "Schreibtisch"}]

    async def loc(self, city=None):
        return {"name": "Köln"}
    monkeypatch.setattr(ICloudCalendar, "calendar_names", names)
    monkeypatch.setattr(Untis, "timetable", tt)
    monkeypatch.setattr(Govee, "devices", devs)
    monkeypatch.setattr(Weather, "locate", loc)
    r = owner.post("/app/api/admin/services", json={"key": "kalender", "user": "me@example.org",
                                                    "password": "abcd-efgh-ijkl-mnop"})
    assert r.status_code == 200, r.text
    assert svc.calendar.configured and svc.settings.icloud_user == "me@example.org"
    assert r.json()["services"]["kalender"]["calendars"] == "Privat, Schule"
    assert owner.post("/app/api/admin/services", json={"key": "stundenplan", "server": "https://nessa.webuntis.com/x",
                                                      "school": "gym", "user": "u", "password": "p"}).status_code == 200
    assert svc.untis.configured and svc.settings.untis_server == "nessa.webuntis.com"
    assert owner.post("/app/api/admin/services", json={"key": "licht", "apikey": "govee-key-1234567"}).status_code == 200
    assert svc.govee.api_key == "govee-key-1234567"
    assert owner.post("/app/api/admin/services", json={"key": "ort", "city": "koeln", "stop": "Dom/Hbf",
                                                      "school_stop": "Neumarkt"}).status_code == 200
    assert (svc.settings.home_city, svc.settings.home_stop, svc.settings.school_stop) == ("Köln", "Dom/Hbf", "Neumarkt")
    raw = str(svc.store.get(webapp.ADMIN_SVC_KEY))
    assert "abcd-efgh" not in raw and "govee-key-1234567" not in raw                  # nur verschlüsselt
    view = owner.get("/app/api/admin/services").json()
    assert "password" not in str(view) and view["licht"]["lamps"] == "Schreibtisch"
    # Neustart: Einstellungen kommen aus dem Speicher zurück
    webapp._ENV_DEFAULTS.clear()
    import dataclasses
    svc.settings = dataclasses.replace(svc.settings, icloud_user="", untis_user="", govee_api_key="", home_city="")
    webapp.apply_admin_services(svc)
    assert svc.settings.icloud_user == "me@example.org" and svc.govee.api_key == "govee-key-1234567"
    # Trennen fällt auf die Server-Einstellung zurück
    assert owner.post("/app/api/admin/services", json={"key": "licht", "off": True}).status_code == 200
    assert not svc.govee.configured
    # Gäste bekommen davon nichts
    g = _reg(owner, "x@example.org", "Xa", "1990-05-01", "beruf")
    assert g.get("/app/api/admin/services").status_code in (400, 403)
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    assert getattr(gsvc.calendar, "local", False) and gsvc.settings.home_stop == ""  # eigener App-Kalender and gsvc.settings.school_stop == ""


def test_inbox_view_and_marking_important(svc, settings, monkeypatch):
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "ib@example.org", "Ida", "1990-05-01", "beruf")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    gsvc.gmail = Gmail("ida@example.org", "app-pw")
    calls = []

    async def inbox(self, limit=40):
        calls.append(1)
        return [{"uid": "3", "from": "Bank <b@example.org>", "subject": "Rechnung", "date": "", "seen": False},
                {"uid": "2", "from": "Shop", "subject": "Versand", "date": "", "seen": True}]

    async def read(self, uid):
        return {"uid": uid, "from": "Shop", "subject": "Versand", "date": "", "text": "Paket kommt morgen"}
    monkeypatch.setattr(Gmail, "inbox", inbox)
    monkeypatch.setattr(Gmail, "read", read)
    gsvc.store.set("mail_important", {"ts": svc.now().isoformat(), "list": [
        {"uid": "3", "from": "Bank", "subject": "Rechnung", "kurz": "Zahlung"}]})
    box = g.get("/app/api/mails/inbox").json()["mails"]
    assert [(m["uid"], m["important"], m["from"]) for m in box] == [("3", True, "Bank"), ("2", False, "Shop")]
    g.get("/app/api/mails/inbox")
    assert len(calls) == 1                                                     # 2 Minuten gemerkt
    assert g.get("/app/api/mails/read", params={"uid": "2"}).json()["text"] == "Paket kommt morgen"
    # Selbst als wichtig markieren -> steht auf „Heute“
    assert g.post("/app/api/mails/pin", json={"uid": "2", "on": True, "from": "Shop", "subject": "Versand"}).json()["ok"]
    assert [m["uid"] for m in g.get("/app/api/today").json()["mails"]["list"]] == ["3", "2"]
    # KI-Vorschlag abwählen -> verschwindet von „Heute“
    g.post("/app/api/mails/pin", json={"uid": "3", "on": False})
    assert [m["uid"] for m in g.get("/app/api/today").json()["mails"]["list"]] == ["2"]
    # Abhaken einer selbst markierten Mail nimmt die Markierung weg
    g.post("/app/api/mails/done", json={"uid": "2"})
    assert g.get("/app/api/today").json()["mails"]["list"] == []
    assert g.get("/app/api/mails/read", params={"uid": "x;1"}).status_code == 400


def test_today_layout_keeps_chosen_cards(svc, settings):
    """Heute anpassen: „Für dich“-Auswahl (show) wird gespeichert und bereinigt."""
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "h@example.org", "Hanna", "1990-05-01", "beruf")
    r = g.post("/app/api/settings", json={"today_layout": {"order": ["Wetter"], "hidden": [], "show": ["Listen", "E-Mails", 5]}})
    assert r.status_code == 200
    tl = g.get("/app/api/me").json()["settings"]["today_layout"]
    assert tl["show"] == ["Listen", "E-Mails"] and tl["order"] == ["Wetter"]
