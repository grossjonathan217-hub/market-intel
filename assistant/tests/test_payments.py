"""PayPal-Abo, Zustimmungen, Kündigen, Rechtstexte und Gemini-Umschaltung – PayPal/Google werden nachgebildet."""
import pytest

from app import aikey, legal, paypal
from tests.test_tenants import _guest, _owner

PROVIDER = {"name": "Max Muster", "address": "Musterweg 1\n12345 Musterstadt", "email": "kontakt@example.org",
            "small_business": True}


class FakePayPal:
    def __init__(self):
        self.subs, self.cancelled, self.plans = {}, [], 0

    async def call(self, root, method, path, json=None, creds=None):
        if path == "/v1/catalogs/products":
            return {"id": "PROD-1"}
        if path == "/v1/billing/plans":
            self.plans += 1
            assert json["payment_preferences"]["setup_fee"]["value"] == "50.00"
            assert json["billing_cycles"][0]["pricing_scheme"]["fixed_price"]["value"] == "20.00"
            return {"id": "P-PLAN1"}
        sid = path.split("/")[4]
        if path.endswith("/cancel"):
            self.cancelled.append(sid)
            self.subs[sid]["status"] = "CANCELLED"
            return {}
        if sid not in self.subs:
            raise paypal.PayPalError("Bei PayPal nicht gefunden.")
        return self.subs[sid]


@pytest.fixture
def pp(monkeypatch):
    f = FakePayPal()
    monkeypatch.setattr(paypal, "_call", f.call)
    return f


def _setup_shop(owner):
    r = owner.post("/app/api/admin/pay/connect", json={"client_id": "A" * 40, "secret": "S" * 40, "mode": "sandbox"})
    assert r.status_code == 200 and r.json()["paypal"]["ready"]
    assert "secret" not in r.json()["paypal"]
    assert owner.post("/app/api/admin/provider", json=PROVIDER).status_code == 200


def test_checkout_needs_setup_and_consent(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "k@example.org", "Kim")
    assert not g.get("/app/api/pay/config").json()["ready"]          # noch nichts eingerichtet
    owner.post("/app/api/admin/pay/connect", json={"client_id": "A" * 40, "secret": "S" * 40})
    assert not g.get("/app/api/pay/config").json()["ready"]          # Anbieter-Angaben fehlen noch
    assert owner.post("/app/api/admin/provider", json={**PROVIDER, "address": ""}).status_code == 400
    owner.post("/app/api/admin/provider", json=PROVIDER)
    cfg = g.get("/app/api/pay/config").json()
    assert cfg["ready"] and cfg["plan_id"] == "P-PLAN1" and cfg["client_id"] == "A" * 40
    assert "S" * 40 not in str(svc.store.get("paypal"))                # Secret nur verschlüsselt
    assert g.post("/app/api/admin/pay/connect", json={"client_id": "x" * 40, "secret": "y" * 40}).status_code == 403
    # ohne alle drei Häkchen keine Zahlung
    assert g.post("/app/api/pay/consent", json={"agb": True, "waiver": True}).status_code == 400
    folder = svc.tenants.guest_folders()[0]
    pp.subs["I-ABCDEF123"] = {"status": "ACTIVE", "plan_id": "P-PLAN1", "custom_id": folder,
                              "billing_info": {"next_billing_time": "2099-02-01T10:00:00Z"}}
    assert g.post("/app/api/pay/confirm", json={"subscription_id": "I-ABCDEF123"}).status_code == 400
    assert g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True}).status_code == 200
    rec = svc.store.get("pay_consents")[-1]
    assert rec["agb_version"] == legal.AGB_VERSION and "Widerrufsrecht" in rec["texts"]["waiver"]


