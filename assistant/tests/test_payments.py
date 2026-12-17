"""PayPal-Abo, Zustimmungen, Kündigen, Rechtstexte und Gemini-Umschaltung – PayPal/Google werden nachgebildet."""
import pytest

from app import aikey, legal, paypal
from tests.test_tenants import _guest, _owner

PROVIDER = {"name": "Max Muster", "address": "Musterweg 1\n12345 Musterstadt", "email": "kontakt@example.org",
            "small_business": True}


class FakePayPal:
    def __init__(self):
        self.subs, self.cancelled, self.plans = {}, [], 0
        self.setups, self.tokens, self.declined, self.charges, self.voided, self.refunds, self.deleted = \
            {}, {}, set(), [], [], [], []

    async def vault(self, method, path, json, rid):
        import itertools
        n = next(self._ids) if hasattr(self, "_ids") else None
        if n is None:
            self._ids = itertools.count(1)
            n = next(self._ids)
        if path == "/v3/vault/setup-tokens":
            sid = f"SETUP{n}"
            self.setups[sid] = json["payment_source"]
            return {"id": sid}
        if path == "/v3/vault/payment-tokens":
            sid = json["payment_source"]["token"]["id"]
            src = self.setups[sid]
            tid = f"TOK{n}"
            if "card" in src:
                card = self.next_card if hasattr(self, "next_card") else {"brand": "VISA", "last_digits": "4242",
                                                                         "expiry": "2030-05"}
                self.tokens[tid] = "card"
                return {"id": tid, "customer": {"id": "CUST1"}, "payment_source": {"card": card}}
            self.tokens[tid] = "paypal"
            return {"id": tid, "customer": {"id": "CUST1"}, "payment_source": {"paypal": {"email_address": "kunde@example.org"}}}
        if method == "DELETE" and path.startswith("/v3/vault/payment-tokens/"):
            self.deleted.append(path.rsplit("/", 1)[1])
            return {}
        if path == "/v2/checkout/orders":
            src = json["payment_source"]
            tid = (src.get("card") or src.get("paypal"))["vault_id"]
            if tid in self.declined:
                raise paypal.PayPalDeclined("abgelehnt")
            amt = json["purchase_units"][0]["amount"]["value"]
            if json["intent"] == "AUTHORIZE":
                return {"id": f"O{n}", "status": "COMPLETED", "purchase_units": [{"payments": {"authorizations": [
                    {"id": f"AUTH{n}", "status": "CREATED"}]}}]}
            self.charges.append((tid, amt, rid))
            return {"id": f"O{n}", "status": "COMPLETED", "purchase_units": [{"payments": {"captures": [
                {"id": f"CAP{n}", "status": "COMPLETED"}]}}]}
        if path.endswith("/void"):
            self.voided.append(path)
            return {}
        if path.startswith("/v2/payments/captures/"):
            self.refunds.append((path.split("/")[4], json["amount"]["value"]))
            return {"status": "COMPLETED"}
        return None

    async def call(self, root, method, path, json=None, creds=None, rid=None):
        if path.startswith(("/v3/", "/v2/")):
            return await self.vault(method, path, json, rid)
        if path == "/v1/catalogs/products":
            return {"id": "PROD-1"}
        if path == "/v1/billing/plans":
            self.plans += 1
            assert "setup_fee" not in json["payment_preferences"]                  # keine Einrichtungsgebühr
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
    msgs = " ".join(all_texts(g))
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


def _reg(app, email, name, birth, invite, **more):
    from fastapi.testclient import TestClient
    from tests.test_tenants import PW
    c = TestClient(app, base_url="https://testserver")
    _reg.last = {"name": name, "email": email, "password": PW, "invite": invite, "accept": True, "birth": birth, **more}
    r = c.post("/app/api/register", json=_reg.last)
    return c, r


