"""Apple Home: kostenlos nur Licht (alle Module), Pro alle Geräte + gemeinsame Listen, Premium auch Zeitpläne."""
from tests.test_tenants import _guest, _owner


def test_privat_free_light_only_pro_everything(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "h@example.org", "Hanna")
    g.post("/app/api/usage", json={"usage": "beruf"})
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


def test_old_privat_accounts_become_beruf_and_keep_paid_extras(svc, settings):
    from app.tenants import PRO_KEEP_KEY, USAGE_KEY, pro_extras
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "alt@example.org", "Alt")
    g.post("/app/api/usage", json={"usage": "beruf"})
    uid = g.get("/app/api/me").json()["user_id"]
    gsvc, _ = svc.tenants.get(uid)
    gsvc.store.set(USAGE_KEY, "privat")           # Konto aus der Zeit, als es „Privat“ noch gab
    folder = svc.tenants.folder_of(uid)
    svc.tenants.loaded.pop(folder, None)          # beim nächsten Öffnen wird umgestellt
    assert g.get("/app/api/me").json()["usage"] == "beruf"
    gsvc, _ = svc.tenants.get(uid)
    assert gsvc.store.get(PRO_KEEP_KEY) == ["routinen"]
    assert owner.post("/app/api/admin/pro", json={"id": uid, "action": "month"}).status_code == 200
    assert "routinen" in pro_extras(svc, gsvc) and "hintergrund" in pro_extras(svc, gsvc)


def test_support_email_shown_and_host_spaces_ignored(svc, settings, monkeypatch):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "k@example.org", "Kim")
    assert g.get("/app/api/me").json()["support_email"] == ""        # noch keine Anbieter-Angaben
    from app import legal
    svc.store.set(legal.KEY, {"name": "Test", "address": "Weg 1\n12345 Ort", "email": "hilfe@example.org"})
    assert g.get("/app/api/me").json()["support_email"] == "hilfe@example.org"
    import app.webapp as w
    seen = {}
    monkeypatch.setattr(w, "smtp_check", lambda host, *a: seen.setdefault("host", host))
    r = owner.post("/app/api/admin/services", json={"key": "absender", "host": "mail.example. org", "port": "465",
                                                    "user": "u@example.org", "password": "geheim123",
                                                    "from": "noreply@example.org"})
    assert seen.get("host") == "mail.example.org", r.text
