"""Gemini kostenlos oder kostenpflichtig – umschaltbar im Admin-Konto.

Kostenlos: der Schlüssel aus der Server-Einrichtung (GEMINI_API_KEY, Projekt ohne Abrechnung).
Kostenpflichtig: ein zweiter Schlüssel aus einem Google-Projekt MIT hinterlegter Zahlungskarte
(Google AI Studio → Abrechnung). Die Karte selbst liegt bei Google – die App kann sie weder sehen noch
belasten. Umschalten geht erst, wenn der Schlüssel geprüft ist und der Admin bestätigt hat, dass die
Abrechnung (Karte) bei Google eingerichtet ist.
"""
from __future__ import annotations

import httpx

KEY = "gemini_paid"  # {"key": verschlüsselt, "on": bool, "billing": ISO, "checked": ISO}
_ROOT = None
_cache: dict = {}


def config(root) -> dict:
    return root.store.get(KEY) or {}


def status(root) -> dict:
    c = config(root)
    return {"has_key": bool(c.get("key")), "billing": bool(c.get("billing")), "on": bool(c.get("on")),
            "checked": c.get("checked"), "mode": "kostenpflichtig" if active_key(root) else "kostenlos"}


def active_key(root) -> str:
    """Schlüssel des bezahlten Projekts, wenn eingeschaltet – sonst "" (dann gilt der kostenlose)."""
    c = config(root)
    if not (c.get("on") and c.get("billing") and c.get("key")):
        return ""
    if _cache.get("sealed") != c["key"]:
        from .tenants import unseal
        _cache.update(sealed=c["key"], plain=unseal(root.settings.data_dir, c["key"]))
    return _cache["plain"]


def current(default: str) -> str:
    """Welcher Gemini-Schlüssel gerade gilt (für alle Konten)."""
    try:
        return (active_key(_ROOT) if _ROOT is not None else "") or default
    except Exception:  # noqa: BLE001 - lieber kostenlos weiterlaufen als ausfallen
        return default


async def verify(key: str) -> bool:
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1},
                        headers={"x-goog-api-key": key})
    return r.status_code == 200


def save(root, key: str | None = None, billing: bool | None = None, on: bool | None = None) -> dict:
    from .tenants import seal
    c = config(root)
    now = root.now().isoformat(timespec="minutes")
    if key is not None:
        c.update(key=seal(root.settings.data_dir, key), checked=now)
    if billing is not None:
        c["billing"] = now if billing else None
        if not billing:
            c["on"] = False
    if on is not None:
        if on and not (c.get("key") and c.get("billing")):
            raise ValueError("Erst den Schlüssel des bezahlten Projekts prüfen und die Abrechnung bestätigen.")
        c["on"] = bool(on)
    root.store.set(KEY, c)
    return status(root)
