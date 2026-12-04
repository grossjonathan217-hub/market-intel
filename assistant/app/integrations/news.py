"""Aktuelle Nachrichten (Tagesschau-RSS) – für GW-Tage und auf Nachfrage."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

FEEDS = {
    "inland/ausland": "https://www.tagesschau.de/index~rss2.xml",
    "wirtschaft": "https://www.tagesschau.de/wirtschaft/index~rss2.xml",
}


def parse_rss(xml_text: str, limit: int) -> list[dict]:
    root = ET.fromstring(xml_text)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        desc = (item.findtext("description") or "").strip()
        if title:
            items.append({"title": title, "summary": desc[:400], "link": item.findtext("link") or ""})
        if len(items) >= limit:
            break
    return items


async def headlines(limit_per_feed: int = 8, client: httpx.AsyncClient | None = None) -> list[dict]:
    client = client or httpx.AsyncClient(timeout=15, follow_redirects=True)
    out = []
    for topic, url in FEEDS.items():
        try:
            r = await client.get(url)
            r.raise_for_status()
            for it in parse_rss(r.text, limit_per_feed):
                it["topic"] = topic
                out.append(it)
        except Exception:  # noqa: BLE001 – ein ausgefallener Feed soll nicht alles stoppen
            continue
    return out
