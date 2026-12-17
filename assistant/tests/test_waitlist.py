"""Warteliste: eintragen ohne Konto, bestätigen, einladen, austragen."""
import re
from datetime import timedelta

from fastapi.testclient import TestClient

from tests.test_tenants import _guest, _owner


def _setup(svc, settings, monkeypatch):
    from app import webapp
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    sent = []
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append(msg))
    svc.gmail = Gmail("ypa@example.org", "pw")
    return owner, TestClient(owner.app, base_url="https://testserver"), sent


def _link(msg, path):
    return re.search(re.escape(path) + r"\?t=\S+", msg.get_content()).group(0)


def test_waitlist_signup_confirm_invite_and_leave(svc, settings, monkeypatch):
    owner, anon, sent = _setup(svc, settings, monkeypatch)
    assert "Auf die Warteliste" in anon.get("/warteliste").text
    # Häkchen fehlt / Adresse falsch → Formular mit Hinweis
    assert anon.post("/warteliste", data={"email": "lea@example.org"}).status_code == 400
    assert anon.post("/warteliste", data={"email": "kein-mail", "ok": "1"}).status_code == 400
    r = anon.post("/warteliste", data={"name": "Lea", "email": "Lea@Example.org", "use": "schule", "ok": "1"})
    assert r.status_code == 200 and "Fast geschafft" in r.text
    assert sent[-1]["To"] == "lea@example.org" and "bestätige" in sent[-1]["Subject"]
    # doppelt eintragen → kein zweiter Eintrag
    anon.post("/warteliste", data={"email": "lea@example.org", "ok": "1"})
    adm = owner.get("/app/api/admin/waitlist").json()
    assert adm["total"] == 1 and adm["unconfirmed"] == 1 and adm["waiting"] == 0
    assert adm["link"].endswith("/warteliste")
    # Bestätigen → Platz 1 + „Du bist dabei“-Mail
    ok = anon.get(_link(sent[-1], "/warteliste/ok"))
    assert "Platz 1" in ok.text and "Warteliste" in sent[-1]["Subject"]
    assert owner.get("/app/api/admin").json()["waitlist"] == 1
    # zweite Person, bestätigt
    anon.post("/warteliste", data={"email": "max@example.org", "ok": "1"})
    anon.get(_link(sent[-1], "/warteliste/ok"))
    # die nächste einladen → Lea (zuerst eingetragen) bekommt einen Code, mit dem sie sich anmelden kann
    r = owner.post("/app/api/admin/waitlist/invite", json={"next": 1}).json()
    assert r["sent"] == 1 and r["invited"] == 1 and r["waiting"] == 1
    mail = sent[-1]
    assert mail["To"] == "lea@example.org" and "frei" in mail["Subject"]
    code = re.search(r"Einladungscode: ([A-Z0-9]{4}-[A-Z0-9]{4})", mail.get_content()).group(1)
    before = len(sent)
    g = _guest(owner.app, code, "lea@example.org", "Lea", sent)
    assert g.get("/app/api/me").status_code == 200
    assert len(sent) == before + 1 and "Konto bestätigen" in sent[-1]["Subject"]   # E-Mail-Code bei der Anmeldung
    # Max trägt sich aus
    leave = _link(sent[before - 2], "/warteliste/austragen")
    t = leave.split("t=")[1]
    assert "Austragen" in anon.get(f"/warteliste/austragen?t={t}").text
    assert "ausgetragen" in anon.post("/warteliste/austragen", data={"t": t}).text
    assert owner.get("/app/api/admin/waitlist").json()["total"] == 1
    # nur der Admin sieht die Liste
    assert g.get("/app/api/admin/waitlist").status_code == 403


def test_waitlist_spam_and_cleanup(svc, settings, monkeypatch):
    from app import waitlist as WL
    owner, anon, sent = _setup(svc, settings, monkeypatch)
    # Bot füllt das versteckte Feld → nichts gespeichert, keine Mail
    anon.post("/warteliste", data={"email": "bot@example.org", "ok": "1", "website": "x"})
    assert WL.admin_view(svc)["total"] == 0 and not sent
    # unbestätigte Einträge verschwinden nach 30 Tagen
    tok, _ = WL.add(svc, "old@example.org")
    d = svc.store.get(WL.KEY)
    d[tok]["at"] = (svc.now() - timedelta(days=31)).isoformat(timespec="seconds")
    svc.store.set(WL.KEY, d)
    assert WL.admin_view(svc)["total"] == 0
    # ohne Postfach: Eintrag bleibt, Admin bekommt den Code zum Weitergeben
    from app.integrations.gmail import Gmail
    svc.gmail = Gmail("", "")
    assert "Du stehst auf der Liste" in anon.post("/warteliste", data={"email": "ohne@example.org", "ok": "1"}).text
    tok = WL.find_email(svc, "ohne@example.org")
    r = owner.post("/app/api/admin/waitlist/invite", json={"ids": [tok]}).json()
    assert r["sent"] == 0 and r["manual"][0]["email"] == "ohne@example.org" and r["manual"][0]["code"]
    # Datenschutz erwähnt die Warteliste
    assert "Warteliste" in anon.get("/datenschutz").text
