"""Tarife: was Pro je Modul zusätzlich darf (bestätigte Zuordnung v2.31) – kostenlos bleibt kostenlos."""
from tests.test_tenants import _guest, _owner


def _account(owner, email, usage, tier):
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], email, "Test")
    g.post("/app/api/usage", json={"usage": usage})
    if tier != "free":
        uid = next(u["id"] for u in owner.get("/app/api/admin").json()["users"] if u["email"] == email)
        assert owner.post(f"/app/api/admin/{tier}", json={"id": uid, "action": "month"}).status_code == 200
    return g


def _can(g):
    plan = g.post("/app/api/premium/plans", json={"title": "Mathe-Prüfung", "deadline": "2030-01-10"}).status_code
    return {"abos": g.get("/app/api/premium/watch").status_code == 200,
            "ziele": plan != 403,
            "schulweg": not g.get("/app/api/ab/watch").json().get("locked"),
            "monat": not g.get("/app/api/monthly").json().get("locked"),
            "finanzen": not g.get("/app/api/fin").json().get("locked"),
            "licht": g.get("/app/api/links").json()["home_level"]}


def test_free_pro_premium_per_module(svc, settings):
    owner, _ = _owner(svc, settings)
    free = _can(_account(owner, "f@example.org", "schueler", "free"))
    assert free == {"abos": False, "ziele": False, "schulweg": False, "monat": False, "finanzen": False,
                    "licht": "licht"}
    sp = _can(_account(owner, "s@example.org", "schueler", "pro"))
    assert sp == {"abos": False, "ziele": True, "schulweg": True, "monat": True, "finanzen": False,
                  "licht": "geraete"}
    bp = _can(_account(owner, "b@example.org", "beruf", "pro"))
    assert bp["abos"] and not bp["ziele"] and not bp["schulweg"] and bp["monat"] and not bp["finanzen"]
    prem = _can(_account(owner, "p@example.org", "privat", "premium"))
    assert all(v is True or v == "voll" for v in prem.values())


def test_today_shows_only_pro_parts(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _account(owner, "t@example.org", "schueler", "pro")
    prem = g.get("/app/api/today").json().get("prem") or {}
    assert "plan" in prem and "plaene" in prem and "fristen" not in prem and "gespart" not in prem
    assert prem["mehr"]["melden"] is None                                        # „meldet sich“ nur Premium
    f = _account(owner, "u@example.org", "schueler", "free")
    assert not f.get("/app/api/today").json().get("prem")


def test_today_tier_fields_and_tarife(svc, settings):
    owner, _ = _owner(svc, settings)
    f = _account(owner, "v@example.org", "schueler", "free")
    d = f.get("/app/api/today").json()
    assert d["tier"] == "free" and d["pro_preview"]["price"] == "14"         # Schülerpreis im Pro-Hinweis
    T = f.get("/app/api/tarife").json()
    assert "schulweg" in T["plans"]["schueler"] and "abos" in T["plans"]["beruf"]
    assert T["price"]["schueler"] == {"pro": "7", "premium": "14", "year": "149,52"}
    assert T["price"]["privat"]["premium"] == "20"
    p = _account(owner, "w@example.org", "beruf", "pro")
    assert p.get("/app/api/today").json()["tier"] == "pro"
    assert "abos" in p.get("/app/api/today").json()["extras"]
