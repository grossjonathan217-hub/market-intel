"""Automatische Einrichtung für App-Konten: so viel wie möglich selbst erkennen, damit der Nutzer kaum tippen muss.

- Wohnort + nächste Haltestelle aus dem GPS-Standort des Handys (nur einmal, auf Knopfdruck; der genaue Standort
  wird nicht gespeichert, nur Ort und Haltestelle).
- Schule für WebUntis per Namenssuche finden (Server + Schulkennung werden automatisch eingetragen).
"""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger(__name__)
UA = {"User-Agent": "YPA-Assistent/1.0 (privates Projekt)"}
NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
UNTIS_SEARCH = "https://mobile.webuntis.com/ms/schoolquery2"

_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=15, headers=UA)
    return _client


async def reverse_city(lat: float, lon: float) -> str:
    """GPS → Ortsname (Stadt/Gemeinde)."""
    r = await client().get(NOMINATIM, params={"lat": f"{lat:.4f}", "lon": f"{lon:.4f}", "format": "jsonv2",
                                              "zoom": 10, "accept-language": "de"})
    r.raise_for_status()
    a = r.json().get("address") or {}
    for k in ("city", "town", "village", "municipality", "county"):
        if a.get(k):
            return str(a[k])
    return ""


async def nearby_stop(db_base: str, lat: float, lon: float) -> str:
    """GPS → nächste Haltestelle (Deutsche-Bahn-Daten)."""
    try:
        r = await client().get(f"{db_base.rstrip('/')}/locations/nearby",
                               params={"latitude": f"{lat:.5f}", "longitude": f"{lon:.5f}", "results": 3,
                                       "distance": 1500})
        r.raise_for_status()
        for s in r.json() or []:
            if s.get("name"):
                return str(s["name"])
    except Exception:  # noqa: BLE001 – Haltestelle ist optional
        log.info("Keine Haltestelle in der Nähe gefunden", exc_info=True)
    return ""


async def untis_schools(query: str) -> list[dict]:
    """Schule bei WebUntis suchen → [{name, address, server, school}]."""
    r = await client().post(UNTIS_SEARCH, json={"id": "1", "jsonrpc": "2.0", "method": "searchSchool",
                                                "params": [{"search": query}]})
    r.raise_for_status()
    data = r.json()
    if "error" in data:  # z. B. „zu viele Treffer“
        return []
    out = []
    for s in (data.get("result") or {}).get("schools") or []:
        server = str(s.get("server") or "").replace("https://", "").strip("/")
        if server and s.get("loginName"):
            out.append({"name": s.get("displayName") or s["loginName"], "address": s.get("address") or "",
                        "server": server, "school": s["loginName"]})
    return out[:8]
