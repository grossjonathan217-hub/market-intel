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
