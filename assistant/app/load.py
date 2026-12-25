"""Server-Auslastung erkennen und Nutzerkonten sparsam bedienen – ohne dass Nachrichten verloren gehen.

- level(): "ok" | "busy" | "hoch" aus CPU-Last, Warteschlange der Nutzerkonten und Google-Überlastung (429/503).
  Jede API-Antwort trägt den Wert im Header X-YPA-Load → die App blendet dann einen Hinweis ein.
- Gründe werden gemerkt (note/report) → Admin sieht, WARUM „ausgelastet“ galt (Google-Limit, Prozessor, Warteschlange).
- GuestGate: Nutzerkonten teilen sich wenige KI-„Plätze“ (der Besitzer nie, er hat Vorrang). Ist kein Platz frei,
  wird die Nachricht NICHT verworfen: sie wartet im Hintergrund und die Antwort kommt später in den Chat (+ Push).
"""
from __future__ import annotations

import asyncio
import os
import time
from collections import deque

GUEST_SLOTS = 3          # gleichzeitige KI-Anfragen aller Nutzerkonten zusammen
WAIT_INLINE = 20         # so lange wartet die App direkt auf einen Platz, danach geht's im Hintergrund weiter
AI_BUSY_WINDOW = 60      # Sekunden nach einer Google-Überlastung gilt der Server als ausgelastet
NOTE_MERGE = 60          # gleicher Grund innerhalb dieser Sekunden -> nur Zähler erhöhen

_ai_busy_at = 0.0
_ai_busy_src = ""
EVENTS: deque = deque(maxlen=40)   # [{"t": Zeitstempel, "text": Grund, "n": Anzahl}] – neueste zuletzt
REPLIES: deque = deque(maxlen=200)  # Antwortzeiten seit dem Neustart: {"t", "s", "calls", "model", "tools"}


def reply_time(seconds: float, calls: int, model: str, tools: list[str]) -> None:
    """Wie lange eine Chat-Antwort gedauert hat (nur Zahlen, keine Inhalte) – für Admin › Auslastung."""
    REPLIES.append({"t": time.time(), "s": round(seconds, 1), "calls": calls, "model": model,
                    "tools": sorted(set(tools))[:6]})


def reply_stats() -> dict:
    xs = list(REPLIES)
    if not xs:
        return {"n": 0}
    ss = sorted(x["s"] for x in xs)
    return {"n": len(xs), "avg": round(sum(ss) / len(ss), 1), "median": ss[len(ss) // 2],
            "slow": sorted(xs, key=lambda x: -x["s"])[:5]}


def note(text: str) -> None:
    """Grund merken (für die Admin-Ansicht). Gleicher Grund kurz hintereinander zählt nur hoch."""
    now = time.time()
    for e in reversed(EVENTS):
        if e["text"] == text and now - e["last"] < NOTE_MERGE:
            e["n"] += 1
            e["last"] = now
            return
    EVENTS.append({"t": now, "last": now, "text": text, "n": 1})


def mark_ai_busy(source: str = "Chat", busy: bool = True) -> None:
    """Google (oder OpenAI) meldet Limit/Überlastung. busy=False: nur merken, aber KEIN „ausgelastet“-Hinweis
    (z. B. Abschreiben oder Stimme – die haben eigene Ersatzwege und bremsen den Chat nicht)."""
    global _ai_busy_at, _ai_busy_src
    note(f"KI-Anbieter: Limit oder überlastet ({source})" + ("" if busy else " – ohne Hinweis"))
    if busy:
        _ai_busy_at, _ai_busy_src = time.monotonic(), source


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


def reasons() -> list[str]:
    """Warum gilt der Server gerade als ausgelastet? Leer = alles ok."""
    out, cpu = [], cpu_ratio()
    if cpu >= 1.5:
        out.append(f"Prozessor voll ({cpu:.1f}× je Kern)")
    if gate.waiting >= 1:
        out.append(f"{gate.waiting} Nachricht(en) von Nutzerkonten warten auf einen Platz")
    if _ai_busy_at and time.monotonic() - _ai_busy_at < AI_BUSY_WINDOW:
        out.append(f"KI-Anbieter: Limit oder überlastet ({_ai_busy_src})")
    return out


def level() -> str:
    why = reasons()
    if not why:
        return "ok"
    for w in why:
        if not w.startswith("KI-Anbieter"):  # KI-Gründe wurden schon beim Fehler gemerkt
            note(w.split(" (")[0])
    return "hoch" if cpu_ratio() >= 2.5 or gate.waiting >= 6 else "busy"


def report() -> dict:
    """Für den Admin: Zustand jetzt + gemerkte Gründe (neueste zuerst)."""
    return {"level": level(), "now": reasons(), "cpu": round(cpu_ratio(), 2), "cores": os.cpu_count() or 1,
            "window": AI_BUSY_WINDOW, "replies": reply_stats(),
            "events": [{"t": int(e["t"]), "last": int(e["last"]), "text": e["text"], "n": e["n"]}
                       for e in reversed(EVENTS)]}


def busy() -> bool:
    return level() != "ok"
