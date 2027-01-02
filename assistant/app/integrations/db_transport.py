"""Bus- und Bahnverbindungen mit den Fahrplandaten der Deutschen Bahn (wie in der DB-Navigator-App).

Nutzt die kostenlose Schnittstelle db.transport.rest. Die Adresse lässt sich über DB_API_BASE ändern.
"""
from __future__ import annotations

import logging
import math
import re
from datetime import datetime

import httpx

log = logging.getLogger(__name__)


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


NEAR_MAX = 3000  # Meter: weiter weg ist keine „Haltestelle in der Nähe“
TRANSITOUS = "https://api.transitous.org"
UA = {"User-Agent": "persoenlicher-assistent/1.0 (privat, wenige Anfragen)"}


def geo(text: str) -> tuple[float, float] | None:
    """„geo:50.94,6.96“ → Koordinaten (aktueller Standort statt Haltestellen-Name)."""
    m = re.fullmatch(r"geo:(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)", (text or "").strip())
    return (float(m[1]), float(m[2])) if m else None


def _meter(a: tuple[float, float], b: tuple[float, float]) -> int:
    dy = (a[0] - b[0]) * 111_320
    dx = (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0]))
    return round(math.hypot(dx, dy))


def _local(iso: str | None, tz) -> str | None:
    if not iso:
        return None
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (t.astimezone(tz) if tz else t).isoformat()


MOTIS_PRODUCT = {"BUS": "bus", "COACH": "bus", "TRAM": "tram", "SUBWAY": "subway", "SUBURBAN": "suburban",
                 "REGIONAL_RAIL": "regional", "REGIONAL_FAST_RAIL": "regional", "HIGHSPEED_RAIL": "nationalExpress",
                 "LONG_DISTANCE": "national", "NIGHT_RAIL": "national", "FERRY": "ferry"}


def motis_to_journeys(data: dict, tz=None) -> list[dict]:
    """Wandelt eine Transitous/MOTIS-Antwort ins gleiche Format wie die DB-Schnittstelle um."""
    out = []
    for it in data.get("itineraries") or []:
        legs = []
        for lg in it.get("legs") or []:
            frm, to = lg.get("from") or {}, lg.get("to") or {}
            start, sched = lg.get("startTime"), lg.get("scheduledStartTime") or lg.get("startTime")
            delay = None
            if start and sched:
                delay = int((datetime.fromisoformat(start.replace("Z", "+00:00")) -
                             datetime.fromisoformat(sched.replace("Z", "+00:00"))).total_seconds())
            walking = lg.get("mode") in ("WALK", "BIKE", "CAR")
            legs.append({
                "walking": walking,
                "origin": {"name": frm.get("name", "?")}, "destination": {"name": to.get("name", "?")},
                "departure": _local(start, tz), "plannedDeparture": _local(sched, tz),
                "arrival": _local(lg.get("endTime"), tz),
                "plannedArrival": _local(lg.get("scheduledEndTime") or lg.get("endTime"), tz),
                "departureDelay": delay, "cancelled": bool(lg.get("cancelled")),
                "departurePlatform": frm.get("track") or frm.get("scheduledTrack"),
                "arrivalPlatform": to.get("track") or to.get("scheduledTrack"),
                "direction": lg.get("headsign"),
                "line": None if walking else {"name": lg.get("displayName") or lg.get("routeShortName")
                                              or lg.get("mode", "").title(), "product": MOTIS_PRODUCT.get(lg.get("mode"), "")},
            })
        if legs:
            out.append({"legs": legs})
    return out


class Transitous:
    """Freier, offener Fahrplandienst (transitous.org) – Ausweichquelle, wenn die DB-Schnittstelle streikt."""

    def __init__(self, tz=None, client: httpx.AsyncClient | None = None):
        self.tz = tz
        self.client = client or httpx.AsyncClient(timeout=25, headers=UA)

    async def nearby(self, lat: float, lon: float) -> dict | None:
        """Nächste Haltestelle, wenn die DB-Schnittstelle streikt. ID = Koordinaten, damit nie nach dem Namen gesucht wird."""
        r = await self.client.get(f"{TRANSITOUS}/api/v1/reverse-geocode", params={
            "place": f"{round(lat, 4)},{round(lon, 4)}", "type": "STOP", "language": "de"})
        r.raise_for_status()
        hits = [(_meter((lat, lon), (x["lat"], x["lon"])), x) for x in r.json() if x.get("lat") is not None and x.get("name")]
        if not hits:
            return None
        m, x = min(hits, key=lambda h: h[0])
        return {"id": f"geo:{x['lat']:.5f},{x['lon']:.5f}", "name": x["name"], "meter": m}

    async def find_stop(self, query: str) -> dict:
        if g := geo(query):
            return {"id": query.strip(), "name": "Mein Standort", "lat": g[0], "lon": g[1]}
        r = await self.client.get(f"{TRANSITOUS}/api/v1/geocode", params={"text": query, "language": "de"})
        r.raise_for_status()
        res = r.json()
        if not res:
            raise ValueError(f"Ort '{query}' nicht gefunden")
        stops = [x for x in res if x.get("type") == "STOP"] or res
        return {"id": stops[0]["id"], "name": stops[0].get("name"), "lat": stops[0]["lat"], "lon": stops[0]["lon"]}

    async def journeys(self, origin: str, destination: str, when: datetime | None = None,
                       arrive_by: bool = False, results: int = 3) -> list[dict]:
        a, b = await self.find_stop(origin), await self.find_stop(destination)
        params = {"fromPlace": f"{a['lat']},{a['lon']}", "toPlace": f"{b['lat']},{b['lon']}",
                  "arriveBy": str(bool(arrive_by)).lower(), "numItineraries": results}
        if when:
            params["time"] = when.isoformat()
        r = None
        for version in ("v5", "v4"):
            r = await self.client.get(f"{TRANSITOUS}/api/{version}/plan", params=params)
            if r.status_code != 404:
                break
        r.raise_for_status()
        return motis_to_journeys(r.json(), self.tz)[:results]


