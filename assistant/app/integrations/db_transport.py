"""Bus- und Bahnverbindungen mit den Fahrplandaten der Deutschen Bahn (wie in der DB-Navigator-App).

Nutzt die kostenlose Schnittstelle db.transport.rest. Die Adresse lässt sich über DB_API_BASE ändern.
"""
from __future__ import annotations

from datetime import datetime

import httpx


def _hm(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%H:%M") if iso else "?"


def format_journeys(journeys: list[dict]) -> str:
    if not journeys:
        return "Keine Verbindung gefunden."
    blocks = []
    for j in journeys:
        legs = [leg for leg in j.get("legs", []) if not leg.get("walking")] or j.get("legs", [])
        if not legs:
            continue
        first, last = legs[0], legs[-1]
        changes = max(0, len(legs) - 1)
        head = f"🚌 {_hm(first.get('departure') or first.get('plannedDeparture'))} → " \
               f"{_hm(last.get('arrival') or last.get('plannedArrival'))}" \
               f" ({changes} Umstieg{'e' if changes != 1 else ''})"
        lines = [head]
        for leg in legs:
            line = (leg.get("line") or {}).get("name", "Fußweg")
            delay = leg.get("departureDelay")
            delay_txt = f" +{delay // 60} min" if delay and delay >= 60 else ""
            platform = leg.get("departurePlatform")
            plat = f", Steig {platform}" if platform else ""
            cancelled = " ❌ fällt aus" if leg.get("cancelled") else ""
            lines.append(f"  {line}: {_hm(leg.get('departure') or leg.get('plannedDeparture'))}{delay_txt} "
                         f"{leg['origin'].get('name', '?')}{plat} → {_hm(leg.get('arrival') or leg.get('plannedArrival'))} "
                         f"{leg['destination'].get('name', '?')}{cancelled}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


class Transit:
    def __init__(self, base: str, client: httpx.AsyncClient | None = None):
        self.base = base.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=25)

    async def find_stop(self, query: str) -> dict:
        r = await self.client.get(f"{self.base}/locations", params={
            "query": query, "results": 1, "stops": "true", "addresses": "false", "poi": "false"})
        r.raise_for_status()
        res = r.json()
        if not res:
            raise ValueError(f"Haltestelle '{query}' nicht gefunden")
        return res[0]

    async def journeys(self, origin: str, destination: str, when: datetime | None = None,
                       arrive_by: bool = False, results: int = 3) -> list[dict]:
        a, b = await self.find_stop(origin), await self.find_stop(destination)
        params = {"from": a["id"], "to": b["id"], "results": results, "stopovers": "false", "language": "de"}
        if when:
            params["arrival" if arrive_by else "departure"] = when.isoformat()
        r = await self.client.get(f"{self.base}/journeys", params=params)
        r.raise_for_status()
        return r.json().get("journeys", [])
