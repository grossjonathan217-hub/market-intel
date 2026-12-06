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


async def gather(query: str, client: httpx.AsyncClient | None = None) -> tuple[str, list[dict]]:
    """Sammelt Material + Quellen. Fehler einzelner Quellen werden übersprungen."""
    client = client or httpx.AsyncClient(timeout=15, headers=UA, follow_redirects=True)
    parts, sources = [], []
    for fn in (wikipedia, news):
        try:
            res = await fn(query, client)
        except Exception:  # noqa: BLE001
            continue
        for x in res:
            if "text" in x:
                parts.append(f"[Wikipedia: {x['title']}] {x['text']}")
            else:
                parts.append(f"[News: {x['title']}] {x['summary']}")
            sources.append({"title": x["title"], "url": x.get("url") or x.get("link", "")})
    return "\n\n".join(parts), sources