def test_paid_subscription_unlocks_and_cancel_keeps_until_end(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "z@example.org", "Zoe")
    g2 = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "w@example.org", "Wim")
    folder = svc.tenants.folder_of(g.get("/app/api/me").json()["user_id"])
    pp.subs["I-ZOE0000001"] = {"status": "ACTIVE", "plan_id": "P-PLAN1", "custom_id": folder,
                               "billing_info": {"next_billing_time": "2099-02-01T10:00:00Z"}}
    for c in (g, g2):
        c.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    # fremdes Abo kann nicht übernommen werden
    assert g2.post("/app/api/pay/confirm", json={"subscription_id": "I-ZOE0000001"}).status_code == 403
    r = g.post("/app/api/pay/confirm", json={"subscription_id": "I-ZOE0000001"})
    assert r.status_code == 200 and r.json()["premium"]["active"] and r.json()["premium"]["until"] == "2099-02-01"
    me = g.get("/app/api/me").json()
    assert me["limit"]["unlimited"] and me["sub"]["status"] == "ACTIVE"
    msgs = " ".join(m["text"] for m in g.get("/app/api/messages").json()["messages"])
    assert "Premium ist aktiv" in msgs and "Widerrufsrechts" in msgs
    # kündigen: bei PayPal beendet, Premium bleibt bis zum bezahlten Ende
    r = g.post("/app/api/pay/cancel")
    assert r.status_code == 200 and pp.cancelled == ["I-ZOE0000001"]
    assert r.json()["premium"]["active"] and "Kündigung bestätigt" in r.json()["message"]
    assert g.get("/app/api/me").json()["sub"]["cancelled"]
    assert g2.post("/app/api/pay/cancel").status_code == 404


def test_expired_period_is_renewed_or_ends_via_paypal(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "r@example.org", "Rio")
    g.post("/app/api/usage", json={"usage": "premium"})
    folder = svc.tenants.guest_folders()[0]
    pp.subs["I-RIO0000001"] = {"status": "ACTIVE", "plan_id": "P-PLAN1", "custom_id": folder,
                               "billing_info": {"next_billing_time": "2099-03-01T10:00:00Z"}}
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    g.post("/app/api/pay/confirm", json={"subscription_id": "I-RIO0000001"})
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = "2000-01-01"                                 # Zeitraum abgelaufen
    svc.store.set("premium_accounts", allp)
    me = g.get("/app/api/me").json()                                     # fragt PayPal: verlängert
    assert not me["locked"] and me["premium"]["until"] == "2099-03-01"
    pp.subs["I-RIO0000001"] = {**pp.subs["I-RIO0000001"], "status": "SUSPENDED"}   # Zahlung fehlgeschlagen
    allp = svc.store.get("premium_accounts")
    allp[folder].update(until="2000-01-01", checked=None)
    svc.store.set("premium_accounts", allp)
    assert g.get("/app/api/me").json()["locked"]


def test_legal_pages_show_provider(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    assert "eingetragen" in owner.get("/impressum").text
    owner.post("/app/api/admin/provider", json=PROVIDER)
    for path in ("/impressum", "/agb", "/widerruf"):
        t = owner.get(path).text
        assert "Max Muster" in t, path
    assert "§ 19 UStG" in owner.get("/agb").text and "Muster-Widerrufsformular" in owner.get("/widerruf").text
    owner.post("/app/api/admin/provider", json={**PROVIDER, "name": "<script>x</script>"})
    assert "<script>x" not in owner.get("/impressum").text


def test_gemini_paid_switch_only_after_key_and_billing(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)

    async def ok(key):
        return key.startswith("AIza")
    monkeypatch.setattr(aikey, "verify", ok)
    assert aikey.current("FREE") == "FREE"
    assert owner.post("/app/api/admin/gemini", json={"on": True}).status_code == 400     # noch kein Schlüssel
    assert owner.post("/app/api/admin/gemini", json={"key": "B" * 39}).status_code == 400  # Google lehnt ab
    r = owner.post("/app/api/admin/gemini", json={"key": "AIza" + "x" * 35, "on": True})
    assert r.status_code == 400                                         # Abrechnung nicht bestätigt
    r = owner.post("/app/api/admin/gemini", json={"key": "AIza" + "x" * 35, "billing": True, "on": True})
    assert r.status_code == 200 and r.json()["gemini"]["mode"] == "kostenpflichtig"
    assert aikey.current("FREE") == "AIza" + "x" * 35
    assert svc.llm.api_key == "AIza" + "x" * 35
    assert "AIza" not in str(svc.store.get("gemini_paid"))              # verschlüsselt gespeichert
    owner.post("/app/api/admin/gemini", json={"on": False})
    assert aikey.current("FREE") == "FREE"
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "q@example.org", "Quinn")
    assert g.post("/app/api/admin/gemini", json={"on": True}).status_code == 403


