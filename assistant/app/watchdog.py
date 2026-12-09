"""Wächter: hängt die App (z. B. eine blockierende Aufgabe), beendet sie sich selbst – Docker startet sie dann
sofort neu (restart: unless-stopped). Ein eigener Thread prüft, ob die Hauptschleife noch reagiert."""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

log = logging.getLogger(__name__)

BEAT_EVERY = 10      # Sekunden zwischen zwei Lebenszeichen der Hauptschleife
MAX_SILENCE = 180    # so lange darf die Hauptschleife höchstens hängen, dann Neustart

_last = time.monotonic()


async def _beat() -> None:
    global _last
    while True:
        _last = time.monotonic()
        await asyncio.sleep(BEAT_EVERY)


def _watch(max_silence: float, exit_fn) -> None:
    while True:
        time.sleep(BEAT_EVERY)
        silent = time.monotonic() - _last
        if silent > max_silence:
            log.critical("App reagiert seit %.0f s nicht – Neustart", silent)
            for h in logging.getLogger().handlers:
                try:
                    h.flush()
                except Exception:  # noqa: BLE001
                    pass
            exit_fn(1)
            return


def start(max_silence: float = MAX_SILENCE, exit_fn=os._exit) -> asyncio.Task:
    global _last
    _last = time.monotonic()
    task = asyncio.get_running_loop().create_task(_beat())
    threading.Thread(target=_watch, args=(max_silence, exit_fn), daemon=True, name="wächter").start()
    return task