def test_age_rules_from_16(svc, settings):
    import re as _re
    owner, _ = _owner(svc, settings)
    inv = lambda: owner.post("/app/api/invite").json()["code"]  # noqa: E731
    y = svc.now().year
    _, r = _reg(owner.app, "kid@example.org", "Kid", f"{y - 14}-01-01", inv())
    assert r.status_code == 400 and "16" in r.json()["detail"]             # unter 16: nein
    _, r = _reg(owner.app, "x@example.org", "X", "", inv())
    assert r.status_code == 400                                            # Geburtsdatum Pflicht
    _, r = _reg(owner.app, "teen@example.org", "Tom", f"{y - 17}-01-01", inv())
    assert r.status_code == 400 and "Elternteil" in r.json()["detail"]     # unter 18: Eltern-E-Mail Pflicht
    _, r = _reg(owner.app, "teen@example.org", "Tom", f"{y - 17}-01-01", inv(), parent_email="teen@example.org")
    assert r.status_code == 400                                            # nicht die eigene Adresse
    teen, r = _reg(owner.app, "teen@example.org", "Tom", f"{y - 17}-01-01", inv(), parent_email="mama@example.org")
    assert r.status_code == 200
    assert svc.store.get("app_ages")[str(teen.get("/app/api/me").json()["user_id"])]["pmail"] == "mama@example.org"
    me = teen.get("/app/api/me").json()
    assert not me["age"]["needs_parent"] and not me["age"]["too_young"] and not me["age"]["adult"]
    assert teen.get("/app/api/todos").status_code == 200                  # ab 16 ohne Eltern-Zustimmung
    teen.post("/app/api/usage", json={"usage": "schueler"})
    assert teen.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True}).status_code in (403, 503)
    assert not teen.get("/app/api/pay/config").json()["adult"]
    # altes Konto einer 14-Jährigen (vor der Regel ab 16): ruht, Daten laden/löschen geht
    uid = teen.get("/app/api/me").json()["user_id"]
    ages = svc.store.get("app_ages")
    ages[str(uid)]["birth"] = f"{y - 14}-01-01"
    svc.store.set("app_ages", ages)
    assert teen.get("/app/api/me").json()["age"]["too_young"]
    assert teen.get("/app/api/todos").status_code == 423
    assert teen.post("/app/api/chat", json={"text": "hi"}).status_code == 423
    assert teen.get("/app/api/account/export").status_code == 200
    # altes Konto ohne Geburtsdatum: einmal nachtragen, danach fest
    old = _guest(owner.app, inv(), "old@example.org", "Olaf")
    uid = old.get("/app/api/me").json()["user_id"]
    ages = svc.store.get("app_ages")
    ages.pop(str(uid))
    svc.store.set("app_ages", ages)
    assert old.get("/app/api/todos").status_code == 428
    assert old.post("/app/api/account/birth", json={"birth": "1980-02-02"}).status_code == 200
    assert old.post("/app/api/account/birth", json={"birth": "2000-02-02"}).status_code == 409
    assert old.get("/app/api/todos").status_code == 200


def test_public_cancel_page_without_login(svc, settings, pp):
    from fastapi.testclient import TestClient
    owner, sent = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "c@example.org", "Cleo")
    folder = svc.tenants.folder_of(g.get("/app/api/me").json()["user_id"])
    pp.subs["I-CLEO000001"] = {"status": "ACTIVE", "plan_id": "P-PLAN1", "custom_id": folder,
                               "billing_info": {"next_billing_time": "2099-02-01T10:00:00Z"}}
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    g.post("/app/api/pay/confirm", json={"subscription_id": "I-CLEO000001"})
    anon = TestClient(owner.app, base_url="https://testserver")
    page = anon.get("/kuendigen").text
    assert "jetzt kündigen" in page and "Art der Kündigung" in page
    r = anon.post("/kuendigen", data={"name": "Cleo", "email": "C@example.org", "art": "ordentlich"})
    assert r.status_code == 200 and "gekündigt" in r.text and "01.02.2099" in r.text
    assert pp.cancelled == ["I-CLEO000001"]
    # unbekannte Adresse: trotzdem Eingang bestätigen und Admin informieren
    r = anon.post("/kuendigen", data={"name": "Nobody", "email": "no@example.org", "art": "außerordentlich",
                                      "grund": "Umzug"})
    assert r.status_code == 200 and "eingegangen" in r.text
    assert svc.store.get("cancel_requests")[-1]["status"] == "eingegangen"
    assert any("Kündigung über die Webseite" in m["text"] for m in sent)
    assert "kuendigen" in owner.get("/agb").text and "Verträge hier kündigen" in owner.get("/impressum").text


def test_root_redirects_to_app(svc, settings, pp):
    from fastapi.testclient import TestClient
    owner, _ = _owner(svc, settings)
    r = TestClient(owner.app, base_url="https://testserver").get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"


