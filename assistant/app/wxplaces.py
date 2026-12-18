"""Wetter für weitere Orte (Lupe auf der Wetter-Seite) und den aktuellen Standort.

Gespeichert werden nur die selbst gewählten Orte. Der Standort wird nie gespeichert: das Gerät schickt ihn
nur beim Öffnen, gerundet auf ca. 1 km."""
from __future__ import annotations

import time

KEY = "wx_places"
MAX = 10
_cache: dict[tuple, tuple[float, dict]] = {}
TTL = 1800
names: dict[tuple, str] = {}  # Standort → Ortsname (nur im Speicher)


def places(store) -> list[dict]:
    return [p for p in (store.get(KEY) or []) if isinstance(p, dict)][:MAX]


def _num(v, lo, hi) -> float:
    x = float(v)
    if not lo <= x <= hi:
        raise ValueError("Ungültige Koordinaten")
    return round(x, 2)


def add(store, name: str, region: str, lat, lon) -> list[dict]:
    name = str(name or "").strip()[:60]
    if not name:
        raise ValueError("Welcher Ort?")
    p = {"name": name, "region": str(region or "").strip()[:80], "lat": _num(lat, -90, 90), "lon": _num(lon, -180, 180)}
    lst = [x for x in places(store) if (x["lat"], x["lon"]) != (p["lat"], p["lon"])]
    if len(lst) >= MAX:
        raise ValueError(f"Höchstens {MAX} Orte – entferne erst einen.")
    store.set(KEY, lst + [p])
    return places(store)


def remove(store, i: int) -> list[dict]:
    lst = places(store)
    if 0 <= i < len(lst):
        lst.pop(i)
        store.set(KEY, lst)
    return lst


async def at(weather, lat, lon, name: str) -> dict:
    """Wetter für Koordinaten – 30 Min. zwischengespeichert (für alle Konten gemeinsam, schont den Server)."""
    k = (_num(lat, -90, 90), _num(lon, -180, 180))
    hit = _cache.get(k)
    if hit and time.time() - hit[0] < TTL:
        return {**hit[1], "ort": name}
    data = await weather.overview_at(k[0], k[1], name)
    if len(_cache) > 300:
        for old in sorted(_cache, key=lambda x: _cache[x][0])[:100]:
            _cache.pop(old, None)
    _cache[k] = (time.time(), data)
    return data
