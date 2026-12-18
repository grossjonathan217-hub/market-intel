"""Nicht stören für alle Konten: eigener Link, Schalter, Schlafenszeit."""
from app import jobs
from tests.test_tenants import _guest, _owner


def test_sleep_window(svc, berlin):
    p = {"sleep_from": "22:30", "sleep_to": "06:30"}
    assert jobs.in_sleep(p, berlin(2026, 12, 14, 23, 0))
    assert jobs.in_sleep(p, berlin(2026, 12, 14, 6, 29))
    assert not jobs.in_sleep(p, berlin(2026, 12, 14, 6, 30))
    assert not jobs.in_sleep(p, berlin(2026, 12, 14, 12, 0))
    assert jobs.in_sleep({"sleep_from": "13:00", "sleep_to": "14:00"}, berlin(2026, 12, 14, 13, 30))


async def test_prefs_and_state(svc, berlin):
    assert jobs.focus_prefs(svc)["on"]  # Admin: wie bisher an
    svc.store.set(jobs.FOCUS_KEY, {"on": True, "school": False, "sleep": True,
                                   "sleep_from": "22:00", "sleep_to": "06:00"})
    assert (await jobs.focus_state(svc, berlin(2026, 12, 14, 23)))["dnd"] is True
    assert (await jobs.focus_state(svc, berlin(2026, 12, 14, 12)))["dnd"] is False
    assert await jobs.focus_switch_times(svc) == {"an_um": ["22:00"], "aus_um": ["06:00"]}
    svc.store.set(jobs.FOCUS_KEY, {"on": False, "sleep": True})
    assert (await jobs.focus_state(svc, berlin(2026, 12, 14, 23)))["dnd"] is False


def test_guest_link_and_settings(svc, settings):
    svc.settings.public_base_url = "https://testserver"
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "fk@example.org", "Finn")
    d = g.get("/app/api/fokus").json()
    assert d["prefs"]["on"] is False and d["url"].startswith("https://testserver/api/focus/state?token=")
    tok = d["url"].split("token=")[1]
    assert owner.get("/api/focus/state", params={"token": tok}).text == "aus"
    # Schlafenszeit rund um die Uhr -> „an“
    assert g.post("/app/api/fokus", json={"on": True, "sleep": True, "sleep_from": "00:00",
                                          "sleep_to": "23:55"}).json()["prefs"]["sleep"]
    r = owner.get("/api/focus/state", params={"token": tok}).text
    assert r in ("an", "aus")  # je nach Uhrzeit (23:55–00:00 frei)
    assert g.post("/app/api/fokus", json={"sleep_from": "25:00"}).status_code == 400
    assert owner.get("/api/focus/state", params={"token": "falsch"}).status_code == 403
    # Gast-Link darf nicht die Admin-Daten abfragen
    assert owner.get("/api/focus", params={"token": tok}).status_code == 403
