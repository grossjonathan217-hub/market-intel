"""Server-Auslastung erkennen und Nutzerkonten sparsam bedienen – ohne dass Nachrichten verloren gehen.

- level(): "ok" | "busy" | "hoch" aus CPU-Last, Warteschlange der Nutzerkonten und Google-Überlastung (429/503).
  Jede API-Antwort trägt den Wert im Header X-YPA-Load → die App blendet dann einen Hinweis ein.
- GuestGate: Nutzerkonten teilen sich wenige KI-„Plätze“ (der Besitzer nie, er hat Vorrang). Ist kein Platz frei,
  wird die Nachricht NICHT verworfen: sie wartet im Hintergrund und die Antwort kommt später in den Chat (+ Push).
"""
from __future__ import annotations

import asyncio
import os
import time

GUEST_SLOTS = 3          # gleichzeitige KI-Anfragen aller Nutzerkonten zusammen
WAIT_INLINE = 20         # so lange wartet die App direkt auf einen Platz, danach geht's im Hintergrund weiter
AI_BUSY_WINDOW = 180     # Sekunden nach einer Google-Überlastung gilt der Server als ausgelastet

_ai_busy_at = 0.0


def mark_ai_busy() -> None:
    global _ai_busy_at
    _ai_busy_at = time.monotonic()


def cpu_ratio() -> float:
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (OSError, AttributeError):
        return 0.0


class GuestGate:
    def __init__(self, slots: int = GUEST_SLOTS):
        self.slots = slots
        self._sem: asyncio.Semaphore | None = None
        self.waiting = 0     # warten auf einen Platz (direkt oder im Hintergrund)
        self.active = 0

    @property
    def sem(self) -> asyncio.Semaphore:
        if self._sem is None:
            self._sem = asyncio.Semaphore(self.slots)
        return self._sem

    async def acquire(self, timeout: float | None) -> bool:
        self.waiting += 1
        try:
            if timeout is None:
                await self.sem.acquire()
            else:
                await asyncio.wait_for(self.sem.acquire(), timeout)
        except asyncio.TimeoutError:
            return False
        finally:
            self.waiting -= 1
        self.active += 1
        return True

    def release(self) -> None:
        self.active -= 1
        self.sem.release()


gate = GuestGate()


class guest_slot:
    """Hintergrund-KI eines Nutzerkontos (Routinen, Beobachten, Aufträge) teilt sich dieselben wenigen Plätze wie
    der Chat – optional mit kleiner Zufallsverzögerung, damit nicht alle Konten zur selben Minute starten.
    Der Besitzer wartet nie. Wartende Hintergrund-Aufgaben lösen KEINEN „ausgelastet“-Hinweis aus."""

    def __init__(self, svc, spread: float = 0):
        self.on = bool(getattr(svc, "guest", False))
        self.spread = spread

    async def __aenter__(self):
        if not self.on:
            return self
        if self.spread:
            import random
            await asyncio.sleep(random.uniform(0, self.spread))
        await gate.sem.acquire()
        gate.active += 1
        return self

    async def __aexit__(self, *exc):
        if self.on:
            gate.release()
        return False


def level() -> str:
    cpu = cpu_ratio()
    ai_busy = _ai_busy_at and time.monotonic() - _ai_busy_at < AI_BUSY_WINDOW
    if cpu >= 2.5 or gate.waiting >= 6:
        return "hoch"
    if cpu >= 1.5 or gate.waiting >= 1 or ai_busy:
        return "busy"
    return "ok"


def busy() -> bool:
    return level() != "ok"