def test_public_withdraw_page_two_steps(svc, settings, pp):
    from fastapi.testclient import TestClient
    owner, sent = _owner(svc, settings)
    anon = TestClient(owner.app, base_url="https://testserver")
    assert "Vertrag widerrufen" in anon.get("/widerrufen").text
    r = anon.post("/widerrufen", data={"step": "pruefen", "name": "Wim", "email": "W@example.org"})
    assert r.status_code == 200 and "Widerruf bestätigen" in r.text and not svc.store.get("withdraw_requests")
    assert anon.post("/widerrufen", data={"step": "ok", "name": "", "email": "x"}).status_code == 400
    r = anon.post("/widerrufen", data={"step": "ok", "name": "Wim", "email": "W@example.org", "sub": "I-1"})
    assert r.status_code == 200 and "eingegangen" in r.text and "w@example.org" in r.text
    rec = svc.store.get("withdraw_requests")[-1]
    assert rec["email"] == "w@example.org" and rec["sub"] == "I-1"
    assert any("Widerruf über die Webseite" in m["text"] for m in sent)
    assert "/widerrufen" in owner.get("/widerruf").text and "/widerrufen" in owner.get("/agb").text


def test_admin_refund(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "r2@example.org", "Rita")
    uid = g.get("/app/api/me").json()["user_id"]
    folder = svc.tenants.folder_of(uid)
    pp.subs["I-RITA000001"] = {"status": "ACTIVE", "plan_id": "P-PLAN1", "custom_id": folder,
                               "billing_info": {"next_billing_time": "2099-02-01T10:00:00Z"}}
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    g.post("/app/api/pay/confirm", json={"subscription_id": "I-RITA000001"})
    refunds = []
    orig = pp.call

    async def call(root, method, path, json=None, creds=None, rid=None):
        if "/transactions" in path:
            return {"transactions": [{"id": "TX1", "status": "COMPLETED", "time": "2026-12-01T10:00:00Z",
                                      "amount_with_breakdown": {"gross_amount": {"value": "20.00"}}}]}
        if path.startswith("/v1/payments/sale/"):
            refunds.append((path.split("/")[4], json["amount"]["total"]))
            return {"state": "completed"}
        return await orig(root, method, path, json, creds, rid)
    paypal._call = call
    info = owner.get(f"/app/api/admin/refund/{uid}").json()
    assert info["in_withdrawal"] and info["suggest"] == 20.0                # am selben Tag: alles zurück
    assert g.post("/app/api/admin/refund", json={"id": uid, "amount": "5"}).status_code == 403
    r = owner.post("/app/api/admin/refund", json={"id": uid, "amount": "13,33"})
    assert r.status_code == 200 and refunds == [("TX1", "13.33")]
    assert pp.cancelled == ["I-RITA000001"]
    me = g.get("/app/api/me").json()
    assert not me["premium"]["active"]
    assert any("Widerruf bearbeitet" in t for t in all_texts(g))


def test_inactive_accounts_warned_then_deleted(svc, settings):
    import asyncio as _a
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "i@example.org", "Ida")
    uid = g.get("/app/api/me").json()["user_id"]
    svc.store.execute("UPDATE app_sessions SET last_seen = ? WHERE user_id = ?", ("2000-01-01T00:00", uid))
    assert _a.run(svc.cleanup_inactive()) == 0                              # erst warnen
    assert str(uid) in svc.store.get("inactive_warned")
    assert _a.run(svc.cleanup_inactive()) == 1                              # dann löschen
    assert not svc.store.query("SELECT 1 FROM app_users WHERE id = ?", (uid,))


def test_telegram_notes_without_names(svc, settings, pp):
    owner, sent = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "t@example.org", "Theodora")
    g.post("/app/api/usage", json={"usage": "premium"})
    g.post("/app/api/premium/request")
    assert not any("Theodora" in m["text"] for m in sent)



def _add_method(g, kind="paypal"):
    sid = g.post("/app/api/pay/methods/setup", json={"type": kind}).json()["id"]
    r = g.post("/app/api/pay/methods/save", json={"setup_token": sid})
    return r


