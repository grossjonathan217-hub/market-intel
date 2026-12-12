"""Monatsbericht: Rückblick auf einen Monat – nur aus gespeicherten Zahlen, ohne KI (kostet nichts)."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

log = logging.getLogger(__name__)

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
SEEN_KEY = "monthly_seen"  # zuletzt geöffneter Bericht (für den „Neu“-Punkt)


def _first(d: date) -> date:
    return d.replace(day=1)


def _shift(m: date, n: int) -> date:
    y, mo = divmod(m.year * 12 + m.month - 1 + n, 12)
    return date(y, mo + 1, 1)


def _key(m: date) -> str:
    return f"{m:%Y-%m}"


def _parse(m: str) -> date:
    return datetime.strptime(m, "%Y-%m").date()


def _local_day(svc, iso: str | None) -> date | None:
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if t.tzinfo is not None:
        t = t.astimezone(svc.settings.tz)
    return t.date()


def _done_days(svc, start: date, end: date) -> list[date]:
    """Tage, an denen To-dos erledigt wurden (eine Zeile je To-do)."""
    lo = (start - timedelta(days=2)).isoformat()
    out = []
    for r in svc.store.query("SELECT done_at FROM todos WHERE done = 1 AND done_at >= ?", (lo,)):
        d = _local_day(svc, r["done_at"])
        if d and start <= d < end:
            out.append(d)
    return out


def _bought(svc, start: date, end: date) -> int:
    """Auf geteilten Einkaufslisten abgehakt – von dieser Person."""
    try:
        from . import lists
        from .tenants import _ROOT, folder_of_svc
        root = _ROOT or svc
        lists.ensure(root)
        r = root.store.query(
            "SELECT COUNT(*) AS n FROM shared_items i JOIN shared_lists l ON l.id = i.list_id "
            "WHERE l.kind = 'einkauf' AND i.done = 1 AND i.done_by = ? AND i.done_at >= ? AND i.done_at < ?",
            (folder_of_svc(svc), start.isoformat(), end.isoformat()))
        return int(r[0]["n"] or 0) if r else 0
    except Exception:
        log.info("Einkaufszahl nicht ermittelt", exc_info=True)
        return 0


def _study(svc, start: date, end: date) -> tuple[int, int]:
    from .premium import STUDY_KEY
    days = svc.store.get(STUDY_KEY) or {}
    hit = sorted(d for d, n in days.items() if n and start.isoformat() <= d < end.isoformat())
    best = run = 0
    prev = None
    for d in hit:
        cur = date.fromisoformat(d)
        run = run + 1 if prev and (cur - prev).days == 1 else 1
        best = max(best, run)
        prev = cur
    return len(hit), best


def _questions(svc, start: date, end: date) -> int:
    try:
        r = svc.store.query("SELECT COUNT(*) AS n FROM messages WHERE role = 'user' AND ts >= ? AND ts < ?",
                            (start.isoformat(), end.isoformat()))
        return int(r[0]["n"] or 0) if r else 0
    except Exception:  # noqa: BLE001
        return 0


def _deadlines(svc, start: date, end: date) -> int:
    try:
        from . import planner
        planner.ensure(svc)
        r = svc.store.query("SELECT COUNT(*) AS n FROM watch_items WHERE end_date >= ? AND end_date < ?",
                            (start.isoformat(), end.isoformat()))
        return int(r[0]["n"] or 0) if r else 0
    except Exception:  # noqa: BLE001
        return 0


def _upcoming(svc, start: date, end: date) -> list[dict]:
    """Was im Folgemonat ansteht: offene To-dos mit Datum und Fristen/Abos."""
    out = []
    for r in svc.store.query("SELECT text, due FROM todos WHERE done = 0 AND due >= ? AND due < ? ORDER BY due "
                             "LIMIT 8", (start.isoformat(), end.isoformat())):
        out.append({"symbol": "📅", "text": r["text"], "datum": r["due"][:10]})
    try:
        from . import planner
        for x in planner.items(svc):
            d = x.get("handeln_bis")
            if d and start.isoformat() <= d < end.isoformat():
                out.append({"symbol": "📌", "text": x["name"] + (" kündbar" if x["art"] in ("abo", "probe", "vertrag")
                                                                 else ""), "datum": d})
    except Exception:
        log.info("Fristen für den Ausblick nicht gelesen", exc_info=True)
    out.sort(key=lambda x: x["datum"])
    return out[:6]


def _numbers(svc, m: date, until: date | None = None) -> dict:
    from . import planner
    end = _shift(m, 1)
    stop = min(end, until) if until else end
    days = _done_days(svc, m, stop)
    lern, serie = _study(svc, m, stop)
    return {"gespart": planner.saved(svc, _key(m)), "erledigt": len(days), "tage": days,
            "lerntage": lern, "serie": serie, "eingekauft": _bought(svc, m, stop),
            "fragen": _questions(svc, m, stop), "fristen": _deadlines(svc, m, end)}


def _has_data(n: dict) -> bool:
    return bool(n["gespart"]["minuten"] or n["erledigt"] or n["lerntage"] or n["eingekauft"] or n["fragen"])


def default_month(svc) -> str:
    """Erste Wahl: der letzte volle Monat – wenn es da noch nichts gibt, der laufende."""
    this = _first(svc.now().date())
    prev = _shift(this, -1)
    return _key(prev) if _has_data(_numbers(svc, prev)) else _key(this)


def months(svc) -> list[dict]:
    """Monate mit Daten (höchstens 12 zurück), neuester zuerst."""
    this = _first(svc.now().date())
    out = []
    for i in range(12):
        m = _shift(this, -i)
        if i == 0 or _has_data(_numbers(svc, m)):
            out.append({"monat": _key(m), "name": MONATE[m.month - 1] + ("" if m.year == this.year else f" {m.year}"),
                        "laeuft": i == 0})
    return out


def report(svc, month: str | None = None) -> dict:
    today = svc.now().date()
    this = _first(today)
    m = _parse(month) if month else _parse(default_month(svc))
    m = min(m, this)
    running = m == this
    prev = _shift(m, -1)
    n = _numbers(svc, m, today + timedelta(days=1) if running else None)
    p = _numbers(svc, prev)
    bars = []
    for i in range(4, -1, -1):
        mm = _shift(m, -i)
        bars.append({"monat": MONATE[mm.month - 1][:3], "minuten": planner_minutes(svc, mm)})
    best_day = None
    if n["tage"]:
        cnt = [0] * 7
        for d in n["tage"]:
            cnt[d.weekday()] += 1
        best_day = WOCHENTAGE[cnt.index(max(cnt))]
    name = MONATE[m.month - 1]
    nxt = _shift(m, 1)
    return {
        "monat": _key(m), "name": name, "jahr": m.year, "laeuft": running,
        "titel": f"Dein {name}" + (" bis jetzt" if running else ""),
        "gespart": n["gespart"], "gespart_vorher": p["gespart"]["minuten"],
        "gespart_diff": n["gespart"]["minuten"] - p["gespart"]["minuten"],
        "verlauf": bars,
        "erledigt": n["erledigt"], "erledigt_diff": n["erledigt"] - p["erledigt"], "bester_tag": best_day,
        "lerntage": n["lerntage"], "serie": n["serie"], "eingekauft": n["eingekauft"],
        "fragen": n["fragen"], "fristen": n["fristen"],
        "heute": _questions(svc, today, today + timedelta(days=1)) if running else None,
        "ausblick_name": MONATE[nxt.month - 1],
        "ausblick": _upcoming(svc, max(nxt, today), _shift(nxt, 1)),
        "vormonat": MONATE[prev.month - 1],
        "monate": months(svc),
    }


def planner_minutes(svc, m: date) -> int:
    from . import planner
    return planner.saved(svc, _key(m))["minuten"]


def bar_info(svc) -> dict:
    """Für den kleinen Balken auf „Heute“: welcher Bericht und ob er neu ist."""
    m = default_month(svc)
    d = _parse(m)
    this = _first(svc.now().date())
    seen = svc.store.get(SEEN_KEY) or ""
    return {"monat": m, "name": MONATE[d.month - 1], "laeuft": d == this,
            "neu": d != this and seen < m}


def mark_seen(svc, month: str) -> None:
    if (svc.store.get(SEEN_KEY) or "") < month:
        svc.store.set(SEEN_KEY, month)
