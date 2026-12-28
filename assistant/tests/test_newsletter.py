"""Newsletter: Zustimmung mit Nachweis, Bestätigungs-Link, Admin-Vorschau/Test/Versand, Abmelden mit einem Klick."""
import re
import time

from app import legal
from app import newsletter as NL
from app import webapp
from tests.test_tenants import _guest, _owner


def _setup(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = []
    monkeypatch.setattr(webapp, "smtp_check", lambda *a: None)
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append(msg))
    assert owner.post("/app/api/admin/services", json={"key": "absender", "host": "mail.example.org", "port": "465",
                                                       "user": "support@example.org", "password": "geheim-123",
                                                       "from": "noreply@example.org", "name": "YPA"}).json()["ok"]
    svc.store.set(legal.KEY, {"name": "Test Anbieter", "address": "Weg 1\n12345 Ort", "email": "support@example.org"})
    return owner, sent


def test_newsletter_signup_confirm_send_unsubscribe(svc, settings, monkeypatch):
    owner, sent = _setup(svc, settings, monkeypatch)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "lena@example.org", "Lena Muster", mails=sent)
    assert g.get("/app/api/me").json()["newsletter"]["status"] == ""
    sent.clear()
    r = g.post("/app/api/newsletter", json={"on": True}).json()
    assert r["status"] == "pending"                                     # erst nach Klick auf den Link aktiv
    mail = sent[-1]
    assert mail["To"] == "lena@example.org" and "bestätige" in mail["Subject"]
    tok = re.search(r"bestaetigen\?t=([\w-]+)", mail.get_content()).group(1)
    assert owner.get(f"/newsletter/bestaetigen?t={tok}").status_code == 200
    assert g.get("/app/api/newsletter").json()["status"] == "on"
    entry = svc.store.get(NL.SUBS_KEY)[str(g.get("/app/api/me").json()["user_id"])]
    assert entry["via"] == "Profil" and entry["ok_at"]                  # Nachweis der Zustimmung
    # Admin: Übersicht, Vorschau, Test
    adm = owner.get("/app/api/admin/newsletter").json()
    assert adm["subs"] == 1 and adm["from"] == "newsletter@example.org" and adm["legal_ok"]
    did = adm["drafts"][0]["id"]
    pv = owner.post("/app/api/admin/newsletter", json={"action": "preview", "draft": did}).json()
    assert "Abbestellen" in pv["html"] or "abbestellen" in pv["html"]
    sent.clear()
    assert owner.post("/app/api/admin/newsletter", json={"action": "test", "draft": did, "to": "admin@example.org"}).json()["ok"]
    assert sent[-1]["Subject"].startswith("[Test]") and "newsletter@example.org" in sent[-1]["From"]
    # Versand an alle (schnell im Test)
    monkeypatch.setattr(NL, "PER_HOUR", 10**6)
    sent.clear()
    assert owner.post("/app/api/admin/newsletter", json={"action": "send", "draft": did}).json()["count"] == 1
    for _ in range(100):
        if not owner.get("/app/api/admin/newsletter").json()["queue"]:
            break
        time.sleep(0.05)
    m = next(x for x in sent if x["To"] == "lena@example.org")
    assert "List-Unsubscribe" in m and m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    body = m.get_body(("plain",)).get_content()
    assert "Hallo Lena" in body and "{" not in body
    adm = owner.get("/app/api/admin/newsletter").json()
    assert adm["drafts"][0]["sent"]["n"] == 1
    assert owner.post("/app/api/admin/newsletter", json={"action": "send", "draft": did}).status_code == 409
    # Abmelden mit einem Klick (ohne Login)
    url = re.search(r"<(.+?)>", m["List-Unsubscribe"]).group(1)
    t = url.split("t=")[1]
    assert owner.post(f"/newsletter/abmelden?t={t}").status_code == 200
    assert g.get("/app/api/newsletter").json()["status"] == "off"
    assert owner.get("/app/api/admin/newsletter").json()["subs"] == 0


def test_newsletter_checkbox_at_registration_and_ask(svc, settings, monkeypatch):
    owner, _ = _setup(svc, settings, monkeypatch)
    from datetime import timedelta
    now = svc.now()
    NL.subscribe(svc.store, 99, now, "Registrierung", confirmed=True)
    assert NL.status(svc.store, 99) == "on" and NL.active(svc.store) == [99]
    # Hinweis in der App: neue Konten erst nach 7 Tagen, danach nie wieder
    old = (now - timedelta(days=8)).isoformat()
    assert not NL.should_ask(svc.store, 5, now.isoformat(), now)
    assert NL.should_ask(svc.store, 5, old, now)
    NL.mark_asked(svc.store, 5, now)
    assert not NL.should_ask(svc.store, 5, old, now)
    # Admin bekommt keinen Newsletter, Nicht-Abonnenten keinen Versand
    assert owner.post("/app/api/newsletter", json={"on": True}).status_code == 400
    assert owner.get("/newsletter/abmelden?t=falsch").status_code == 404


def test_register_flag_is_stored(svc, settings, monkeypatch):
    from fastapi.testclient import TestClient

    from tests.test_tenants import PW
    owner, sent = _setup(svc, settings, monkeypatch)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Neu", "email": "neu@example.org", "password": PW, "accept": True, "birth": "1990-05-01",
            "newsletter": True, "invite": owner.post("/app/api/invite").json()["code"]}
    assert g.post("/app/api/register", json=body).status_code == 412       # E-Mail per Code bestätigen
    code = re.search(r"\b(\d{6})\b", sent[-1].get_content())[1]
    assert g.post("/app/api/register", json={**body, "code": code}).status_code == 200
    e = svc.store.get(NL.SUBS_KEY)[str(g.get("/app/api/me").json()["user_id"])]
    assert e["via"] == "Registrierung" and e["st"] == "on"                 # Code = Adresse bestätigt
    h = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "ohne@example.org", "Ohne", mails=sent)
    assert h.get("/app/api/newsletter").json()["status"] == ""             # ohne Häkchen: nichts


def test_drafts_render_cleanly():
    d = NL.drafts()
    assert d and all(x["subject"] and "{" not in x["subject"] for x in d)
    s, text, page = NL.render(d[0], "Max Mustermann", "https://app.example/app/", "https://u", "https://i",
                              "https://p", "Anbieter")
    assert "Max" in text and "app.example" in text and "{" not in text and "Newsletter abbestellen" in page