class Transit:
    """DB-Fahrplan (eigener db-rest-Dienst); fällt er aus, automatisch Transitous."""

    def __init__(self, base: str, client: httpx.AsyncClient | None = None, fallback: Transitous | None = None):
        self.base = base.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=25)
        self.fallback = fallback

    async def find_stop(self, query: str) -> dict:
        try:
            return await self._db_find_stop(query)
        except Exception:
            if self.fallback is None:
                raise
            return await self.fallback.find_stop(query)

    async def journeys(self, origin: str, destination: str, when: datetime | None = None,
                       arrive_by: bool = False, results: int = 3) -> list[dict]:
        try:
            return await self._db_journeys(origin, destination, when, arrive_by, results)
        except Exception:
            if self.fallback is None:
                raise
            return await self.fallback.journeys(origin, destination, when, arrive_by, results)

    async def find_stops(self, query: str, n: int = 6) -> list[dict]:
        """Vorschläge beim Tippen: Haltestellen mit ID und Name."""
        try:
            r = await self.client.get(f"{self.base}/locations", params={
                "query": query, "results": n, "stops": "true", "addresses": "false", "poi": "false"})
            r.raise_for_status()
            return [{"id": x["id"], "name": x.get("name", "")} for x in r.json() if x.get("id")][:n]
        except Exception:
            if self.fallback is None:
                raise
            x = await self.fallback.find_stop(query)
            return [{"id": x.get("name"), "name": x.get("name")}]

    async def nearby(self, lat: float, lon: float) -> dict | None:
        """Nächste Haltestelle zum Standort (Koordinaten werden nicht gespeichert); höchstens 3 km entfernt."""
        try:
            hit = await self._db_nearby(lat, lon)
        except Exception:  # noqa: BLE001
            if self.fallback is None:
                raise
            log.info("DB-Umkreissuche nicht erreichbar – nehme Transitous")
            hit = await self.fallback.nearby(lat, lon)
        return hit if hit and (hit.get("meter") or 0) <= NEAR_MAX else None

    async def _db_nearby(self, lat: float, lon: float) -> dict | None:
        r = await self.client.get(f"{self.base}/locations/nearby", params={
            "latitude": round(lat, 4), "longitude": round(lon, 4), "results": 1, "stops": "true", "poi": "false"})
        r.raise_for_status()
        for x in r.json():
            if x.get("id"):
                return {"id": x["id"], "name": x.get("name", ""), "meter": x.get("distance")}
        return None

    async def departures(self, stop_id: str, n: int = 12) -> list[dict]:
        """Abfahrtstafel einer Haltestelle: nächste Abfahrten mit Gleis und Verspätung."""
        from urllib.parse import quote
        r = await self.client.get(f"{self.base}/stops/{quote(str(stop_id), safe='')}/departures",
                                  params={"duration": 90, "results": n, "language": "de"})
        r.raise_for_status()
        raw = r.json()
        out = []
        for d in (raw.get("departures") if isinstance(raw, dict) else raw) or []:
            ln = d.get("line") or {}
            late = d.get("delay")
            out.append({"line": ln.get("name") or "", "dir": d.get("direction") or "",
                        "when": d.get("when") or d.get("plannedWhen"), "late": round(late / 60) if late else 0,
                        "platform": d.get("platform") or d.get("plannedPlatform") or "",
                        "cancelled": bool(d.get("cancelled")), "product": ln.get("product") or ""})
        return out

    async def refresh(self, token: str) -> dict | None:
        """Eine Verbindung mit aktuellen Verspätungen/Gleisen neu holen (nur DB-Schnittstelle)."""
        from urllib.parse import quote
        r = await self.client.get(f"{self.base}/journeys/{quote(token, safe='')}", params={"stopovers": "false", "language": "de"})
        r.raise_for_status()
        return r.json().get("journey")

    async def _db_find_stop(self, query: str) -> dict:
        if query.strip().isdigit():  # schon eine Haltestellen-ID (aus den Vorschlägen)
            return {"id": query.strip()}
        if g := geo(query):  # aktueller Standort: nächste Haltestelle, nie nach dem Text suchen
            hit = await self._db_nearby(*g)
            if not hit:
                raise ValueError("Keine Haltestelle in der Nähe")
            return hit
        r = await self.client.get(f"{self.base}/locations", params={
            "query": query, "results": 1, "stops": "true", "addresses": "false", "poi": "false"})
        r.raise_for_status()
        res = r.json()
        if not res:
            raise ValueError(f"Haltestelle '{query}' nicht gefunden")
        return res[0]

    async def _db_side(self, side: str, place: str) -> dict:
        """Start/Ziel für die DB: Haltestelle oder Koordinaten (aktueller Standort)."""
        if g := geo(place):
            return {f"{side}.latitude": g[0], f"{side}.longitude": g[1], f"{side}.address": "Mein Standort"}
        return {side: (await self._db_find_stop(place))["id"]}

    async def _db_journeys(self, origin: str, destination: str, when: datetime | None = None,
                           arrive_by: bool = False, results: int = 3) -> list[dict]:
        params = {**await self._db_side("from", origin), **await self._db_side("to", destination), "results": results, "stopovers": "false", "language": "de"}
        if when:
            params["arrival" if arrive_by else "departure"] = when.isoformat()
        r = await self.client.get(f"{self.base}/journeys", params=params)
        r.raise_for_status()
        return r.json().get("journeys", [])