def test_payment_methods_saved_and_checked(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "m@example.org", "Mo")
    r = _add_method(g, "paypal")
    assert r.status_code == 200 and r.json()["method"]["ok"] is True          # 1 € reserviert + freigegeben
    assert r.json()["method"]["label"].startswith("PayPal · ku•••@")
    assert len(pp.voided) == 1 and not pp.charges                              # nichts abgebucht
    r = _add_method(g, "card")
    m = r.json()["method"]
    assert m["ok"] and m["label"] == "Visa •••• 4242 · 05/30" and not m["default"]
    pp.next_card = {"brand": "AMEX", "last_digits": "0005", "expiry": "2030-01"}
    r = _add_method(g, "card")
    assert r.status_code == 400 and "Visa" in r.json()["detail"]               # nur Visa/Mastercard
    ms = g.get("/app/api/pay/methods").json()["methods"]
    assert [x["ok"] for x in ms] == [True, True]
    card = ms[1]["id"]
    pp.declined.add(card)
    r = g.post("/app/api/pay/methods/check", json={"id": card})
    assert r.json()["method"]["ok"] is False                                   # nicht belastbar
    assert g.post("/app/api/pay/methods/default", json={"id": card}).status_code == 200
    assert g.post("/app/api/pay/methods/delete", json={"id": card}).status_code == 200
    assert card in pp.deleted
    # Minderjährige können keine Zahlungsmittel hinterlegen
    from tests.test_payments import _reg
    y = svc.now().year
    t, _ = _reg(owner.app, "t17@example.org", "Teo", f"{y - 17}-01-01", owner.post("/app/api/invite").json()["code"],
                parent_email="eltern@example.org")
    assert t.post("/app/api/pay/methods/setup", json={"type": "paypal"}).status_code == 403


def test_buy_with_saved_method_and_monthly_billing(svc, settings, pp):
    import asyncio as _a
    from datetime import date, timedelta
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "b2@example.org", "Bea")
    uid = g.get("/app/api/me").json()["user_id"]
    folder = svc.tenants.folder_of(uid)
    mid = _add_method(g, "card").json()["method"]["id"]
    assert g.post("/app/api/pay/buy", json={"method_id": mid}).status_code == 400   # erst zustimmen
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    r = g.post("/app/api/pay/buy", json={"method_id": mid})
    assert r.status_code == 200 and r.json()["premium"]["active"]
    assert pp.charges[-1][1] == "20.00"
    assert g.post("/app/api/pay/buy", json={"method_id": mid}).status_code == 409  # nicht doppelt
    me = g.get("/app/api/me").json()
    assert me["sub"]["billing"] == "vault" and me["sub"]["number"].startswith("YPA-")
    # Monatsabbuchung am Fälligkeitstag
    allp = svc.store.get("premium_accounts")
    today = svc.now().date()
    allp[folder]["until"] = today.isoformat()
    svc.store.set("premium_accounts", allp)
    assert _a.run(svc.run_billing()) == {"ok": 1}
    assert pp.charges[-1][1] == "20.00"
    assert svc.store.get("premium_accounts")[folder]["until"] > today.isoformat()
    assert _a.run(svc.run_billing()) == {}                                      # einmal pro Tag
    # nächste Fälligkeit, Karte abgelehnt: Premium pausiert, Hinweis, nicht belastbar
    allp = svc.store.get("premium_accounts")
    allp[folder].update(until=(today - timedelta(days=1)).isoformat(), last_try=None)
    svc.store.set("premium_accounts", allp)
    pp.declined.add(mid)
    assert _a.run(svc.run_billing()) == {"declined": 1}
    me = g.get("/app/api/me").json()
    assert not me["premium"]["active"] and me["sub"]["failed"]
    assert g.get("/app/api/pay/methods").json()["methods"][0]["ok"] is False
    msgs = " ".join(all_texts(g))
    assert "nicht belastbar" in msgs
    # das einzige Zahlungsmittel bei laufendem Abo nicht entfernbar
    assert g.post("/app/api/pay/methods/delete", json={"id": mid}).status_code == 409
    # neues Zahlungsmittel: sofort erneut abgebucht, Premium wieder aktiv
    _add_method(g, "paypal")
    g.post("/app/api/pay/methods/default", json={"id": g.get("/app/api/pay/methods").json()["methods"][1]["id"]})
    r = g.post("/app/api/pay/methods/check", json={"id": g.get("/app/api/pay/methods").json()["methods"][1]["id"]})
    assert g.get("/app/api/me").json()["premium"]["active"]
    assert date.fromisoformat(svc.store.get("premium_accounts")[folder]["until"]) > today
    # Erstattung nimmt die Abbuchungen der App
    r = owner.post("/app/api/admin/refund", json={"id": uid, "amount": "55"})
    assert r.status_code == 200 and [x[1] for x in pp.refunds] == ["20.00", "20.00", "15.00"]   # neueste zuerst


