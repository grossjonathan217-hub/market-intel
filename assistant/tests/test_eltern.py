"""E-Mail-Codes (Anmeldung, Passwort ändern, Konto löschen) und Eltern, die für ihr minderjähriges Kind bezahlen."""
import re

from fastapi.testclient import TestClient

from app import webapp
from app.integrations.gmail import Gmail
from tests.test_payments import _reg, _setup_shop, pp  # noqa: F401 – Fixture
from tests.test_tenants import PW, _guest, _owner


def _mail_on(svc, monkeypatch):
    sent = []
    svc.gmail = Gmail("app@example.org", "pw")
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda u, pw, msg: sent.append(msg))
    return sent


def _code(msg) -> str:
    return re.search(r"\b(\d{6})\b", msg.get_content())[1]


def _link(msg) -> str:
    return re.search(r"(/eltern/zahlen\?t=\S+)", msg.get_content())[1]


def test_codes_for_register_password_and_delete(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = _mail_on(svc, monkeypatch)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Ina", "email": "ina@example.org", "password": PW, "accept": True, "birth": "1990-05-01",
            "invite": owner.post("/app/api/invite").json()["code"]}
    r = g.post("/app/api/register", json=body)
    assert r.status_code == 412 and "in•••@example.org" in r.json()["detail"]     # Code geschickt, noch kein Konto
    assert sent[-1]["To"] == "ina@example.org" and "Konto bestätigen" in sent[-1]["Subject"]
    assert not svc.store.query("SELECT id FROM app_users WHERE email = ?", ("ina@example.org",))
    assert g.post("/app/api/register", json={**body, "code": "000000"}).status_code == 400  # falscher Code
    assert g.post("/app/api/register", json={**body, "code": _code(sent[-1])}).status_code == 200
    # Passwort ändern: erst Passwort richtig, dann Code
    pw = {"current": PW, "new": "neues1234"}
    assert g.post("/app/api/account/password", json={**pw, "current": "falsch123"}).status_code == 400
    n = len(sent)
    assert g.post("/app/api/account/password", json=pw).status_code == 412 and len(sent) == n + 1
    assert "Passwort ändern" in sent[-1]["Subject"]
    assert g.post("/app/api/account/password", json={**pw, "code": _code(sent[-1])}).status_code == 200
    # Konto löschen: auch mit Code
    assert g.post("/app/api/account/delete", json={"password": "neues1234"}).status_code == 412
    assert "Konto löschen" in sent[-1]["Subject"]
    code = _code(sent[-1])
    assert g.post("/app/api/account/delete", json={"password": "neues1234", "code": code}).status_code == 200
    assert not svc.store.query("SELECT id FROM app_users WHERE email = ?", ("ina@example.org",))


def test_no_codes_without_mail_setup(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "o@example.org", "Ole")
    assert g.post("/app/api/account/password", json={"current": PW, "new": "neues1234"}).status_code == 200


def _teen(owner, sent, svc, usage="schueler"):
    y = svc.now().year
    t, r = _reg(owner.app, "teen@example.org", "Tom", f"{y - 17}-01-01", owner.post("/app/api/invite").json()["code"],
                parent_email="mama@example.org")
    if r.status_code == 412:  # gleiche Angaben nochmal, jetzt mit dem Code aus der Mail
        body = {**_reg.last, "code": _code(sent[-1])}
        r = t.post("/app/api/register", json=body)
    assert r.status_code == 200, r.text
    t.post("/app/api/usage", json={"usage": usage})
    return t


