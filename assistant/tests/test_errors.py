import logging

import httpx
import pytest

from app import errors


def _boom():
    raise ValueError("kaputt bei Wert 42 token=abc123secret")


def test_record_and_dedupe(svc):
    for _ in range(3):
        try:
            _boom()
        except ValueError as e:
            errors.record(svc, "test", e)
    data = svc.store.get(errors.KEY)
    assert len(data) == 1
    e = next(iter(data.values()))
    assert e["count"] == 3 and e["type"] == "ValueError" and "abc123secret" not in e["msg"]
    assert "test_errors.py" in e["frame"] or "_boom" in e["frame"]


def test_scrub():
    s = errors.scrub("mail max@example.com token=geheim123 key: zzz 123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw")
    assert "max@example.com" not in s and "geheim123" not in s and "AAHdq" not in s


def test_logging_handler_captures(svc):
    errors.install(svc)
    try:
        try:
            _boom()
        except ValueError:
            logging.getLogger("app.irgendwas").exception("Etwas ging schief")
        assert any(e["type"] == "ValueError" for e in errors.recent(svc))
    finally:
        for h in list(logging.getLogger().handlers):
            if isinstance(h, errors.CaptureHandler):
                logging.getLogger().removeHandler(h)


@pytest.mark.asyncio
async def test_job_report_creates_issue_once(svc):
    svc.settings.github_token = "t"
    svc.settings.github_repo = "o/r"
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(201, json={"number": 7})

    try:
        _boom()
    except ValueError as e:
        errors.record(svc, "test", e)
    errors.record(svc, "netz", httpx.ConnectError("weg"))
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert await errors.job_report(svc, client) == 1
    assert await errors.job_report(svc, client) == 0
    assert len(calls) == 1 and b"auto-fehler" in calls[0].content
    assert any(e.get("issue") == 7 for e in errors.recent(svc))


def test_friendly_http_500(svc, settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    app = create_app(svc, start_scheduler=False)

    @app.get("/kaputt")
    async def kaputt():
        raise RuntimeError("absichtlich")

    r = TestClient(app, raise_server_exceptions=False).get("/kaputt")
    assert r.status_code == 500 and "arbeiten schon daran" in r.json()["detail"]
    assert any(e["type"] == "RuntimeError" for e in errors.recent(svc))
    for h in list(logging.getLogger().handlers):
        if isinstance(h, errors.CaptureHandler):
            logging.getLogger().removeHandler(h)
