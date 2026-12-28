"""Kostenlose Suche ohne Limit als Ausweichweg, wenn die Google-Suche von Gemini ihr Gratis-Kontingent
aufgebraucht hat: Wikipedia (Wissen) + Google-News-RSS (Aktuelles). Beides ohne Schlüssel."""
from __future__ import annotations

import re

import httpx

from .news import parse_rss

UA = {"User-Agent": "persoenlicher-assistent/1.0 (privat)"}


async def wikipedia(query: str, client: httpx.AsyncClient, lang: str = "de", limit: int = 3) -> list[dict]:
    r = await client.get(f"https://{lang}.wikipedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": limit,
        "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": limit, "inprop": "url"})
    r.raise_for_status()
    pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    return [{"title": p["title"], "text": (p.get("extract") or "")[:1500], "url": p.get("fullurl", "")}
            for p in pages if p.get("extract")]


async def news(query: str, client: httpx.AsyncClient, limit: int = 6) -> list[dict]:
    r = await client.get("https://news.google.com/rss/search",
                         params={"q": query, "hl": "de", "gl": "DE", "ceid": "DE:de"})
    r.raise_for_status()
    items = parse_rss(r.text, limit)
    for it in items:
        it["summary"] = re.sub(r"<[^>]+>", " ", it["summary"])[:300]
    return items


STOP = set("""sag sage sagst mir mich mal bitte kannst du könntest weißt weisst erzähl erzähle was wer wie wo wann warum
welche welcher welches wieso weshalb ist sind war waren wird werden hat haben hatte gibt es der die das den dem des ein eine
einen einem einer und oder aber auch noch schon denn doch ja nein zu zum zur im in am an auf aus bei mit von vom für über
nach vor seit bis gerade eigentlich so ich du er sie wir ihr uns euch dir gelaufen ausgegangen passiert los neu neues
neueste neuesten aktuell aktuelle aktuellen letzte letzten letzter letztes heute gestern""".split())


def keywords(query: str) -> str:
    """Nur die Stichworte einer Frage („Sag mir, wie der letzte Spieltag gelaufen ist“ -> „Spieltag“)."""
    words = [w for w in re.findall(r"[\wäöüÄÖÜß.\-]+", query) if w.lower() not in STOP]
    return " ".join(words) or query


async def gather(query: str, client: httpx.AsyncClient | None = None) -> tuple[str, list[dict]]:
    """Sammelt Material + Quellen (mit den Stichworten der Frage). Fehler einzelner Quellen werden übersprungen."""
    client = client or httpx.AsyncClient(timeout=15, headers=UA, follow_redirects=True)
    parts, sources = [], []
    kw = keywords(query)
    for fn in (wikipedia, news):
        try:
            res = await fn(kw, client)
        except Exception:  # noqa: BLE001
            continue
        for x in res:
            if "text" in x:
                parts.append(f"[Wikipedia: {x['title']}] {x['text']}")
            else:
                parts.append(f"[News: {x['title']}] {x['summary']}")
            sources.append({"title": x["title"], "url": x.get("url") or x.get("link", "")})
    return "\n\n".join(parts), sources
