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
    assert r.status_code == 200 and sent[-1]["To"] == "papa@example.org"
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
    assert conf["To"] == "papa@example.org" and "Abo-ID" in conf.get_content()
    fid = re.search(r"Abo-ID: (\S+)", conf.get_content())[1]
    assert anon.get(link).status_code == 404                                             # Link verbraucht
    c = svc.store.get("pay_consents")[-1]
    assert c["payer"]["email"] == "papa@example.org" and "erziehungsberechtigt" in c["texts"]["adult"]
    # Kündigen mit der E-Mail der Eltern und der Abo-ID
    r = anon.post("/kuendigen", data={"name": "Pia Papa", "email": "papa@example.org", "sub": fid})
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
    sid = api(step="setup", type="card").json()["id"]
    mid = api(step="save", setup_token=sid).json()["id"]
    assert api(step="buy", method_id=mid, name="Mia").status_code == 400        # Zustimmungen fehlen
    r = api(step="buy", method_id=mid, name="Mia Mama", parent=True, agb=True, waiver=True)
    assert r.status_code == 200, r.text
    assert pp.charges[-1][1] == "10.00"                                          # Pro, von den Eltern bezahlt
    assert t.get("/app/api/me").json()["pro"]["active"]
    assert sent[-1]["To"] == "mama@example.org" and "Abo-Nummer" in sent[-1].get_content()
    assert api(step="setup", type="card").status_code == 404                     # Link verbraucht
    # das Kind kann die Zahlungsmittel der Eltern nicht ändern
    assert t.post("/app/api/pay/methods/delete", json={"id": mid}).status_code == 403
    assert TestClient(owner.app).get("/eltern/zahlen?t=falsch").status_code == 404