def test_parents_unlock_free_before_launch(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = _mail_on(svc, monkeypatch)
    t = _teen(owner, sent, svc)
    assert any(m["To"] == "mama@example.org" and "nutzt jetzt YPA" in m["Subject"] for m in sent)  # kurze Info
    c = t.get("/app/api/pay/config").json()
    assert not c["adult"] and c["parent_email"] == "mama@example.org"
    assert t.post("/app/api/pay/parent", json={"plan": "premium", "email": "teen@example.org"}).status_code == 400
    r = t.post("/app/api/pay/parent", json={"plan": "premium", "email": "papa@example.org"})
    assert r.status_code == 400 and "festgelegt" in r.json()["detail"]          # Eltern-Adresse ist fest
    r = t.post("/app/api/pay/parent", json={"plan": "premium"})
    assert r.status_code == 200 and sent[-1]["To"] == "mama@example.org"
    link = _link(sent[-1])
    anon = TestClient(owner.app, base_url="https://testserver")
    page = anon.get(link)
    assert page.status_code == 200 and "Tom" in page.text and "freischalten" in page.text
    tok = link.split("t=")[1]
    assert anon.post("/eltern/zahlen", data={"t": tok, "name": "Pia"}).status_code == 400   # Häkchen fehlen
    r = anon.post("/eltern/zahlen", data={"t": tok, "name": "Pia Papa", "parent": "1", "agb": "1"})
    assert r.status_code == 200 and "aktiv" in r.text
    assert t.get("/app/api/me").json()["premium"]["active"]
    conf = sent[-1]
    assert conf["To"] == "mama@example.org" and "Abo-ID" in conf.get_content()
    fid = re.search(r"Abo-ID: (\S+)", conf.get_content())[1]
    assert anon.get(link).status_code == 404                                             # Link verbraucht
    c = svc.store.get("pay_consents")[-1]
    assert c["payer"]["email"] == "mama@example.org" and "erziehungsberechtigt" in c["texts"]["adult"]
    # Kündigen mit der E-Mail der Eltern und der Abo-ID
    r = anon.post("/kuendigen", data={"name": "Pia Papa", "email": "mama@example.org", "sub": fid})
    assert "gekündigt" in r.text
    assert not t.get("/app/api/me").json()["premium"]["active"]


def test_parents_pay_with_paypal(svc, settings, monkeypatch, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    owner.post("/app/api/admin/settings", json={"free_upgrades": False})
    sent = _mail_on(svc, monkeypatch)
    t = _teen(owner, sent, svc)
    assert t.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True}).status_code == 403
    assert t.post("/app/api/pay/parent", json={"plan": "pro", "email": "mama@example.org"}).status_code == 200
    link = _link(sent[-1])
    tok = link.split("t=")[1]
    anon = TestClient(owner.app, base_url="https://testserver")
    page = anon.get(link)
    assert "paypal.com/sdk" in page.text and "paypal.com" in page.headers["content-security-policy"]
    api = lambda **b: anon.post("/eltern/zahlen/api", json={"t": tok, **b})  # noqa: E731
    assert api(step="setup", type="card").status_code == 400                      # Eltern: nur PayPal (ab 18)
    assert "card-fields" not in page.text
    sid = api(step="setup", type="paypal").json()["id"]
    mid = api(step="save", setup_token=sid).json()["id"]
    assert api(step="buy", method_id=mid, name="Mia").status_code == 400        # Zustimmungen fehlen
    n0 = len(sent)
    r = api(step="buy", method_id=mid, name="Mia Mama", parent=True, agb=True, waiver=True)
    assert r.status_code == 200, r.text
    assert [m["To"] for m in sent[n0:]] == ["mama@example.org"]                 # Bestätigung nur an die Eltern
    assert pp.charges[-1][1] == "7.00"                                           # Schüler-Pro (−30 %), von den Eltern bezahlt
    assert t.get("/app/api/me").json()["pro"]["active"]
    assert sent[-1]["To"] == "mama@example.org" and "Abo-Nummer" in sent[-1].get_content()
    assert api(step="setup", type="paypal").status_code == 404                   # Link verbraucht
    assert svc.store.get("pay_consents")[-1]["payer"]["paypal"]                  # Nachweis mit PayPal-Konto
    # das Kind kann die Zahlungsmittel der Eltern nicht ändern
    assert t.post("/app/api/pay/methods/delete", json={"id": mid}).status_code == 403
    assert TestClient(owner.app).get("/eltern/zahlen?t=falsch").status_code == 404