def test_billing_gives_up_after_three_failed_days(svc, settings, pp):
    import asyncio as _a
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "f3@example.org", "Fia")
    folder = svc.tenants.folder_of(g.get("/app/api/me").json()["user_id"])
    mid = _add_method(g, "paypal").json()["method"]["id"]
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    g.post("/app/api/pay/buy", json={"method_id": mid})
    pp.declined.add(mid)
    for _ in range(3):
        allp = svc.store.get("premium_accounts")
        allp[folder].update(until="2000-01-01", last_try=None)
        svc.store.set("premium_accounts", allp)
        _a.run(svc.run_billing())
    assert svc.store.get("premium_accounts")[folder]["cancelled"]


def test_order_during_trial_charges_on_last_trial_day(svc, settings, pp):
    import asyncio as _a
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "tr@example.org", "Tara")
    folder = svc.tenants.folder_of(g.get("/app/api/me").json()["user_id"])
    g.post("/app/api/usage", json={"usage": "premium"})                         # startet den Gratis-Test
    me = g.get("/app/api/me").json()
    assert me["premium"]["trial"] and me["pay_hint"] is True                    # „!“: Test endet sonst einfach
    assert g.get("/app/api/pay/config").json()["trial_until"] == me["premium"]["until"]
    mid = _add_method(g, "card").json()["method"]["id"]
    assert g.get("/app/api/me").json()["pay_hint"] is True                       # Zahlungsmittel allein reicht nicht
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    r = g.post("/app/api/pay/buy", json={"method_id": mid})
    assert r.status_code == 200 and r.json()["first_due"] == me["premium"]["until"]
    assert not pp.charges                                                       # noch nichts abgebucht
    me = g.get("/app/api/me").json()
    assert me["pay_hint"] is False and me["premium"]["trial"] and me["sub"]["first_due"]
    assert _a.run(svc.run_billing()) == {} and not pp.charges                    # vor dem letzten Testtag nichts
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = svc.now().date().isoformat()                         # letzter Testtag
    svc.store.set("premium_accounts", allp)
    assert _a.run(svc.run_billing()) == {"ok": 1}
    assert pp.charges[-1][1] == "20.00"
    e = svc.store.get("premium_accounts")[folder]
    assert not e.get("trial") and not e.get("first_due") and e["until"] > svc.now().date().isoformat()
    assert not g.get("/app/api/me").json()["pay_hint"]


def test_trial_cancel_before_first_charge_and_unusable_method(svc, settings, pp):
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "tc@example.org", "Tim")
    g.post("/app/api/usage", json={"usage": "premium"})
    g.post("/app/api/premium/trial")
    mid = _add_method(g, "paypal").json()["method"]["id"]
    pp.declined.add(mid)
    g.post("/app/api/pay/methods/check", json={"id": mid})
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True})
    r = g.post("/app/api/pay/buy", json={"method_id": mid})
    assert r.status_code == 402 and "nicht belastbar" in r.json()["detail"]
    pp.declined.discard(mid)
    g.post("/app/api/pay/methods/check", json={"id": mid})
    assert g.post("/app/api/pay/buy", json={"method_id": mid}).status_code == 200
    assert g.post("/app/api/pay/cancel").status_code == 200
    me = g.get("/app/api/me").json()
    assert me["pay_hint"] is True and me["premium"]["trial"] and not pp.charges   # gekündigt: Test endet einfach


def all_texts(c) -> list[str]:
    """Texte aus ALLEN Chats (Bot-Nachrichten landen in Themen-Chats wie „Konto & Abo“)."""
    lst = c.get("/app/api/chats").json()
    out = []
    for ch in lst["chats"]:
        c.post("/app/api/chats/switch", json={"id": ch["id"]})
        out += [m["text"] for m in c.get("/app/api/messages", params={"seen": 0}).json()["messages"]]
    c.post("/app/api/chats/switch", json={"id": lst["current"]})
    return out
