"""Bildschirmzeit: Apple lässt keinen Server an die echte Bildschirmzeit. Deshalb melden iPhone-Automationen
(„App wird geöffnet/geschlossen“ → Kurzbefehl ruft /api/screen auf) jede Nutzung; der Bot zählt selbst mit.

- „Stups“: Bist du am Stück länger als X Minuten in einer App, schreibt er dir (mit deinen offenen To-dos).
- Tageslimit: Ist die Zeit heute über dem Limit, sagt er dir Bescheid (und erinnert alle 15 Min. erneut).
Alles lässt sich im Chat einstellen, ändern und entfernen.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from .services import Services

log = logging.getLogger(__name__)

LIMITS = "screen_limits"   # {key: {"name", "limit": Min./Tag oder None, "nudge": Min. am Stück oder None}}
STATE = "screen_state"     # {key: {"name", "day", "used": Sek. heute, "open_since", "nudged", "limit_at"}}
DEFAULT_NUDGE = 30         # ohne eigene Einstellung: Stups nach 30 Min. am Stück
MAX_SESSION = 4 * 3600     # fehlt das „geschlossen“-Signal, zählen höchstens 4 Std.
REPEAT_MIN = 15            # nach erreichtem Limit alle 15 Min. erneut erinnern


def _key(app: str) -> str:
    return " ".join((app or "").lower().split())


def limits(svc: Services) -> dict:
    return svc.store.get(LIMITS) or {}


def _state(svc: Services) -> dict:
    return svc.store.get(STATE) or {}


def _fix_day(entry: dict, now: datetime) -> dict:
    today = now.date().isoformat()
    if entry.get("day") != today:
        entry.update(day=today, used=0, limit_at=None)
        if entry.get("open_since"):  # über Mitternacht offen: ab 0 Uhr neu zählen
            midnight = datetime.combine(now.date(), datetime.min.time(), now.tzinfo)
            entry["open_since"] = max(datetime.fromisoformat(entry["open_since"]), midnight).isoformat()
    return entry


def _session(entry: dict, now: datetime) -> float:
    if not entry.get("open_since"):
        return 0
    return min(max((now - datetime.fromisoformat(entry["open_since"])).total_seconds(), 0), MAX_SESSION)


def used_minutes(entry: dict, now: datetime) -> int:
    return int((entry.get("used", 0) + _session(entry, now)) // 60)


def set_limit(svc: Services, app: str, limit: int | None = None, nudge: int | None = None) -> dict:
    data = limits(svc)
    k = _key(app)
    cur = data.get(k, {"name": app.strip(), "limit": None, "nudge": DEFAULT_NUDGE})
    if limit is not None:
        cur["limit"] = int(limit) if int(limit) > 0 else None
    if nudge is not None:
        cur["nudge"] = int(nudge) if int(nudge) > 0 else None
    data[k] = cur
    svc.store.set(LIMITS, data)
    return cur


def remove_limit(svc: Services, app: str) -> bool:
    data = limits(svc)
    k = _key(app)
    if k not in data:
        return False
    del data[k]
    svc.store.set(LIMITS, data)
    return True


def event(svc: Services, app: str, action: str, now: datetime | None = None) -> str:
    """Vom Kurzbefehl: app wurde geöffnet ('open') oder geschlossen ('close')."""
    now = now or svc.now()
    app = (app or "").strip()
    if not app:
        return "app fehlt"
    k = _key(app)
    state = _state(svc)
    entry = _fix_day(state.get(k, {"name": app}), now)
    entry["name"] = app
    opening = (action or "").lower() in ("open", "auf", "geöffnet", "geoeffnet", "an", "start")
    if entry.get("open_since"):  # laufende Sitzung abschließen
        entry["used"] = entry.get("used", 0) + _session(entry, now)
        entry["open_since"] = None
    if opening:
        entry["open_since"] = now.isoformat()
        entry["nudged"] = False
    state[k] = entry
    svc.store.set(STATE, state)
    return f"ok: {app} {'offen' if opening else 'zu'}, heute {used_minutes(entry, now)} Min."


def overview(svc: Services, now: datetime | None = None) -> list[dict]:
    now = now or svc.now()
    state, lim = _state(svc), limits(svc)
    out = []
    for k in sorted(set(state) | set(lim)):
        entry = _fix_day(dict(state.get(k, {})), now)
        cfg = lim.get(k, {})
        out.append({"app": cfg.get("name") or entry.get("name") or k, "heute_min": used_minutes(entry, now),
                    "gerade_offen": bool(entry.get("open_since")),
                    "tageslimit_min": cfg.get("limit") if k in lim else None,
                    "stups_nach_min": cfg.get("nudge") if k in lim else DEFAULT_NUDGE,
                    "eigene_einstellung": k in lim})
    return out


def _todo_lines(svc: Services, n: int = 3) -> str:
    today = svc.now().date().isoformat()
    todos = [t for t in svc.store.open_todos() if not t.get("due") or t["due"] <= today][:n]
    if not todos:
        return ""
    return "\n\nOffen bei dir:\n" + "\n".join(f"• {t['text']}" for t in todos)


async def tick(svc: Services, now: datetime) -> None:
    """Jede Minute: läuft gerade eine App zu lange oder ist das Tageslimit erreicht?"""
    state = _state(svc)
    if not any(e.get("open_since") for e in state.values()):
        return
    lim = limits(svc)
    changed = False
    for k, entry in state.items():
        if not entry.get("open_since"):
            continue
        _fix_day(entry, now)
        session = _session(entry, now)
        if session >= MAX_SESSION:  # „geschlossen“ kam nie an – Sitzung beenden
            entry["used"] = entry.get("used", 0) + session
            entry["open_since"] = None
            changed = True
            continue
        cfg = lim.get(k, {"limit": None, "nudge": DEFAULT_NUDGE})
        name = cfg.get("name") or entry.get("name") or k
        total = used_minutes(entry, now)
        limit = cfg.get("limit")
        if limit and total >= limit:
            last = entry.get("limit_at")
            if not last or now - datetime.fromisoformat(last) >= timedelta(minutes=REPEAT_MIN):
                first = not last
                entry["limit_at"] = now.isoformat()
                entry["nudged"] = True
                changed = True
                msg = (f"⛔ *Limit erreicht:* Du warst heute schon *{total} Min.* auf {name} "
                       f"(dein Limit: {limit} Min.).\nLeg das Handy weg und konzentrier dich wieder aufs Wesentliche 💪"
                       if first else
                       f"⛔ Immer noch auf {name} – heute schon *{total} Min.* (Limit {limit} Min.). Zeit aufzuhören!")
                await svc.wa.send(msg + _todo_lines(svc))
            continue
        nudge = cfg.get("nudge")
        if nudge and not entry.get("nudged") and session >= nudge * 60:
            entry["nudged"] = True
            changed = True
            await svc.wa.send(f"📱 Du bist schon *{int(session // 60)} Min.* am Stück auf {name}. "
                              f"Wie wär's, wenn du lieber deine To-dos abarbeitest?" + _todo_lines(svc))
    if changed:
        svc.store.set(STATE, state)