def test_parent_address_rules_and_change(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    sent = _mail_on(svc, monkeypatch)
    t = _teen(owner, sent, svc)
    y = svc.now().year
    body = lambda **k: {"name": "Sam", "email": "sam@example.org", "password": PW, "accept": True,  # noqa: E731
                        "birth": f"{y - 16}-03-03", "invite": owner.post("/app/api/invite").json()["code"], **k}
    g = TestClient(owner.app, base_url="https://testserver")
    r = g.post("/app/api/register", json=body(parent_email="x@trashmail.de"))
    assert r.status_code == 400 and "Wegwerf" in r.json()["detail"]
    r = g.post("/app/api/register", json=body(parent_email="teen@example.org"))      # Adresse eines Kontos unter 18
    assert r.status_code == 400 and "unter 18" in r.json()["detail"]
    r = g.post("/app/api/register", json=body(parent_email="mama@example.org"))      # Geschwister: gleiche Eltern ok
    assert r.status_code in (200, 412)
    # Eltern-Adresse ändern: nur mit Code an die bisherige Eltern-Adresse
    r = t.post("/app/api/parent/email", json={"email": "neu@example.org"})
    assert r.status_code == 412 and "bisherige Eltern-Adresse" in r.json()["detail"]
    assert sent[-1]["To"] == "mama@example.org" and "Eltern-Adresse ändern" in sent[-1]["Subject"]
    code = _code(sent[-1])
    assert t.post("/app/api/parent/email", json={"email": "neu@example.org", "code": "111111"}).status_code == 400
    r = t.post("/app/api/parent/email", json={"email": "neu@example.org", "code": code})
    assert r.status_code == 200 and t.get("/app/api/pay/config").json()["parent_email"] == "neu@example.org"
    import time
    for _ in range(200):  # Info-Mail geht im Hintergrund raus – kurz darauf warten (bis 10 s)
        if any(m["To"] == "neu@example.org" for m in sent):
            break
        time.sleep(0.05)
    assert any(m["To"] == "neu@example.org" for m in sent)


def test_adult_buy_activates_and_mails_cancel_number(svc, settings, monkeypatch, pp):
    """Mit PayPal: Kauf schaltet sofort frei (kein Admin nötig), die E-Mail enthält die Abo-Nummer zum Kündigen."""
    from tests.test_payments import _add_method
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    owner.post("/app/api/admin/settings", json={"free_upgrades": False})
    sent = _mail_on(svc, monkeypatch)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "ada@example.org", "Ada", mails=sent)
    mid = _add_method(g, "paypal").json()["method"]["id"]
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    r = g.post("/app/api/pay/buy", json={"method_id": mid})
    assert r.status_code == 200 and r.json()["premium"]["active"]                 # sofort aktiv
    m = sent[-1]
    assert m["To"] == "ada@example.org" and r.json()["number"] in m["Subject"]
    assert r.json()["number"] in m.get_body(("plain",)).get_content() and "Verträge hier kündigen" in m.get_body(("plain",)).get_content()


def test_code_resume_after_reload(svc, settings, monkeypatch):
    """App lädt nach dem Wechsel in die Mail-App neu: Code mit Ticket eingeben, ohne das Formular neu auszufüllen."""
    owner, _ = _owner(svc, settings)
    sent = _mail_on(svc, monkeypatch)
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Udo", "email": "udo@example.org", "password": PW, "accept": True, "birth": "1990-05-01",
            "invite": owner.post("/app/api/invite").json()["code"]}
    r = g.post("/app/api/register", json=body)
    t = r.headers["X-Code-Ticket"]
    assert r.status_code == 412 and t and "5 Minuten" in sent[-1].get_content()
    assert g.post("/app/api/code/resume", json={"ticket": "falsch", "code": "123456"}).status_code == 410
    assert g.post("/app/api/code/resume", json={"ticket": t, "code": "000000"}).status_code == 400   # falscher Code
    assert g.post("/app/api/code/resume", json={"ticket": t, "code": _code(sent[-1])}).status_code == 200
    assert svc.store.query("SELECT id FROM app_users WHERE email = ?", ("udo@example.org",))
    assert g.post("/app/api/code/resume", json={"ticket": t, "code": _code(sent[-1])}).status_code == 410  # verbraucht
