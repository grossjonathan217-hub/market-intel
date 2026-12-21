"""Apple Home: kostenlos nur Licht (alle Module), Pro alle Geräte + gemeinsame Listen, Premium auch Zeitpläne."""
from tests.test_tenants import _guest, _owner


def test_privat_free_light_only_pro_everything(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "h@example.org", "Hanna")
    g.post("/app/api/usage", json={"usage": "privat"})
    d = g.get("/app/api/links").json()
    assert d["home_allowed"] and d["home_level"] == "licht"
    assert g.post("/app/api/links/home", json={"name": "Licht aus"}).status_code == 200
    assert g.post("/app/api/links/home", json={"name": "Heizung an"}).status_code == 403
    assert g.post("/app/api/links/home", json={"name": "Licht aus", "schedule": 1, "time": "22:00"}).status_code == 403
    assert g.post("/app/api/links/home", json={"name": "Licht aus", "remove": 1}).status_code == 200
    lists = g.get("/app/api/lists").json()
    assert lists["can_create"] is False and lists["can_add"] == ["wunsch"]          # Einkaufsliste ist geschenkt
    assert [x["kind"] for x in lists["lists"]] == ["einkauf"]
    assert g.post("/app/api/lists", json={"create": {"name": "Einkauf", "kind": "einkauf"}}).status_code == 403
    assert g.post("/app/api/lists", json={"create": {"name": "Party", "kind": "frei"}}).status_code == 403
    # Pro: alle Geräte aus Apple Home und gemeinsame Listen – Zeitpläne erst mit Premium
    uid = next(u["id"] for u in owner.get("/app/api/admin").json()["users"] if u["email"] == "h@example.org")
    assert owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"}).status_code == 200
    assert g.get("/app/api/links").json()["home_level"] == "geraete"
    assert g.post("/app/api/links/home", json={"name": "Heizung an"}).status_code == 200
    r = g.post("/app/api/links/home", json={"name": "Heizung an", "schedule": 1, "time": "06:30"})
    assert r.status_code == 403 and "Premium" in r.json()["detail"]
    lists = g.get("/app/api/lists").json()                                          # Pro: eigene Listen + einladen
    assert lists["can_create"] is True
    p = g.post("/app/api/lists", json={"create": {"name": "Party", "kind": "frei"}})
    assert p.status_code == 200, p.text
    assert g.post("/app/api/lists", json={"id": p.json()["list"]["id"], "invite": True}).status_code == 200
    # Premium: auch Zeitpläne
    assert owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"}).status_code == 200
    assert g.get("/app/api/links").json()["home_level"] == "voll"
    assert g.post("/app/api/links/home", json={"name": "Heizung an", "schedule": 1, "time": "06:30"}).status_code == 200


def test_other_modules_unchanged(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "s@example.org", "Sam")
    g.post("/app/api/usage", json={"usage": "schueler"})
    assert g.get("/app/api/links").json()["home_level"] == "licht"               # Licht an/aus: kostenlos für alle
    assert g.get("/app/api/lists").json()["can_create"] is False
