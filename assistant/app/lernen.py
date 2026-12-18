"""Lernplan: Lerneinheiten (Tag, Uhrzeit, Fach, Thema, Minuten) und Klausuren je Konto.

Alles liegt im Tresor des Nutzers unter einem Schlüssel – keine KI, keine Abrufe nach außen.
"""
from __future__ import annotations

import secrets
from datetime import date, timedelta

KEY = "lernplan"
MAX_UNITS = 400
FARBEN = {"mathe": "#3b82f6", "deutsch": "#ef4444", "englisch": "#10b981", "französisch": "#06b6d4",
          "spanisch": "#f59e0b", "latein": "#a16207", "bio": "#a855f7", "biologie": "#a855f7",
          "chemie": "#ec4899", "physik": "#6366f1", "geschichte": "#b45309", "erdkunde": "#0d9488",
          "geo": "#0d9488", "politik": "#64748b", "informatik": "#0ea5e9", "kunst": "#f43f5e",
          "musik": "#8b5cf6", "religion": "#78716c", "ethik": "#78716c", "wirtschaft": "#16a34a"}
PALETTE = ["#3b82f6", "#10b981", "#a855f7", "#f59e0b", "#ec4899", "#0ea5e9", "#ef4444", "#14b8a6"]
EMOJI = {"mathe": "📐", "deutsch": "📖", "englisch": "🇬🇧", "französisch": "🇫🇷", "spanisch": "🇪🇸",
         "latein": "🏛️", "bio": "🧬", "biologie": "🧬", "chemie": "⚗️", "physik": "🔭", "geschichte": "📜",
         "erdkunde": "🌍", "geo": "🌍", "politik": "🏛️", "informatik": "💻", "kunst": "🎨", "musik": "🎵"}


def farbe(fach: str) -> str:
    k = (fach or "").strip().lower()
    return FARBEN.get(k) or PALETTE[sum(map(ord, k)) % len(PALETTE)]


def _load(svc) -> dict:
    d = svc.store.get(KEY) or {}
    return {"units": list(d.get("units") or []), "exams": list(d.get("exams") or [])}


def _save(svc, d: dict) -> None:
    today = svc.now().date()
    old = (today - timedelta(days=60)).isoformat()  # alte Einträge aufräumen, bleibt klein
    d["units"] = [u for u in d["units"] if u["date"] >= old][-MAX_UNITS:]
    d["exams"] = [x for x in d["exams"] if x["date"] >= (today - timedelta(days=1)).isoformat()][-50:]
    svc.store.set(KEY, d)


def _clean_time(t: str) -> str:
    t = (t or "").strip()
    if len(t) == 4 and t[1] == ":":
        t = "0" + t
    if len(t) != 5 or t[2] != ":" or not (t[:2] + t[3:]).isdigit() or int(t[:2]) > 23 or int(t[3:]) > 59:
        raise ValueError("Uhrzeit bitte als HH:MM, z. B. 16:30.")
    return t


def _clean_date(s: str) -> str:
    try:
        return date.fromisoformat((s or "").strip()).isoformat()
    except ValueError:
        raise ValueError("Bitte ein gültiges Datum wählen.") from None


def add_unit(svc, day: str, time: str, fach: str, thema: str = "", minuten: int = 25) -> dict:
    fach = (fach or "").strip()[:30]
    if not fach:
        raise ValueError("Welches Fach?")
    u = {"id": secrets.token_hex(4), "date": _clean_date(day), "time": _clean_time(time), "fach": fach,
         "thema": (thema or "").strip()[:80], "min": max(5, min(int(minuten or 25), 240)), "done": False}
    d = _load(svc)
    d["units"].append(u)
    _save(svc, d)
    return u


def add_exam(svc, day: str, fach: str, titel: str = "") -> dict:
    fach = (fach or "").strip()[:30]
    if not fach:
        raise ValueError("Welches Fach?")
    x = {"id": secrets.token_hex(4), "date": _clean_date(day), "fach": fach, "titel": (titel or "Klausur").strip()[:40]}
    d = _load(svc)
    d["exams"].append(x)
    _save(svc, d)
    return x


