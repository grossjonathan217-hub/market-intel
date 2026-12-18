"""Passkeys (WebAuthn) und E-Mail-Code bei Anmeldung auf einem neuen Gerät."""
import base64
import hashlib
import json
import re

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import passkey
from tests.test_tenants import PW, _guest, _owner

ORIGIN, RP = "https://testserver", "testserver"


def _b(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _cb(x) -> bytes:  # Mini-CBOR-Schreiber für den Test
    def head(mt, n):
        if n < 24:
            return bytes([mt << 5 | n])
        for ai, ln in ((24, 1), (25, 2), (26, 4)):
            if n < 1 << (8 * ln):
                return bytes([mt << 5 | ai]) + n.to_bytes(ln, "big")
    if isinstance(x, int):
        return head(0, x) if x >= 0 else head(1, -1 - x)
    if isinstance(x, bytes):
        return head(2, len(x)) + x
    if isinstance(x, str):
        return head(3, len(x.encode())) + x.encode()
    if isinstance(x, dict):
        return head(5, len(x)) + b"".join(_cb(k) + _cb(v) for k, v in x.items())
    raise TypeError


class FakeKey:
    def __init__(self):
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.cid = b"cred-" + hashlib.sha256(str(id(self)).encode()).digest()[:12]
        self.count = 0

    def _cd(self, typ, chal, origin=ORIGIN):
        return json.dumps({"type": typ, "challenge": chal, "origin": origin}).encode()

    def create(self, opts, origin=ORIGIN):
        n = self.priv.public_key().public_numbers()
        cose = _cb({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        ad = (hashlib.sha256(opts["rp"]["id"].encode()).digest() + bytes([0x45]) + (0).to_bytes(4, "big")
              + bytes(16) + len(self.cid).to_bytes(2, "big") + self.cid + cose)
        att = _cb({"fmt": "none", "attStmt": {}, "authData": ad})
        return {"id": _b(self.cid), "rawId": _b(self.cid), "type": "public-key",
                "response": {"clientDataJSON": _b(self._cd("webauthn.create", opts["challenge"], origin)),
                             "attestationObject": _b(att)}}

    def get(self, opts, origin=ORIGIN):
        self.count += 1
        ad = hashlib.sha256(opts["rpId"].encode()).digest() + bytes([0x05]) + self.count.to_bytes(4, "big")
        cd = self._cd("webauthn.get", opts["challenge"], origin)
        sig = self.priv.sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": _b(self.cid), "rawId": _b(self.cid), "type": "public-key",
                "response": {"clientDataJSON": _b(cd), "authenticatorData": _b(ad), "signature": _b(sig),
                             "userHandle": ""}}


def test_passkey_register_and_login(svc, settings):
    svc.settings.public_base_url = ORIGIN
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "pk@example.org", "Pia")
    key = FakeKey()
    assert g.post("/app/api/passkey/register/options", json={"password": "falsch123"}).status_code == 400
    o = g.post("/app/api/passkey/register/options", json={"password": PW}).json()
    assert o["publicKey"]["rp"]["id"] == RP
    # Falsche Adresse wird abgelehnt
    bad = g.post("/app/api/passkey/register/verify", json={"id": o["id"], "cred": key.create(o["publicKey"], "https://evil.example")})
    assert bad.status_code == 400
    o = g.post("/app/api/passkey/register/options", json={"password": PW}).json()
    assert g.post("/app/api/passkey/register/verify", json={"id": o["id"], "cred": key.create(o["publicKey"])}).json()["ok"]
    sec = g.get("/app/api/security").json()
    assert len(sec["passkeys"]) == 1 and sec["twofa"]
    # Anmelden auf einem neuen Gerät mit Passkey
    anon = TestClient(owner.app, base_url="https://testserver")
    lo = anon.post("/app/api/passkey/login/options").json()
    assert anon.post("/app/api/passkey/login/verify", json={"id": lo["id"], "cred": key.get(lo["publicKey"])}).json()["ok"]
    assert anon.get("/app/api/me").json()["name"] == "Pia"
    # Challenge nur einmal gültig
    assert anon.post("/app/api/passkey/login/verify", json={"id": lo["id"], "cred": key.get(lo["publicKey"])}).status_code == 400
    # Fremder Schlüssel mit gleicher ID: Signatur falsch
    other = FakeKey()
    other.cid = key.cid
    lo = anon.post("/app/api/passkey/login/options").json()
    assert anon.post("/app/api/passkey/login/verify", json={"id": lo["id"], "cred": other.get(lo["publicKey"])}).status_code == 400
    # Löschen -> geht nicht mehr
    pid = g.get("/app/api/security").json()["passkeys"][0]["id"]
    assert g.post("/app/api/passkey/delete", json={"id": pid}).json()["ok"]
    lo = anon.post("/app/api/passkey/login/options").json()
    assert anon.post("/app/api/passkey/login/verify", json={"id": lo["id"], "cred": key.get(lo["publicKey"])}).status_code == 400


def test_new_device_needs_mail_code(svc, settings, monkeypatch):
    from app import webapp
    from app.integrations.gmail import Gmail
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "neu@example.org", "Nele")
    assert g.get("/app/api/me").status_code == 200
    body = {"email": "neu@example.org", "password": PW}
    sent = []
    monkeypatch.setattr(webapp, "MAIL_SEND", lambda user, pw, msg: sent.append(msg))
    svc.gmail = Gmail("ypa@example.org", "pw")
    # Bekanntes Gerät: kein Code
    g.post("/app/api/logout")
    assert g.post("/app/api/login/password", json=body).status_code == 200 and not sent
    # Neues Gerät: Code per Mail
    fresh = TestClient(owner.app, base_url="https://testserver")
    r = fresh.post("/app/api/login/password", json=body)
    assert r.status_code == 412 and "Neues Gerät" in r.json()["detail"]
    code = re.search(r"\b(\d{6})\b", sent[-1].get_content()).group(1)
    wrong = "000000" if code != "000000" else "111111"
    assert fresh.post("/app/api/login/password", json={**body, "code": wrong}).status_code == 400
    assert fresh.post("/app/api/login/password", json={**body, "code": code}).status_code == 200
    fresh.post("/app/api/logout")
    n = len(sent)
    assert fresh.post("/app/api/login/password", json=body).status_code == 200 and len(sent) == n  # jetzt bekannt
    # Abschalten nur mit Passwort
    assert g.post("/app/api/security/twofa", json={"on": False, "password": "falsch123"}).status_code == 400
    assert not g.post("/app/api/security/twofa", json={"on": False, "password": PW}).json()["twofa"]
    third = TestClient(owner.app, base_url="https://testserver")
    assert third.post("/app/api/login/password", json=body).status_code == 200


def test_cbor_and_rejects_garbage():
    assert passkey.cbor_decode(_cb({1: -7, "a": b"x"}))[0] == {1: -7, "a": b"x"}
    try:
        passkey.register_verify({"response": {"clientDataJSON": "", "attestationObject": ""}}, "c", ORIGIN, RP)
        raise AssertionError
    except passkey.PasskeyError:
        pass
