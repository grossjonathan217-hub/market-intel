"""Einrichtung › Premium: Morgenbrief-Einstellungen, Routinen & Beobachtungen (ohne KI)."""
import asyncio

from app import agent, pro
from tests.test_tenants import _guest, _owner


def _premium_guest(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "p@example.org", "Pia")
    assert g.post("/app/api/usage", json={"usage": "premium"}).json()["usage"] == "premium"
    return owner, g


def test_brief_prefs_and_due(svc, berlin):
    p = pro.brief_prefs(svc)
    assert p["on"] and p["time"] == "06:30" and p["days"] == "alle" and all(p["parts"].values())
    pro.set_brief_prefs(svc, {"time": "7:15", "alarm": False, "days": "werktags", "parts": {"wetter": False, "x": 1}})
    p = pro.brief_prefs(svc)
    assert p["time"] == "07:15" and not p["alarm"] and p["days"] == "werktags" and not p["parts"]["wetter"]
    assert "x" not in p["parts"]
    mon, sat = berlin(2026, 12, 7, 7, 30), berlin(2026, 12, 12, 7, 30)
    assert asyncio.run(pro._brief_due(svc, mon)) and not asyncio.run(pro._brief_due(svc, sat))
    assert not asyncio.run(pro._brief_due(svc, berlin(2026, 12, 7, 7, 0)))   # noch zu früh
    pro.set_brief_prefs(svc, {"on": False})
    assert not asyncio.run(pro._brief_due(svc, mon))
    try:
        pro.set_brief_prefs(svc, {"time": "kaputt"})
        assert False
    except ValueError:
        pass


def test_brief_leaves_out_switched_off_parts(svc, berlin):
    svc.store.set("mail_important", {"list": [{"uid": "1", "from": "Schule", "subject": "Elternabend"}]})
    assert "Elternabend" in asyncio.run(pro.guest_brief(svc, berlin(2026, 12, 7, 7, 0)))
    pro.set_brief_prefs(svc, {"parts": {"mails": False}})
    assert "Elternabend" not in asyncio.run(pro.guest_brief(svc, berlin(2026, 12, 7, 7, 0)))


def test_premium_setup_api(svc, settings):
    owner, g = _premium_guest(svc, settings)
    b = g.get("/app/api/premium/brief").json()
    assert b["has"] and b["on"]
    assert g.post("/app/api/premium/brief", json={"time": "06:50"}).json()["time"] == "06:50"
    assert g.post("/app/api/premium/brief", json={"time": "xx"}).status_code == 400
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    rid = agent.add_routine(gsvc, "Vokabeln abfragen", "17:00", name="Vokabeln")["id"]
    wid = agent.add_watch(gsvc, "https://example.org/p", "unter 199 €")["id"]
    r = g.get("/app/api/premium/routines").json()
    assert r["routinen"][0]["name"].endswith("Vokabeln") and r["beobachten"][0]["bedingung"] == "unter 199 €"
    assert g.delete(f"/app/api/premium/routines/routine/{rid}").json()["ok"]
    assert g.delete(f"/app/api/premium/routines/watch/{wid}").json()["ok"]
    r = g.get("/app/api/premium/routines").json()
    assert r["routinen"] == [] and r["beobachten"] == []
    assert g.delete("/app/api/premium/routines/x/1").status_code == 404


def test_free_guest_has_no_brief_settings(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "f@example.org", "Fe")
    assert g.get("/app/api/premium/brief").json()["has"] is False
    assert g.post("/app/api/premium/brief", json={"on": False}).status_code == 403
    assert g.get("/app/api/premium/routines").json() == {"routinen": None, "beobachten": None}


def test_brief_info_today_and_next(svc):
    from datetime import datetime

    from app import pro
    now = datetime(2026, 12, 21, 5, 0, tzinfo=svc.settings.tz)   # Montag, vor 06:30
    i = pro.brief_info(svc, now)
    assert i["text"] is None and i["next"] == "06:30" and i["day"] == "heute"
    svc.store.set(pro.BRIEF_TODAY, {"date": "2026-12-21", "text": "☀️ Guten Morgen"})
    later = now.replace(hour=9)
    i = pro.brief_info(svc, later)
    assert i["text"] == "☀️ Guten Morgen" and i["day"] == "morgen"
    pro.set_brief_prefs(svc, {"days": "werktags"})
    assert pro.brief_info(svc, later.replace(day=25))["day"] == "Montag"   # Freitag → nächster ist Montag
    pro.set_brief_prefs(svc, {"on": False})
    assert pro.brief_info(svc, later)["next"] is None
