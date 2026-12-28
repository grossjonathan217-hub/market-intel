"""Anmeldung wartet auf Freigabe → steht automatisch auf der Warteliste, sieht den Platz, Admin lässt dort zu."""
from fastapi.testclient import TestClient

from tests.test_tenants import PW, _owner


def _reg(owner, name, email):
    c = TestClient(owner.app, base_url="https://testserver")
    r = c.post("/app/api/register", json={"name": name, "email": email, "password": PW, "accept": True,
                                          "birth": "1990-05-01"})
    assert r.json()["pending"]
    return c


def test_pending_accounts_are_on_waitlist_with_position(svc, settings):
    owner, _ = _owner(svc, settings)
    a = _reg(owner, "Ada", "ada@example.org")
    b = _reg(owner, "Ben", "ben@example.org")
    sa, sb = a.get("/app/api/register/status").json(), b.get("/app/api/register/status").json()
    assert (sa["status"], sa["pos"], sa["waiting"]) == ("wartet", 1, 2) and sb["pos"] == 2
    wl = owner.get("/app/api/admin/waitlist").json()
    acc = [i for i in wl["items"] if i["uid"]]
    assert [i["name"] for i in acc] == ["Ada", "Ben"] and wl["waiting"] == 2
    # Admin lässt Ada über die Warteliste zu („Nächste Person“) → Ben rückt auf Platz 1
    r = owner.post("/app/api/admin/waitlist/invite", json={"next": 1}).json()
    assert r["approved"] == 1 and r["sent"] == 0
    assert a.get("/app/api/register/status").json()["status"] == "aktiv"
    assert b.get("/app/api/register/status").json()["pos"] == 1
    # Ablehnen über „Zulassen/Ablehnen“ entfernt Ben auch von der Warteliste
    ben = next(i for i in owner.get("/app/api/admin/waitlist").json()["items"] if i["name"] == "Ben")
    assert not owner.post("/app/api/admin/approve", json={"id": ben["uid"], "ok": False}).json()["approved"]
    assert not [i for i in owner.get("/app/api/admin/waitlist").json()["items"] if i["name"] == "Ben"]
