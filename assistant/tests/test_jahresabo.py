"""Schülerpreise (−30 %) und Premium-Jahresabo (213,60 €, Schüler 149,52 €): endet nach 12 Monaten von selbst."""
import asyncio
from datetime import date, timedelta

from app import paypal
from tests.test_extras import _reg
from tests.test_payments import _add_method, _setup_shop, pp  # noqa: F401 – Fixture
from tests.test_tenants import _owner


def test_prices():
    assert paypal.price("premium") == "20.00" and paypal.price("pro") == "10.00"
    assert paypal.price("premium", "jahr") == "213.60"
    assert paypal.price("premium", schueler=True) == "14.00" and paypal.price("pro", schueler=True) == "7.00"
    assert paypal.price("premium", "jahr", True) == "149.52"
    assert round(1 - float(paypal.price("premium", "jahr")) / 12 / float(paypal.price("premium")), 4) == 0.11  # 11 % gespart
    assert paypal.price("pro", "jahr") == "10.00"   # Pro gibt es nur monatlich


def _buy_year(g, mid):
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "premium",
                                         "cycle": "jahr"})
    return g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "premium", "cycle": "jahr"})


def test_year_subscription_ends_by_itself(svc, settings, pp):  # noqa: F811
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _reg(owner, "j@example.org", "Jana", "1990-05-01", "beruf")
    uid = g.get("/app/api/me").json()["user_id"]
    folder = svc.tenants.folder_of(uid)
    mid = _add_method(g, "card").json()["method"]["id"]
    # Zustimmung für „monatlich“ gilt nicht fürs Jahresabo
    g.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "premium"})
    assert g.post("/app/api/pay/buy", json={"method_id": mid, "plan": "premium", "cycle": "jahr"}).status_code == 400
    r = _buy_year(g, mid)
    assert r.status_code == 200, r.text
    assert pp.charges[-1][1] == "213.60"
    me = g.get("/app/api/me").json()
    today = svc.now().date()
    assert me["premium"]["active"] and me["premium"]["until"] == today.replace(year=today.year + 1).isoformat()
    assert me["sub"]["cycle"] == "jahr" and me["sub"]["price"] == 213.6
    consent = svc.store.get("pay_consents")[-1]
    assert consent["cycle"] == "jahr" and consent["price"] == "213.60 € / Jahr"
    # 14 Tage vor dem Ende: genau eine Erinnerung, keine Abbuchung
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = (today + timedelta(days=10)).isoformat()
    svc.store.set("premium_accounts", allp)
    n = len(pp.charges)
    asyncio.run(svc.run_billing())
    asyncio.run(svc.run_billing())
    assert svc.store.get("premium_accounts")[folder].get("reminded")
    assert len(pp.charges) == n
    # Ablauftag: nichts abgebucht, Abo beendet, neu abschließen geht wieder
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = today.isoformat()
    allp[folder].pop("last_try", None)
    svc.store.set("premium_accounts", allp)
    assert asyncio.run(svc.run_billing()) == {"ended": 1}
    assert len(pp.charges) == n
    e = svc.store.get("premium_accounts")[folder]
    assert e["cancelled"] and e["sub_status"] == "EXPIRED"


def test_year_renew_early_and_student_price(svc, settings, pp):  # noqa: F811
    owner, _ = _owner(svc, settings)
    _setup_shop(owner)
    g = _reg(owner, "s@example.org", "Sami", "1990-05-01", "schueler")
    uid = g.get("/app/api/me").json()["user_id"]
    folder = svc.tenants.folder_of(uid)
    mid = _add_method(g, "card").json()["method"]["id"]
    assert _buy_year(g, mid).status_code == 200
    assert pp.charges[-1][1] == "149.52"                                     # Schüler: 30 % weniger
    assert _buy_year(g, mid).status_code == 409                              # schon abonniert
    # 20 Tage vor dem Ende: vorab verlängern, neues Jahr schließt nahtlos an
    end = svc.now().date() + timedelta(days=20)
    allp = svc.store.get("premium_accounts")
    allp[folder]["until"] = end.isoformat()
    svc.store.set("premium_accounts", allp)
    assert _buy_year(g, mid).status_code == 200
    assert pp.charges[-1][1] == "149.52"
    assert svc.store.get("premium_accounts")[folder]["until"] == date(end.year + 1, end.month, end.day).isoformat()
    # Monatsabo läuft: Jahresabo erst nach dessen Ende
    g2 = _reg(owner, "m@example.org", "Mo", "1990-05-01", "privat")
    mid2 = _add_method(g2, "card").json()["method"]["id"]
    g2.post("/app/api/pay/consent", json={"agb": True, "waiver": True, "adult": True, "plan": "premium"})
    assert g2.post("/app/api/pay/buy", json={"method_id": mid2, "plan": "premium"}).status_code == 200
    assert pp.charges[-1][1] == "20.00"
    assert _buy_year(g2, mid2).status_code == 409