def test_premium_support_priority(svc, settings, monkeypatch):
    import asyncio as _a

    async def no_wait(*_a2, **_k):
        return None
    owner, sent = _owner(svc, settings)
    free = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "f@example.org", "Fred")
    prem = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "p@example.org", "Pia")
    free.post("/app/api/usage", json={"usage": "privat"})
    prem.post("/app/api/usage", json={"usage": "premium"})              # Test läuft = Premium aktiv
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    assert free.post("/app/api/feedback", data={"kind": "idee", "text": "Dunkler Modus bitte"},
                     files=[("files", ("s.png", png, "image/png"))]).status_code == 200
    # individuelle Einrichtung nur mit Premium
    assert free.post("/app/api/feedback", data={"kind": "einrichtung", "text": "Bitte mein Smart Home verbinden"},
                     files=[("files", ("s.png", png, "image/png"))]).status_code == 403
    monkeypatch.setattr(_a, "sleep", no_wait)
    r = prem.post("/app/api/feedback", data={"kind": "einrichtung", "text": "Bitte mein Smart Home verbinden"})
    assert r.status_code == 200 and r.json()["priority"]                 # ohne Screenshot erlaubt
    assert any("PREMIUM" in m["text"] and "30 Min" in m["text"] for m in sent)
    items = owner.get("/app/api/admin/feedback").json()["items"]
    assert items[0]["name"] == "Pia" and items[0]["priority"]           # Premium ganz oben
    assert not items[1]["priority"]


def test_premium_end_keeps_account_and_offers_modules(svc, settings):
    owner, _ = _owner(svc, settings)
    # a) nur Premium gewählt: nach Ablauf kostenloses Modul wählen – ohne Konto zu löschen
    a = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "a@example.org", "Ana")
    a.post("/app/api/usage", json={"usage": "premium"})
    fa = svc.tenants.folder_of(a.get("/app/api/me").json()["user_id"])
    allp = svc.store.get("premium_accounts")
    allp[fa]["until"] = "2000-01-01"
    svc.store.set("premium_accounts", allp)
    assert a.get("/app/api/me").json()["locked"]
    assert a.post("/app/api/usage", json={"usage": "privat"}).status_code == 200
    me = a.get("/app/api/me").json()
    assert not me["locked"] and me["usage"] == "privat" and not me["premium_ended"]
    assert a.get("/app/api/todos").status_code == 200
    assert a.post("/app/api/usage", json={"usage": "beruf"}).status_code == 409   # freie Module bleiben fest
    # b) Privat + Premium-Test: Modul bleibt, nach Ablauf einmal nachfragen
    b = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b@example.org", "Ben")
    b.post("/app/api/usage", json={"usage": "schueler"})
    assert b.post("/app/api/premium/trial").status_code == 200
    me = b.get("/app/api/me").json()
    assert me["usage"] == "schueler" and me["premium"]["active"] and not me["premium_ended"]
    fb = svc.tenants.folder_of(me["user_id"])
    allp = svc.store.get("premium_accounts")
    allp[fb]["until"] = "2000-01-01"
    svc.store.set("premium_accounts", allp)
    me = b.get("/app/api/me").json()
    assert not me["locked"] and me["usage"] == "schueler" and me["premium_ended"]
    assert b.post("/app/api/premium/ended").json()["ok"]
    assert not b.get("/app/api/me").json()["premium_ended"]
