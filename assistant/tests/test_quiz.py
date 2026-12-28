"""Kennenlern-Umfrage: Kauf-Wert, Empfehlung und „App offen“ (automatisch annehmen)."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app import quiz
from tests.test_tenants import PW, _owner

PAYER = {"anrede": "m", "vergessen": "staendig", "hilfe": ["termine", "lernen"], "zahlt": "eltern",
         "wert": "bis25", "familie": "ich", "tempo": "sofort", "quelle": "tiktok"}
FREE = {"anrede": "w", "vergessen": "selten", "zahlt": "kostenlos", "wert": "nichts", "quelle": "freunde"}


def _reg(owner, email, answers):
    g = TestClient(owner.app, base_url="https://testserver")
    body = {"name": "Neu", "email": email, "password": PW, "accept": True, "birth": "1990-05-01", "quiz": answers}
    return g, g.post("/app/api/register", json=body).json()


def test_score_and_plan():
    assert quiz.score(PAYER) >= 50 and quiz.plan(PAYER) == "premium"
    assert quiz.score(FREE) < 30 and quiz.plan(FREE) == "free"
    assert quiz.plan({**PAYER, "familie": "alle"}) == "familie"
    assert quiz.plan({**PAYER, "wert": "bis10"}) == "pro"
    assert quiz.clean({"anrede": "boese", "hilfe": ["x", "todos"], "fremd": 1}) == {"hilfe": ["todos"]}
    assert quiz.score({**PAYER, "zahlt": "kostenlos"}) <= 25


def test_closed_app_keeps_pending_with_recommendation(svc, settings):
    owner, _ = _owner(svc, settings)
    _, r = _reg(owner, "a@example.org", PAYER)
    assert r["pending"] and r["rec"]["plan"] == "premium"
    p = owner.get("/app/api/admin/pending").json()
    row = p["pending"][0]
    assert p["app_open"] is False and row["score"] >= 50 and row["source"] and row["auto_at"] is None


def test_app_open_payer_now_free_user_after_three_minutes(svc, settings):
    owner, _ = _owner(svc, settings)
    anon = TestClient(owner.app, base_url="https://testserver")
    assert anon.post("/app/api/admin/app_open", json={"on": True}).status_code in (401, 403)
    assert owner.post("/app/api/admin/app_open", json={"on": True}).json()["app_open"] is True
    g, r = _reg(owner, "b@example.org", PAYER)
    assert r.get("ok") and r["rec"]["plan"] == "premium" and not r.get("pending")
    mem = " ".join(m["text"] for m in g.get("/app/api/memories").json().get("memories", [])) \
        if g.get("/app/api/memories").status_code == 200 else ""
    f, r = _reg(owner, "c@example.org", FREE)
    assert r["pending"] and r["rec"]["plan"] == "free"
    assert f.get("/app/api/register/status").json()["status"] != "aktiv"
    real = svc.now
    svc.now = lambda: real() + timedelta(minutes=4)
    try:
        assert f.get("/app/api/register/status").json()["status"] == "aktiv"
    finally:
        svc.now = real
    assert owner.get("/app/api/admin").json()["sources"][0]["n"] == 1
    assert mem == "" or "männlich" in mem


def test_recent_signups_listed_with_score(svc, settings):
    owner, _ = _owner(svc, settings)
    owner.post("/app/api/admin/app_open", json={"on": True})
    _reg(owner, "d@example.org", PAYER)
    r = owner.get("/app/api/admin/pending").json()
    assert [u["email"] for u in r["recent"]] == ["d@example.org"] and r["recent"][0]["score"] >= 50


def test_admin_can_pause_user_and_usage_is_listed(svc, settings):
    from app import aicost
    from tests.test_tenants import _guest
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], email="p@example.org")
    u = next(x for x in owner.get("/app/api/admin").json()["users"] if x["email"] == "p@example.org")
    assert u["use"] == {"calls": 0, "eur": 0.0} and u["paused"] is False
    folder = svc.tenants.folder_of(u["id"])
    aicost.record(svc.store, svc.now().strftime("%Y-%m"), "free", f"/data/tenants/{folder}", "gemini-flash",
                  {"promptTokenCount": 1000, "candidatesTokenCount": 500})
    assert g.post("/app/api/admin/pause", json={"id": u["id"], "on": True}).status_code == 403
    assert owner.post("/app/api/admin/pause", json={"id": u["id"], "on": True}).json()["paused"]
    r = g.get("/app/api/todos")
    assert r.status_code == 403 and "pausiert" in r.json()["detail"]
    assert g.get("/app/api/me").json()["paused"] is True
    u = next(x for x in owner.get("/app/api/admin").json()["users"] if x["email"] == "p@example.org")
    assert u["paused"] and u["use"]["calls"] == 1
    owner.post("/app/api/admin/pause", json={"id": u["id"], "on": False})
    assert g.get("/app/api/me").json()["paused"] is False


def test_quiz_wunsch_sets_plan():
    a = quiz.clean({"taetig": "schule", "hilfe": ["bahn", "lernen"], "wunsch": "pro", "quelle": "tiktok"})
    assert a["wunsch"] == "pro" and "bahn" in a["hilfe"]
    assert quiz.plan(a) == "pro" and quiz.score(a) >= quiz.OPEN_MIN
    assert quiz.plan({**a, "wunsch": "free"}) == "free" and quiz.score({**a, "wunsch": "free"}) < quiz.OPEN_MIN
    assert quiz.plan({**a, "wunsch": "familie"}) == "familie"


def test_onboarding_can_change_module_before_buying(svc, settings):
    owner, _ = _owner(svc, settings)
    owner.post("/app/api/admin/app_open", json={"on": True})
    g, r = _reg(owner, "d@example.org", {"taetig": "schule", "wunsch": "pro"})
    assert r.get("ok")
    assert g.post("/app/api/usage", json={"usage": "schueler", "onboarding": True}).json()["usage"] == "schueler"
    # Zurück im letzten Schritt: anderes Modul wählen geht noch
    assert g.post("/app/api/usage", json={"usage": "beruf", "onboarding": True}).json()["usage"] == "beruf"
    # ohne Anmelde-Kennzeichen bleibt es fest
    assert g.post("/app/api/usage", json={"usage": "schueler"}).status_code == 409
    real = svc.now
    svc.now = lambda: real() + timedelta(hours=25)
    try:  # nach 24 h fest
        assert g.post("/app/api/usage", json={"usage": "schueler", "onboarding": True}).status_code == 409
    finally:
        svc.now = real


def test_privat_module_no_longer_selectable(svc, settings):
    owner, _ = _owner(svc, settings)
    owner.post("/app/api/admin/app_open", json={"on": True})
    g, r = _reg(owner, "p@example.org", {"taetig": "beruf", "wunsch": "pro"})
    assert g.post("/app/api/usage", json={"usage": "privat"}).status_code == 400
    assert g.post("/app/api/usage", json={"usage": "beruf"}).json()["usage"] == "beruf"
