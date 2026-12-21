"""Fußball-Ergebnisse von OpenLigaDB (kostenlos, ohne Anmeldung, ohne Schlüssel) – ganz ohne KI.

„Wie ist der letzte Spieltag der Bundesliga gelaufen?“, „Wie hat Bayern gespielt?“, „Bundesliga-Tabelle“,
„Wann spielt Dortmund?“ → fertiger Text. Der Server fragt nur die Liga ab (keine Nutzerdaten).
Ergebnisse werden 10 Minuten zwischengespeichert (schont den Dienst und den Server).
"""
from __future__ import annotations

import re
import time
from datetime import datetime

import httpx

API = "https://api.openligadb.de"
CACHE_S = 600
LEAGUES = {"bl1": "1. Bundesliga", "bl2": "2. Bundesliga", "bl3": "3. Liga"}
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

_cache: dict[str, tuple[float, object]] = {}

# Erkennen, ob eine Frage hierher gehört (sonst None -> normale Suche)
_FOOT = re.compile(r"bundesliga|\b(?:1\.|2\.|3\.|erste|zweite|dritte) liga\b|spieltag|fußball|fussball")
_TABLE = re.compile(r"tabelle|tabellenplatz|platz \d|tabellenführer|tabellenfuehrer|wer ist erster|wer führt")
_NEXT = re.compile(r"nächste[nrs]? spieltag|naechste[nrs]? spieltag|wann spielt|wer spielt (?:am|heute|morgen|gegen)|"
                   r"kommende[nrs]? spieltag|spielplan|nächste[ns]? spiel|naechste[ns]? spiel")
_PAST = re.compile(r"letzte[nrs]?|vergangene[nrs]?|gestern|am wochenende|wie (?:ist|sind|hat|haben|lief|liefen)|"
                   r"ergebnis|ergebnisse|gespielt|gewonnen|verloren|resultat|ausgegangen|gelaufen|spieltag")
# Häufige Kurznamen -> Teil des offiziellen Vereinsnamens bei OpenLigaDB
ALIAS = {"bayern": "bayern", "fcb": "bayern", "dortmund": "dortmund", "bvb": "dortmund", "leverkusen": "leverkusen",
         "leipzig": "leipzig", "frankfurt": "frankfurt", "eintracht": "frankfurt", "stuttgart": "stuttgart",
         "vfb": "stuttgart", "freiburg": "freiburg", "gladbach": "gladbach", "mönchengladbach": "gladbach",
         "wolfsburg": "wolfsburg", "bremen": "bremen", "werder": "bremen", "hoffenheim": "hoffenheim",
         "mainz": "mainz", "augsburg": "augsburg", "union": "union", "köln": "köln", "koeln": "köln",
         "hamburg": "hamburg", "hsv": "hamburger", "st. pauli": "pauli", "pauli": "pauli", "heidenheim": "heidenheim",
         "bochum": "bochum", "schalke": "schalke", "hertha": "hertha", "kiel": "kiel", "darmstadt": "darmstadt",
         "nürnberg": "nürnberg", "nuernberg": "nürnberg", "düsseldorf": "düsseldorf", "hannover": "hannover",
         "kaiserslautern": "kaiserslautern", "paderborn": "paderborn", "karlsruhe": "karlsruhe", "ksc": "karlsruhe"}


def season(now: datetime) -> int:
    """Saison-Jahr bei OpenLigaDB = Startjahr (Saison 2026/27 -> 2026)."""
    return now.year if now.month >= 7 else now.year - 1


def league_of(q: str) -> str:
    if re.search(r"\b(?:2\.|zweite) (?:bundes)?liga|2\. bundesliga|zweitliga", q):
        return "bl2"
    if re.search(r"\b(?:3\.|dritte) liga", q):
        return "bl3"
    return "bl1"


def team_of(q: str) -> str | None:
    for k in sorted(ALIAS, key=len, reverse=True):
        if re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", q):
            return ALIAS[k]
    return None


def wants(q: str) -> str | None:
    """Welche Art Fußball-Frage? "table" | "next" | "past" | None (keine Fußball-Frage)."""
    q = q.lower()
    if not (_FOOT.search(q) or (team_of(q) and re.search(r"spiel|gespielt|gewonnen|verloren|tor|ergebnis", q))):
        return None
    if _TABLE.search(q):
        return "table"
    if _NEXT.search(q):
        return "next"
    if _PAST.search(q) or team_of(q):
        return "past"
    return None


async def _get(client: httpx.AsyncClient, path: str):
    hit = _cache.get(path)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    r = await client.get(API + path, timeout=10, headers={"Accept": "application/json"})
    r.raise_for_status()
    data = r.json()
    _cache[path] = (time.monotonic(), data)
    return data


