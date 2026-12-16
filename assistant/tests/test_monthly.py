"""Monatsbericht – ohne KI aus gespeicherten Zahlen."""
from datetime import datetime

from app import monthly, planner, webapp
from app.premium import STUDY_KEY


def test_monthly_report(svc, settings, monkeypatch):
    now = datetime(2026, 12, 12, 10, 0, tzinfo=settings.tz)
    monkeypatch.setattr(type(svc), "now", lambda self: now)
    webapp.ensure(svc)
    # leer: laufender Monat, kein „Neu“
    b = monthly.bar_info(svc)
    assert b["monat"] == "2026-12" and b["laeuft"] and not b["neu"]
    # November: 3 To-dos erledigt (2 an einem Dienstag), Lerntage mit Serie, gesparte Zeit
    for d in ("2026-11-03T09:00:00+01:00", "2026-11-10T18:00:00+01:00", "2026-11-12T12:00:00+01:00"):
        svc.store.insert("INSERT INTO todos(text, done, created, done_at) VALUES('x', 1, ?, ?)", (d, d))
    svc.store.insert("INSERT INTO todos(text, done, created, due) VALUES('Mathe-Arbeit', 0, '2026-11-01', '2026-12-14')", ())
    svc.store.set(STUDY_KEY, {"2026-11-05": 2, "2026-11-06": 1, "2026-11-07": 3, "2026-11-20": 1})
    svc.store.set("time_saved:2026-11", {"aufgaben": [10, 50]})
    svc.store.set("time_saved:2026-10", {"aufgaben": [2, 20]})
    b = monthly.bar_info(svc)
    assert b["monat"] == "2026-11" and b["name"] == "November" and b["neu"]
    r = monthly.report(svc)
    assert r["titel"] == "Dein November" and r["erledigt"] == 3 and r["bester_tag"] == "Dienstag"
    assert r["lerntage"] == 4 and r["serie"] == 3
    assert r["gespart"]["minuten"] == 50 and r["gespart_diff"] == 30
    assert [a["text"] for a in r["ausblick"]] == ["Mathe-Arbeit"]
    assert [m["monat"] for m in r["monate"]] == ["2026-12", "2026-11", "2026-10"]
    monthly.mark_seen(svc, r["monat"])
    assert not monthly.bar_info(svc)["neu"]
    run = monthly.report(svc, "2026-12")
    assert run["laeuft"] and run["titel"] == "Dein Dezember bis jetzt" and run["erledigt"] == 0
    assert run["heute"] == 0 and r["heute"] is None
    assert planner.saved(svc, "2026-12")["minuten"] == 0


def test_client_error_is_recorded(svc, settings):
    from app import errors
    from tests import test_tenants as T
    owner, _ = T._owner(svc, settings)
    r = owner.post("/app/api/client-error", json={"where": "Heute", "msg": "TypeError: x is undefined",
                                                   "stack": "renderTodayInner@app:1400"})
    assert r.status_code == 200
    log = svc.store.get(errors.KEY) or {}
    assert any(e["where"] == "Browser: Heute" and "x is undefined" in e["msg"] for e in log.values())


def test_app_icon_variants(svc, settings):
    from tests import test_tenants as T
    owner, _ = T._owner(svc, settings)
    std, gold = owner.get("/app/ypa-180.png"), owner.get("/app/ypa-180.png?v=gold")
    assert std.status_code == gold.status_code == 200 and std.content != gold.content
    assert owner.get("/app/ypa-180.png?v=../../x").content == std.content  # unbekannt -> Standard
    m = owner.get("/app/manifest.webmanifest?icon=silber").json()
    assert all(i["src"].endswith("?v=silber") for i in m["icons"]) and m["start_url"].endswith("icon=silber")
    assert "icon=" not in owner.get("/app/manifest.webmanifest").json()["start_url"]


def test_admin_can_delete_single_error(svc, settings):
    from app import errors
    from tests import test_tenants as T
    owner, _ = T._owner(svc, settings)
    owner.post("/app/api/client-error", json={"where": "Heute", "msg": "boom"})
    fp = owner.get("/app/api/admin/errors").json()["errors"][0]["fp"]
    assert owner.post(f"/app/api/admin/errors/{fp}/delete", json={}).status_code == 200
    assert not owner.get("/app/api/admin/errors").json()["errors"]
    assert owner.post("/app/api/admin/errors/zz../delete", json={}).status_code == 404
    assert fp not in (svc.store.get(errors.KEY) or {})


def test_lamp_offline_is_no_bug_report(svc):
    import logging
    from app import errors
    from app.integrations.govee import GoveeOffline
    errors.install(svc)
    try:
        raise GoveeOffline("Govee: Device is offline.")
    except GoveeOffline:
        logging.getLogger("app.test").exception("Licht aus fehlgeschlagen")
    assert not svc.store.get(errors.KEY)
