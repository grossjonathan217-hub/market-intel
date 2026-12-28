"""Fußball ohne KI (OpenLigaDB nachgebaut): letzter Spieltag, Verein, Tabelle, nächster Spieltag, Suche."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.integrations import fussball

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=ZoneInfo("Europe/Berlin"))  # Montag nach dem Spieltag


def _m(day, a, b, s=None, done=True, when="2026-12-19T15:30:00"):
    res = [{"resultTypeID": 2, "pointsTeam1": s[0], "pointsTeam2": s[1]}] if s else []
    return {"group": {"groupOrderID": day}, "team1": {"teamName": a, "shortName": a.split()[-1]},
            "team2": {"teamName": b, "shortName": b.split()[-1]}, "matchResults": res,
            "matchIsFinished": done, "matchDateTime": when}


DAY15 = [_m(15, "FC Bayern München", "Borussia Dortmund", (3, 1)), _m(15, "SC Freiburg", "VfB Stuttgart", (0, 0))]
DAY16 = [_m(16, "Borussia Dortmund", "SC Freiburg", done=False, when="2027-01-09T15:30:00"),
         _m(16, "VfB Stuttgart", "FC Bayern München", done=False, when="2027-01-10T17:30:00")]
TABLE = [{"teamName": "FC Bayern München", "shortName": "Bayern", "points": 38, "goals": 40, "opponentGoals": 10},
         {"teamName": "Borussia Dortmund", "shortName": "Dortmund", "points": 30, "goals": 28, "opponentGoals": 15},
         {"teamName": "SC Freiburg", "shortName": "Freiburg", "points": 20, "goals": 20, "opponentGoals": 20}]


@pytest.fixture
def client():
    fussball._cache.clear()
    seen = []

    def handler(req):
        seen.append(req.url.path)
        p = req.url.path
        if p == "/getmatchdata/bl1":  # aktueller Spieltag: 16, noch nicht gespielt
            return httpx.Response(200, json=DAY16)
        if p == "/getmatchdata/bl1/2026/15":
            return httpx.Response(200, json=DAY15)
        if p == "/getbltable/bl1/2026":
            return httpx.Response(200, json=TABLE)
        return httpx.Response(404, json={})
    c = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    c.seen = seen
    return c


@pytest.mark.parametrize("q,kind", [
    ("Sag mir wie der letzte Spieltag der Bundesliga gelaufen ist", "past"),
    ("Wie hat Bayern gespielt?", "past"), ("Bundesliga Tabelle", "table"),
    ("Wann spielt Dortmund?", "next"), ("Wie wird das Wetter morgen?", None), ("Wie geht's dir?", None),
])
def test_wants(q, kind):
    assert fussball.wants(q) == kind


async def test_last_matchday(client):
    a = await fussball.answer("Sag mir wie der letzte Spieltag der Bundesliga gelaufen ist", NOW, client)
    assert "15. Spieltag" in a and "München 3:1 Dortmund" in a and "Freiburg 0:0 Stuttgart" in a and "4 Tore" in a


async def test_team_table_next_and_cache(client):
    assert "München 3:1 Dortmund" in await fussball.answer("Wie hat der BVB gespielt?", NOW, client)
    t = await fussball.answer("Wer ist Tabellenführer in der Bundesliga?", NOW, client)
    assert t.startswith("1. Bundesliga, Tabelle: 1. Bayern – 38 Punkte")
    n = await fussball.answer("Wann spielt Dortmund als nächstes in der Bundesliga?", NOW, client)
    assert "16. Spieltag" in n and "Dortmund – Freiburg (Sa 09.01. 15:30)" in n
    calls = len(client.seen)
    await fussball.answer("Wie ist der letzte Spieltag der Bundesliga gelaufen?", NOW, client)
    assert len(client.seen) == calls  # aus dem Zwischenspeicher


async def test_not_football_or_error_gives_none():
    fussball._cache.clear()
    c = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert await fussball.answer("Wie wird das Wetter?", NOW, c) is None
    assert await fussball.answer("Bundesliga letzter Spieltag", NOW, c) is None  # Fehler -> normale Suche


async def test_search_uses_football_without_ai(svc, monkeypatch):
    """Sprachmodus/Chat-Suche: Fußball kommt ohne KI, andere Fragen mit Datum an Google."""
    from app.llm import Gemini
    from app.tools import ToolRunner
    bodies = []

    async def fake_answer(q, now, client=None):
        return "1. Bundesliga, 15. Spieltag: Bayern 3:1 Dortmund" if "bundesliga" in q.lower() else None
    monkeypatch.setattr(fussball, "answer", fake_answer)

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Antwort"}]}}]})
    g = Gemini("k", "gemini-x", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await g.search("Wie ist der letzte Spieltag der Bundesliga gelaufen?")
    assert "Bayern 3:1" in r["answer"] and not bodies and g.calls == 0
    await g.search("Wer hat gestern den Nobelpreis bekommen?")
    assert "Heute ist" in bodies[0]["contents"][0]["parts"][0]["text"]


def test_keywords():
    from app.integrations.websearch import keywords
    assert keywords("Sag mir wie der letzte Spieltag der Bundesliga gelaufen ist") == "Spieltag Bundesliga"
