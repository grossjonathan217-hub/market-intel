"""Updates aus der App: der Admin installiert neue Versionen per Knopfdruck, alle Konten sehen währenddessen das
drehende Logo und die App lädt sich danach von selbst neu. Den eigentlichen Neubau macht deploy/auto_update.sh auf
dem Server (systemd-Timer, jede Minute) – der Container selbst bekommt dafür bewusst KEINEN Zugriff auf Docker.

Dateien in data/ (geschrieben vom Skript bzw. von hier):
  update_available.txt  Änderungen, die bei GitHub bereitliegen (eine Zeile je Änderung)
  update_request        Admin hat „Jetzt installieren“ gedrückt
  update_auto           neue Versionen automatisch installieren
  update_state.txt      "building …" | "restarting …" | "done …" | "fehlgeschlagen …"
  last_update_check.txt wann das Skript zuletzt nachgesehen hat (zeigt, ob der Timer läuft)
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime

AVAILABLE, REQUEST, AUTO = "update_available.txt", "update_request", "update_auto"
STATE, CHECK = "update_state.txt", "last_update_check.txt"
MAX_UPDATE_SEC = 30 * 60      # länger dauert kein Update – danach gilt es nicht mehr als „läuft“
DONE_SHOW_SEC = 15 * 60       # so lange zeigt die App nach einem Update das grüne Häkchen

_cache: dict[str, tuple[float, dict]] = {}


def _read(data_dir: str, name: str) -> str | None:
    try:
        with open(os.path.join(data_dir, name), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def _age(data_dir: str, name: str) -> float | None:
    try:
        return time.time() - os.path.getmtime(os.path.join(data_dir, name))
    except OSError:
        return None


def state(data_dir: str) -> dict:
    """Läuft gerade ein Update? Wird bei jeder API-Antwort gebraucht -> 5 Sekunden zwischengespeichert."""
    hit = _cache.get(data_dir)
    if hit and time.monotonic() - hit[0] < 5:
        return hit[1]
    raw = _read(data_dir, STATE) or ""
    word = raw.split(" ", 1)[0] if raw else ""
    age = _age(data_dir, STATE)
    requested = os.path.exists(os.path.join(data_dir, REQUEST))
    running = (word in ("building", "restarting") and age is not None and age < MAX_UPDATE_SEC) or requested
    res = {"state": word or None, "updating": running, "failed": word == "fehlgeschlagen" and (age or 1e9) < 86400,
           "requested": requested,
           # gerade fertig geworden -> die App zeigt ein grünes Häkchen (15 Minuten lang)
           "done": word == "done" and not running and age is not None and age < DONE_SHOW_SEC}
    _cache[data_dir] = (time.monotonic(), res)
    return res


def view(data_dir: str) -> dict:
    lines = [ln.strip() for ln in (_read(data_dir, AVAILABLE) or "").splitlines() if ln.strip()]
    chk = _age(data_dir, CHECK)
    st = state(data_dir)
    return {"available": lines[:20], "auto": os.path.exists(os.path.join(data_dir, AUTO)),
            "timer_ok": chk is not None and chk < 20 * 60,
            "last_check": datetime.fromtimestamp(time.time() - chk).isoformat(timespec="minutes") if chk is not None else None,
            **st}


def request(data_dir: str) -> None:
    with open(os.path.join(data_dir, REQUEST), "w") as f:
        f.write(datetime.now().isoformat(timespec="minutes"))
    _cache.pop(data_dir, None)


def set_auto(data_dir: str, on: bool) -> None:
    path = os.path.join(data_dir, AUTO)
    if on:
        open(path, "w").close()
    elif os.path.exists(path):
        os.remove(path)


def app_version(web_dir: str) -> str:
    """Version der App-Hülle (aus sw.js) – ändert sie sich, lädt die App sich selbst neu."""
    try:
        with open(os.path.join(web_dir, "sw.js"), encoding="utf-8") as f:
            m = re.search(r'CACHE = "([^"]+)"', f.read())
        return m.group(1) if m else ""
    except OSError:
        return ""