def _score(m: dict) -> tuple[int, int] | None:
    res = m.get("matchResults") or []
    end = [r for r in res if r.get("resultTypeID") == 2] or sorted(res, key=lambda r: r.get("resultOrderID", 0))[-1:]
    if not end:
        return None
    return int(end[0].get("pointsTeam1") or 0), int(end[0].get("pointsTeam2") or 0)


def _name(t: dict) -> str:
    return t.get("shortName") or t.get("teamName") or "?"


def _when(m: dict) -> str:
    try:
        dt = datetime.fromisoformat(str(m.get("matchDateTime"))[:19])
    except ValueError:
        return ""
    return f"{WD[dt.weekday()]} {dt:%d.%m.} {dt:%H:%M}"


def _line(m: dict) -> str:
    a, b = _name(m.get("team1") or {}), _name(m.get("team2") or {})
    s = _score(m)
    if m.get("matchIsFinished") and s:
        return f"{a} {s[0]}:{s[1]} {b}"
    if s:
        return f"{a} {s[0]}:{s[1]} {b} (läuft)"
    return f"{a} – {b} ({_when(m)})"


def _has(m: dict, team: str) -> bool:
    return any(team in (str((m.get(k) or {}).get("teamName", "")) + " " + str((m.get(k) or {}).get("shortName", ""))).lower()
               for k in ("team1", "team2"))


async def _matchday(client, lg: str, yr: int, day: int | None):
    return await _get(client, f"/getmatchdata/{lg}/{yr}/{day}" if day else f"/getmatchdata/{lg}")


async def answer(question: str, now: datetime, client: httpx.AsyncClient | None = None) -> str | None:
    """Fertige Antwort auf eine Fußball-Frage – oder None (dann normale Suche)."""
    q = (question or "").lower()
    kind = wants(q)
    if not kind:
        return None
    lg, yr, team = league_of(q), season(now), team_of(q)
    own = client is None
    client = client or httpx.AsyncClient(timeout=10, follow_redirects=True)
    try:
        if kind == "table":
            rows = await _get(client, f"/getbltable/{lg}/{yr}")
            if not rows:
                return None
            lines = [f"{i}. {r.get('shortName') or r.get('teamName')} – {r.get('points')} Punkte "
                     f"({r.get('goals')}:{r.get('opponentGoals')})" for i, r in enumerate(rows, 1)]
            if team:
                mine = [ln for ln in lines if team in ln.lower()]
                return f"{LEAGUES[lg]}, Tabelle: " + ("; ".join(mine) if mine else "Verein nicht gefunden") + \
                    ". Spitze: " + "; ".join(lines[:3]) + ". (Quelle: OpenLigaDB)"
            return f"{LEAGUES[lg]}, Tabelle: " + "; ".join(lines[:8]) + " … Schluss: " + "; ".join(lines[-3:]) + \
                ". (Quelle: OpenLigaDB)"
        cur = await _matchday(client, lg, yr, None) or []
        day = ((cur[0].get("group") or {}).get("groupOrderID") if cur else None) or 0
        if kind == "next":
            games = [m for m in cur if not m.get("matchIsFinished")]
            if not games and day:
                cur = await _matchday(client, lg, yr, day + 1) or []
                games, day = cur, day + 1
            if team:
                games = [m for m in games if _has(m, team)]
            if not games:
                return None
            return f"{LEAGUES[lg]}, {day}. Spieltag: " + "; ".join(_line(m) for m in games) + ". (Quelle: OpenLigaDB)"
        # Vergangenes: letzter Spieltag mit beendeten Spielen
        done = [m for m in cur if m.get("matchIsFinished")]
        if not done and day > 1:
            day -= 1
            cur = await _matchday(client, lg, yr, day) or []
            done = [m for m in cur if m.get("matchIsFinished")]
        if team:
            hits = [m for m in done if _has(m, team)]
            if not hits and day > 1:  # Verein hat am aktuellen Spieltag noch nicht gespielt -> davor
                prev = await _matchday(client, lg, yr, day - 1) or []
                hits = [m for m in prev if m.get("matchIsFinished") and _has(m, team)]
                if hits:
                    day -= 1
            if not hits:
                return None
            return f"{LEAGUES[lg]}, {day}. Spieltag: " + "; ".join(_line(m) for m in hits) + ". (Quelle: OpenLigaDB)"
        if not done:
            return None
        open_ = [m for m in cur if not m.get("matchIsFinished")]
        goals = sum(sum(_score(m) or (0, 0)) for m in done)
        txt = (f"{LEAGUES[lg]}, {day}. Spieltag ({len(done)} von {len(cur)} Spielen beendet, {goals} Tore): "
               + "; ".join(_line(m) for m in done))
        if open_:
            txt += ". Noch offen: " + "; ".join(_line(m) for m in open_)
        return txt + ". (Quelle: OpenLigaDB)"
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return None
    finally:
        if own:
            await client.aclose()
