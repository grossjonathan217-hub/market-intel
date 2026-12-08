"""Licht-Szenen, Sonnenaufgangs-Wecklicht, Fokus-Timer (Pomodoro) und „Gute Nacht“."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from .integrations.untis import school_span
from .services import Services

log = logging.getLogger(__name__)

SCENES = {
    "lernen": {"color_temp_k": 6000, "brightness": 100, "label": "📚 Lernmodus (hell, kühl)"},
    "lesen": {"color_temp_k": 4000, "brightness": 80, "label": "📖 Lesen (neutral)"},
    "chillen": {"color_temp_k": 2700, "brightness": 35, "label": "🛋️ Chillen (warm, gedimmt)"},
    "film": {"color": "blau", "brightness": 12, "label": "🎬 Film (dunkelblau)"},
    "party": {"color": "lila", "brightness": 100, "dynamic": ["party", "disco", "rhythm", "dance"],
              "label": "🎉 Party"},
    "gute nacht": {"color_temp_k": 2200, "brightness": 8, "label": "🌙 Gute Nacht (aus in 15 Min)"},
}
ALIASES = {"lern": "lernen", "fokus": "lernen", "konzentration": "lernen", "arbeiten": "lernen",
           "entspannen": "chillen", "chill": "chillen", "relax": "chillen", "kino": "film", "disco": "party",
           "gutenacht": "gute nacht", "nacht": "gute nacht", "schlafen": "gute nacht"}

GOODNIGHT_OFF_MIN = 15
WAKE_KEY = "wake_light"
POMO_KEY = "pomodoro"


def scene_name(scene: str) -> str | None:
    s = scene.strip().lower()
    if s in SCENES:
        return s
    for k, v in ALIASES.items():
        if k in s:
            return v
    for k in SCENES:
        if k in s:
            return k
    return None


async def apply_scene(svc: Services, scene: str, device: str | None = None) -> dict:
    if not svc.govee.configured:
        return {"error": "Govee ist noch nicht eingerichtet (GOVEE_API_KEY)"}
    name = scene_name(scene)
    if not name:
        return {"error": f"Unbekannte Szene '{scene}'. Möglich: {', '.join(SCENES)}"}
    sc = SCENES[name]
    lamps = []
    if sc.get("dynamic"):
        lamps = await svc.govee.dynamic_scene(device, sc["dynamic"])
    if not lamps:
        try:
            lamps = await svc.govee.control(device, True, sc["brightness"], sc.get("color"), sc.get("color_temp_k"))
        except Exception:  # noqa: BLE001 – manche Lampen können keine Farbtemperatur -> Ersatzfarbe
            if not sc.get("color_temp_k"):
                raise
            fallback = "warmweiß" if sc["color_temp_k"] < 4000 else "weiß"
            lamps = await svc.govee.control(device, True, sc["brightness"], fallback)
    if name == "gute nacht":
        svc.store.set("lights_off_at", (svc.now() + timedelta(minutes=GOODNIGHT_OFF_MIN)).isoformat())
    return {"ok": True, "scene": sc["label"], "lights": lamps}


# --- Sonnenaufgangs-Wecklicht ------------------------------------------------
def wake_config(svc: Services) -> dict:
    return svc.store.get(WAKE_KEY, {"enabled": False, "mode": "auto", "time": "06:30", "offset": 75,
                                    "duration": 20, "days": [0, 1, 2, 3, 4], "device": None})


async def wake_time(svc: Services, day) -> datetime | None:
    cfg = wake_config(svc)
    if not cfg.get("enabled"):
        return None
    tz = svc.settings.tz
    from .alarm import alarm_for
    a = await alarm_for(svc, day)
    if a:  # gestellter Wecker hat Vorrang: das Licht ist genau zur Weckzeit ganz hell
        h, m = a["time"].split(":")
        return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=tz)
    if cfg.get("mode") == "auto":  # an Schultagen: erste Stunde minus Vorlauf
        lessons = await svc.lessons(day)
        span = school_span(lessons) if lessons else None
        return span[0] - timedelta(minutes=int(cfg.get("offset", 75))) if span else None
    if day.weekday() not in cfg.get("days", []):
        return None
    h, m = cfg.get("time", "06:30").split(":")
    return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=tz)


async def wake_tick(svc: Services, now: datetime) -> None:
    if not svc.govee.configured:
        return
    cfg = wake_config(svc)
    if not cfg.get("enabled"):
        return
    wake = await wake_time(svc, now.date())
    if wake is None:
        return
    dur = timedelta(minutes=int(cfg.get("duration", 20)))
    if not (wake - dur <= now <= wake + timedelta(minutes=1)):
        return
    progress = min(1.0, max(0.0, (now - (wake - dur)) / dur))
    brightness = max(1, round(100 * progress))
    kelvin = int(2000 + 3500 * progress)  # erst rot-warm wie Morgenrot, dann tageslichtweiß
    key = f"wake:{now.date().isoformat()}"
    if svc.store.get(key) == brightness:
        return
    svc.store.set(key, brightness)
    try:
        await svc.govee.control(cfg.get("device"), True, brightness, None, kelvin)
    except Exception:  # noqa: BLE001
        await svc.govee.control(cfg.get("device"), True, brightness, "orange" if progress < 0.5 else "warmweiß")


# --- Fokus-Timer (Pomodoro) --------------------------------------------------
def pomodoro_state(svc: Services) -> dict | None:
    return svc.store.get(POMO_KEY)


def pomodoro_focus_active(svc: Services, now: datetime | None = None) -> bool:
    st = pomodoro_state(svc)
    return bool(st and st["phase"] == "focus" and (now or svc.now()) < datetime.fromisoformat(st["ends"]))


async def _scene_quiet(svc: Services, scene: str) -> None:
    try:
        if svc.govee.configured:
            await apply_scene(svc, scene)
    except Exception:  # noqa: BLE001
        log.exception("Szene %s fehlgeschlagen", scene)


async def start_pomodoro(svc: Services, minutes: int = 25, pause: int = 5, rounds: int = 4,
                         lights: bool = True) -> dict:
    now = svc.now()
    st = {"phase": "focus", "round": 1, "rounds": max(1, int(rounds)), "focus": max(1, int(minutes)),
          "pause": max(1, int(pause)), "lights": bool(lights),
          "ends": (now + timedelta(minutes=max(1, int(minutes)))).isoformat()}
    svc.store.set(POMO_KEY, st)
    if lights:
        await _scene_quiet(svc, "lernen")
    return {"ok": True, "ends": f"{datetime.fromisoformat(st['ends']):%H:%M}", "rounds": st["rounds"]}


def stop_pomodoro(svc: Services) -> dict:
    was = pomodoro_state(svc) is not None
    svc.store.set(POMO_KEY, None)
    return {"ok": was}


async def pomodoro_tick(svc: Services, now: datetime) -> None:
    st = pomodoro_state(svc)
    if not st or now < datetime.fromisoformat(st["ends"]):
        return
    if st["phase"] == "focus":
        if st["round"] >= st["rounds"]:
            svc.store.set(POMO_KEY, None)
            await svc.wa.send(f"🎉 Fokus-Session fertig – {st['rounds']}× {st['focus']} Minuten geschafft. Stark!")
            if st["lights"]:
                await _scene_quiet(svc, "chillen")
            return
        st.update(phase="pause", ends=(now + timedelta(minutes=st["pause"])).isoformat())
        svc.store.set(POMO_KEY, st)
        await svc.wa.send(f"☕ Pause! {st['pause']} Minuten durchatmen (Runde {st['round']}/{st['rounds']} geschafft).")
        if st["lights"]:
            await _scene_quiet(svc, "chillen")
    else:
        st.update(phase="focus", round=st["round"] + 1, ends=(now + timedelta(minutes=st["focus"])).isoformat())
        svc.store.set(POMO_KEY, st)
        await svc.wa.send(f"▶️ Weiter geht's: Runde {st['round']}/{st['rounds']}, {st['focus']} Minuten Fokus.")
        if st["lights"]:
            await _scene_quiet(svc, "lernen")


async def goodnight_tick(svc: Services, now: datetime) -> None:
    at = svc.store.get("lights_off_at")
    if at and now >= datetime.fromisoformat(at):
        svc.store.set("lights_off_at", None)
        if svc.govee.configured:
            await svc.govee.control(None, power=False)


async def tick(svc: Services, now: datetime) -> None:
    for fn in (pomodoro_tick, goodnight_tick, wake_tick):
        try:
            await fn(svc, now)
        except Exception:  # noqa: BLE001
            log.exception("Licht-Zeitsteuerung %s fehlgeschlagen", fn.__name__)


# --- Schnelle Licht-Befehle ohne KI ---------------------------------------------------------------------
import re as _re

from .integrations.govee import COLORS as _COLORS

_LAMP = r"(?:alle\s+)?(?:das\s+|die\s+|mein(?:e)?\s+)?(?:alle\s+)?(?:licht(?:er)?|lampen?|leds?|led-streifen)"
_NIGHT = _re.compile(r"^(?:gute\s*nacht|gn8?|n8|nacht|ich\s+(?:geh(?:e)?|gehe\s+jetzt|geh\s+jetzt)\s+(?:jetzt\s+)?schlafen"
                     r"|ich\s+bin\s+(?:jetzt\s+)?(?:im\s+bett|schlafen))(?:\s+[\U0001F300-\U0001FAFF\u2600-\u27BF]+)*$")
_POWER = _re.compile(r"^(?:bitte\s+)?(?:mach(?:e)?\s+|schalt(?:e)?\s+)?" + _LAMP + r"\s+(?P<p>an|aus|ein|ab)(?:\s*(?:machen|schalten))?(?:\s+bitte)?$")
_COLOR = _re.compile(r"^(?:mach(?:e)?\s+)?" + _LAMP + r"\s+(?:auf\s+|in\s+)?(?P<c>[a-zäöüß]+)(?:\s+machen)?$")
_DIM = _re.compile(r"^(?:mach(?:e)?\s+|stell(?:e)?\s+)?" + _LAMP + r"\s+(?:auf\s+)?(?P<b>\d{1,3})\s*(?:%|prozent)$")


async def quick_answer(svc: Services, text: str) -> str | None:
    """„Licht an“, „Licht aus“, „Licht blau“, „Licht 30%“ – sofort, ohne KI."""
    t = _re.sub(r"\s+", " ", (text or "").lower().strip().rstrip(".!?")).strip()
    power = brightness = color = None
    if _NIGHT.match(t):
        return await goodnight_now(svc)
    if m := _POWER.match(t):
        power = m["p"] in ("an", "ein")
    elif m := _DIM.match(t):
        brightness = max(1, min(100, int(m["b"])))
        power = True
    elif (m := _COLOR.match(t)) and m["c"] in _COLORS:
        color, power = m["c"], True
    else:
        return None
    if not svc.govee.configured:
        return "💡 Govee ist noch nicht eingerichtet – auf dem Server: ./deploy/einrichten.sh govee"
    try:
        lamps = await svc.govee.control(None, power, brightness, color)
    except Exception as e:  # noqa: BLE001
        log.exception("Licht-Schnellbefehl fehlgeschlagen")
        return f"⚠️ Licht ging nicht: {e}"
    if not lamps:
        return "💡 Ich finde keine Lampe in deinem Govee-Konto."
    what = (f"auf {brightness} %" if brightness else f"{color}" if color else "an" if power else "aus")
    return f"💡 {', '.join(lamps)}: {what}"


async def goodnight_now(svc: Services) -> str:
    """„Gute Nacht“: alle Lampen sofort aus + Wecker für morgen nennen."""
    from . import alarm
    svc.store.set("lights_off_at", None)
    lines = []
    if svc.govee.configured:
        try:
            lamps = await svc.govee.control(None, False)
            lines.append("🌙 Gute Nacht! Alle Lichter sind aus" + (f" ({len(lamps)})" if len(lamps) > 1 else "") + ".")
        except Exception as e:  # noqa: BLE001
            log.exception("Gute-Nacht-Licht fehlgeschlagen")
            lines.append(f"🌙 Gute Nacht! (Licht ging nicht aus: {e})")
    else:
        lines.append("🌙 Gute Nacht!")
    try:
        nxt = await alarm.next_alarm(svc)
    except Exception:  # noqa: BLE001
        nxt = None
    lines.append(f"⏰ Dein Wecker: *{nxt[0]:%H:%M}*" if nxt else "⏰ Morgen ist kein Wecker gestellt.")
    return "\n".join(lines)