def plan_for_exam(svc, day: str, fach: str, thema: str = "", time: str = "16:30", minuten: int = 30,
                  tage: int = 5) -> dict:
    """Klausur eintragen und die Tage davor mit Lerneinheiten füllen (höchstens eine pro Tag und Fach)."""
    ex = add_exam(svc, day, fach)
    today, end = svc.now().date(), date.fromisoformat(ex["date"])
    days = [end - timedelta(days=i) for i in range(1, max(1, min(int(tage or 5), 14)) + 1)]
    days = sorted(x for x in days if x >= today)
    d = _load(svc)
    have = {(u["date"], u["fach"].lower()) for u in d["units"]}
    made = 0
    for i, x in enumerate(days):
        if (x.isoformat(), fach.strip().lower()) in have:
            continue
        step = (thema or "Stoff wiederholen") if i < len(days) - 1 else "Generalprobe: alles einmal durch"
        d["units"].append({"id": secrets.token_hex(4), "date": x.isoformat(), "time": _clean_time(time),
                           "fach": fach.strip()[:30], "thema": step[:80],
                           "min": max(5, min(int(minuten or 30), 240)), "done": False})
        made += 1
    _save(svc, d)
    return {"exam": ex, "units": made}


def set_done(svc, uid: str, done: bool = True) -> bool:
    d = _load(svc)
    for u in d["units"]:
        if u["id"] == uid:
            u["done"] = bool(done)
            _save(svc, d)
            return True
    return False


def delete(svc, uid: str) -> bool:
    d = _load(svc)
    n = len(d["units"]) + len(d["exams"])
    d["units"] = [u for u in d["units"] if u["id"] != uid]
    d["exams"] = [x for x in d["exams"] if x["id"] != uid]
    _save(svc, d)
    return len(d["units"]) + len(d["exams"]) < n


def _view(u: dict) -> dict:
    k = u["fach"].strip().lower()
    return {**u, "c": farbe(u["fach"]), "e": EMOJI.get(k, "📚")}


def overview(svc) -> dict:
    """Alles für die Seite „Lernen“: Woche (Mo–So), heute, morgen, nächste Klausur, Serie."""
    d, today = _load(svc), svc.now().date()
    monday = today - timedelta(days=today.weekday())
    week = [monday + timedelta(days=i) for i in range(7)]
    by: dict[str, list] = {}
    for u in sorted(d["units"], key=lambda x: (x["date"], x["time"])):
        by.setdefault(u["date"], []).append(_view(u))
    wk = [u for x in week for u in by.get(x.isoformat(), [])]
    exams = sorted((x for x in d["exams"] if x["date"] >= today.isoformat()), key=lambda x: x["date"])
    for x in exams:
        x["tage"] = (date.fromisoformat(x["date"]) - today).days
        x["geplant"] = sum(1 for u in d["units"] if u["fach"].lower() == x["fach"].lower()
                           and today.isoformat() <= u["date"] <= x["date"])
        x["c"] = farbe(x["fach"])
    done_days = {u["date"] for u in d["units"] if u.get("done")}
    serie, x = 0, today if today.isoformat() in done_days else today - timedelta(days=1)
    while x.isoformat() in done_days:
        serie, x = serie + 1, x - timedelta(days=1)
    nxt = next((u for u in by.get(today.isoformat(), []) if not u["done"]), None)
    return {"today": today.isoformat(),
            "week": [{"date": x.isoformat(), "n": len(by.get(x.isoformat(), [])),
                      "done": sum(1 for u in by.get(x.isoformat(), []) if u["done"])} for x in week],
            "days": {k: v for k, v in by.items() if k >= today.isoformat()},
            "heute": by.get(today.isoformat(), []), "next": nxt,
            "woche": {"done": sum(1 for u in wk if u["done"]), "all": len(wk),
                      "min": sum(u["min"] for u in wk if u["done"])},
            "exams": exams, "serie": serie}


def summary(svc) -> dict:
    """Kurz für den Balken auf „Heute“."""
    o = overview(svc)
    return {"next": o["next"], "open": sum(1 for u in o["heute"] if not u["done"]), "all": len(o["heute"]),
            "exam": o["exams"][0] if o["exams"] else None}
