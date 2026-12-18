"""„Über dich“: Wohnorte, Schule usw. speichern, im Chat-Wissen und in „A nach B“ nutzen."""
from app import about
from tests.test_tenants import _guest, _owner


def test_save_summary_places(svc):
    assert about.summary(svc) == "" and about.places(svc) == []
    d = about.save(svc, {"home1": {"ort": "  Musterstadt ", "stop": "Markt"},
                         "home2": {"label": "Bei Papa", "ort": "Nachbarort", "stop": "Bahnhof"},
                         "klasse": "10b", "hobby": "Fußball", "hobby_when": "Di 17 Uhr", "x": "egal"})
    assert d["home1"]["ort"] == "Musterstadt" and "x" not in d
    assert about.filled(d) == 5
    s = about.summary(svc)
    assert "Zuhause: Musterstadt, Haltestelle Markt" in s and "Bei Papa" in s and "Fußball (Di 17 Uhr)" in s
    ks = [p["k"] for p in about.places(svc)]
    assert ks == ["home", "home2"]
    assert len(about.save(svc, {"notes": "a" * 500})["notes"]) == 200


def test_api_guest(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "ab@example.org", "Ali")
    r = g.get("/app/api/about").json()
    assert r["filled"] == 0 and r["total"] == 8
    r = g.post("/app/api/about", json={"school": {"ort": "Gymnasium", "stop": "Schulzentrum"}}).json()
    assert r["ok"] and r["filled"] == 1
    assert g.get("/app/api/about").json()["about"]["school"]["stop"] == "Schulzentrum"
    assert owner.get("/app/api/about").json()["filled"] == 0  # getrennt pro Konto
    assert g.post("/app/api/about", json=[1]).status_code == 400
