"""Küchendienst (Standard: montags und dienstags).

Ablauf pro Küchendienst-Tag:
1. Um KITCHEN_FIRST_ASK (15:00) fragt der Bot: „Hast du den Küchendienst schon erledigt?“
2. „Ja“  -> Ruhe bis 20:00, dann die Abend-Erinnerung.
   „Nein“ (oder keine Antwort) -> der Bot hakt alle KITCHEN_NAG_MINUTES Minuten von selbst nach,
   bis du „Ja“ sagst.
3. Um 20:00 erinnert er dich und fragt wieder. Gleiche Regeln: „Ja“ -> fertig für heute,
   „Nein“ -> er fordert dich weiter regelmäßig auf.
4. Ab KITCHEN_STOP (22:30) ist Ruhe.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from .services import Services

YES = {"ja", "jap", "jo", "yes", "jup", "erledigt", "fertig", "done", "hab ich", "habe ich", "schon erledigt",
       "ja erledigt", "ja, erledigt", "ja fertig", "ja hab ich", "ja habe ich", "ja schon"}
NO = {"nein", "nö", "noe", "nee", "ne", "no", "noch nicht", "nein noch nicht", "nein, noch nicht", "später",
      "spaeter", "gleich", "mach ich gleich", "nein mach ich gleich"}

BUTTONS = ["Ja, erledigt", "Nein, noch nicht"]


def classify(text: str) -> bool | None:
    t = re.sub(r"[!.?👍✅❌]+", "", text.strip().lower()).strip()
    if t in YES:
        return True
    if t in NO:
        return False
    return None


def _key(now: datetime) -> str:
    return f"kitchen:{now.date().isoformat()}"


def _at(now: datetime, hhmm) -> datetime:
    return now.replace(hour=hhmm.hour, minute=hhmm.minute, second=0, microsecond=0)


class _Cfg:
    """Einstellungen aus .env, im Chat überschreibbar (gespeichert unter kv 'kitchen_cfg')."""

    def __init__(self, svc: Services):
        s, o = svc.settings, svc.store.get("kitchen_cfg", {})
        self.on = o.get("on", True)
        self.kitchen_days = o.get("days", s.kitchen_days)
        self.kitchen_first_ask = o.get("first_ask", s.kitchen_first_ask)
        self.kitchen_evening = o.get("evening", s.kitchen_evening)
        self.kitchen_nag_minutes = int(o.get("nag_minutes", s.kitchen_nag_minutes))
        self.kitchen_stop = s.kitchen_stop
        self.t = s.t


def cfg(svc: Services) -> _Cfg:
    return _Cfg(svc)


def configure(svc: Services, on: bool | None = None, days: list[int] | None = None, first_ask: str | None = None,
              evening: str | None = None, nag_minutes: int | None = None) -> dict:
    o = svc.store.get("kitchen_cfg", {})
    for k, v in (("on", on), ("days", days), ("first_ask", first_ask), ("evening", evening),
                 ("nag_minutes", nag_minutes)):
        if v not in (None, [], ""):
            o[k] = v
    svc.store.set("kitchen_cfg", o)
    c = cfg(svc)
    names = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    return {"an": c.on, "tage": ", ".join(names[d] for d in c.kitchen_days), "erste_frage": c.kitchen_first_ask,
            "abend": c.kitchen_evening, "nachhaken_alle_min": c.kitchen_nag_minutes}


def is_kitchen_day(svc: Services, now: datetime) -> bool:
    c = cfg(svc)
    return c.on and now.weekday() in c.kitchen_days


def state(svc: Services, now: datetime) -> dict:
    return svc.store.get(_key(now), {"phase": "day", "status": "idle", "last_sent": None})


def awaiting_answer(svc: Services, now: datetime) -> bool:
    return is_kitchen_day(svc, now) and state(svc, now)["status"] in ("awaiting", "nagging")


async def tick(svc: Services, now: datetime) -> None:
    """Wird jede Minute aufgerufen."""
    s = cfg(svc)
    if not is_kitchen_day(svc, now) or now >= _at(now, s.t(s.kitchen_stop)):
        return
    st = state(svc, now)
    evening = _at(now, s.t(s.kitchen_evening))
    first = _at(now, s.t(s.kitchen_first_ask))

    if now >= evening and st["phase"] == "day":
        st.update(phase="evening", status="awaiting", last_sent=now.isoformat())
        svc.store.set(_key(now), st)
        await svc.wa.send_buttons("🍽️ Erinnerung Küchendienst (Abend): Hast du ihn schon erledigt?", BUTTONS)
        return

    if st["status"] == "idle" and st["phase"] == "day" and now >= first:
        st.update(status="awaiting", last_sent=now.isoformat())
        svc.store.set(_key(now), st)
        await svc.wa.send_buttons("🍽️ Heute hast du Küchendienst. Hast du ihn schon erledigt?", BUTTONS)
        return

    if st["status"] in ("awaiting", "nagging") and st["last_sent"]:
        if now - datetime.fromisoformat(st["last_sent"]) >= timedelta(minutes=s.kitchen_nag_minutes):
            st.update(status="nagging", last_sent=now.isoformat())
            svc.store.set(_key(now), st)
            await svc.wa.send_buttons("⏰ Küchendienst ist noch offen – bitte jetzt erledigen! Schon gemacht?", BUTTONS)


def answer(svc: Services, now: datetime, done: bool) -> str:
    """Verarbeitet deine Antwort und gibt den Antworttext zurück."""
    s = cfg(svc)
    if not is_kitchen_day(svc, now):
        return "Heute ist kein Küchendienst-Tag 🙂"
    st = state(svc, now)
    if now >= _at(now, s.t(s.kitchen_evening)):
        st["phase"] = "evening"
    if done:
        st.update(status="done", last_sent=now.isoformat())
        svc.store.set(_key(now), st)
        if st["phase"] == "day":
            return f"Super, danke! ✅ Ich erinnere dich um {s.kitchen_evening} Uhr nochmal."
        return "Perfekt, Küchendienst für heute komplett erledigt ✅"
    st.update(status="nagging", last_sent=now.isoformat())
    svc.store.set(_key(now), st)
    return f"Okay. Ich frage in {s.kitchen_nag_minutes} Minuten wieder nach – bitte nicht vergessen! 🍽️"
