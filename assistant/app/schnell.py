"""Sofort antworten, im Hintergrund auffrischen: Kalender-Monate und Postfach.

iCloud und Gmail brauchen oft mehrere Sekunden. Die App bekommt deshalb immer gleich den letzten Stand
(mit stale=True) und holt den frischen mit ?wait=1 nach. Je Konto und Aufgabe läuft höchstens ein Abruf.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)
MONTHS_KEY = "cal_months"   # {"src", "gen", "m": {"2027-01": {"ts", "ev"}}} – im Tresor des Kontos
MONTH_TTL = 120             # Sekunden: so lange gilt ein Monat als frisch
MONTHS_MAX = 8


def _running(svc) -> dict[str, asyncio.Task]:
    """Laufende Abrufe dieses Kontos. Sie hängen direkt am Tresor des Kontos – so kann nie ein Abruf (und damit
    fremde Daten) bei einem anderen Konto landen, auch wenn Konten aus dem Speicher fallen und neu geladen werden."""
    d = getattr(svc.store, "_schnell", None)
    if d is None:
        d = svc.store._schnell = {}
    return d


def refresh(svc, name: str, load: Callable[[], Awaitable]) -> asyncio.Task:
    """Abruf im Hintergrund starten (oder den laufenden zurückgeben)."""
    tasks = _running(svc)
    t = tasks.get(name)
    if t is None or t.done():
        for k in [k for k, x in tasks.items() if x.done()]:
            tasks.pop(k, None)
        t = tasks[name] = asyncio.create_task(load())
        t.add_done_callback(lambda x: x.cancelled() or x.exception() and log.info("Hintergrund %s: %s", name, x.exception()))
    return t


async def settle(svc, prefix: str, timeout: float = 25) -> None:
    """Auf die laufenden Abrufe dieses Kontos warten (ohne sie bei Zeitüberschreitung abzubrechen)."""
    ts = [t for n, t in _running(svc).items() if n.startswith(prefix) and not t.done()]
    if ts:
        await asyncio.wait(ts, timeout=timeout)


def _source(cal) -> str:
    """Kennung des verbundenen Kalenders: nach einem Wechsel gilt der alte Zwischenspeicher nicht mehr."""
    return hashlib.sha256(f"{type(cal).__name__}|{getattr(cal, 'url', '')}|{getattr(cal, 'user', '')}".encode()).hexdigest()[:12]


def _months(svc) -> dict:
    c = svc.store.get(MONTHS_KEY) or {}
    src = _source(svc.calendar)
    return c if c.get("src") == src else {"src": src, "gen": c.get("gen", 0) + 1, "m": {}}


async def month(svc, m: str, load: Callable[[], Awaitable[list]], wait: bool = False) -> tuple[list, bool]:
    """(Termine des Monats, noch nicht aktuell?). Nur beim allerersten Mal wird auf den Kalender gewartet."""
    if getattr(svc.calendar, "local", False):  # App-Kalender liegt auf dem eigenen Server – immer direkt
        return await load(), False
    now = svc.now().timestamp()
    hit = _months(svc)["m"].get(m)
    if hit and 0 <= now - hit["ts"] < MONTH_TTL:
        return hit["ev"], False

    async def run() -> list:
        gen = _months(svc)["gen"]
        ev = await load()
        c = _months(svc)
        # Hat sich währenddessen etwas geändert, gilt das Ergebnis nur als „alt“ und wird gleich nochmal geholt
        c["m"][m] = {"ts": svc.now().timestamp() if c["gen"] == gen else 0, "ev": ev}
        for old in sorted(c["m"], key=lambda k: c["m"][k]["ts"])[:-MONTHS_MAX]:
            if old != m:
                c["m"].pop(old)
        svc.store.set(MONTHS_KEY, c)
        return ev
    task = refresh(svc, f"cal:{m}", run)
    if hit and not wait:
        return hit["ev"], True
    return await asyncio.shield(task), False


def months_changed(svc, event: dict | None = None) -> None:
    """Kalender wurde geändert: gemerkte Monate sind alt. Ein neuer Termin steht sofort schon mit drin."""
    c = _months(svc)
    c["gen"] += 1
    for m in c["m"].values():
        m["ts"] = 0
        if event and m["ev"] is not None:
            m["ev"] = sorted([*m["ev"], event], key=lambda e: (e["date"], e.get("time") or ""))
    svc.store.set(MONTHS_KEY, c)
