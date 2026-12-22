"""Kennenlern-Umfrage vor der Registrierung: Kauf-Wert (0–100), Tarif-Empfehlung, Herkunft.

Der Wert wird nur auf dem Server berechnet (dem Browser wird nicht vertraut). Er hilft beim Freischalten:
Ist „App offen“ an, werden Anmeldungen ab Wert 30 sofort angenommen, darunter nach 3 Minuten.
"""
from __future__ import annotations

from datetime import datetime, timedelta

QUIZ_KEY = "signup_quiz"     # {uid: {"a": Antworten, "score": int, "plan": str, "at": iso}}
APP_OPEN_KEY = "app_open"    # Admin-Schalter „App offen“
OPEN_MIN = 30                # ab diesem Kauf-Wert sofort annehmen
DELAY = timedelta(minutes=3)  # darunter erst nach 3 Minuten

ALLOWED = {
    "anrede": {"w", "m", "d", "x"},
    "taetig": {"schule", "ausbildung", "beruf", "anderes"},
    "vergessen": {"staendig", "manchmal", "selten", "nie"},
    "hilfe": {"termine", "lernen", "todos", "mails", "zuhause", "geburtstage", "bahn"},
    "wunsch": {"free", "pro", "premium", "familie"},
    "zahlt": {"selbst", "eltern", "teilen", "kostenlos"},
    "wert": {"nichts", "bis10", "bis25", "bis40", "mehr"},
    "familie": {"ich", "geschwister", "eltern", "alle"},
    "tempo": {"sofort", "woche", "schauen"},
    "quelle": {"tiktok", "instagram", "freunde", "schule", "anderes"},
}
PTS = {
    "vergessen": {"staendig": 20, "manchmal": 12, "selten": 4, "nie": 0},
    "zahlt": {"selbst": 22, "eltern": 22, "teilen": 16, "kostenlos": 0},
    "wert": {"nichts": 0, "bis10": 8, "bis25": 18, "bis40": 22, "mehr": 24},
    "familie": {"ich": 0, "geschwister": 6, "eltern": 6, "alle": 10},
    "tempo": {"sofort": 12, "woche": 7, "schauen": 0},
    "wunsch": {"free": 0, "pro": 30, "premium": 40, "familie": 45},
}
ANREDE = {"w": "weiblich (sie)", "m": "männlich (er)", "d": "divers"}
SOURCES = {"tiktok": "📱 TikTok", "instagram": "📸 Instagram", "freunde": "🧑‍🤝‍🧑 Freunde", "schule": "🏫 Schule",
           "anderes": "✨ Anderes"}
PAYER = {"selbst": "zahlt selbst", "eltern": "Eltern zahlen", "teilen": "teilen", "kostenlos": "nur kostenlos"}
PLAN_NAMES = {"familie": "Familien-Abo", "premium": "Premium", "pro": "Pro", "free": "Kostenlos"}


def clean(raw) -> dict:
    """Nur bekannte Fragen und Antworten übernehmen."""
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for k, ok in ALLOWED.items():
        v = raw.get(k)
        if k == "hilfe":
            vals = [x for x in (v if isinstance(v, list) else []) if isinstance(x, str) and x in ok]
            if vals:
                out[k] = sorted(set(vals))
        elif isinstance(v, str) and v in ok:
            out[k] = v
    return out


def score(a: dict) -> int:
    """Wie wahrscheinlich zahlt jemand? 0 (nie) bis 100 (sehr wahrscheinlich)."""
    s = sum(PTS[k].get(a.get(k, ""), 0) for k in PTS) + min(12, 3 * len(a.get("hilfe") or []))
    if a.get("zahlt") == "kostenlos" or a.get("wert") == "nichts" or a.get("wunsch") == "free":
        s = min(s, OPEN_MIN - 5)  # will ausdrücklich nur kostenlos
    return max(0, min(100, s))


def plan(a: dict) -> str:
    """Empfohlener Tarif: familie, premium, pro oder free."""
    if a.get("wunsch"):  # neue Umfrage (4 Fragen): Wunsch direkt übernehmen
        return a["wunsch"]
    if not a or a.get("zahlt") == "kostenlos" or a.get("wert") == "nichts":
        return "free"
    big = a.get("wert") in ("bis25", "bis40", "mehr")
    if a.get("familie") == "alle" or (a.get("familie") in ("geschwister", "eltern") and big):
        return "familie"
    if big:
        return "premium"
    return "pro" if a.get("wert") == "bis10" else ("premium" if score(a) >= 50 else "pro")


def save(store, uid: int, raw, now: datetime) -> dict | None:
    a = clean(raw)
    if not a:
        return None
    entry = {"a": a, "score": score(a), "plan": plan(a), "at": now.isoformat()}
    data = store.get(QUIZ_KEY) or {}
    data[str(uid)] = entry
    if len(data) > 5000:  # klein halten: die ältesten weg
        for k in sorted(data, key=lambda k: data[k].get("at", ""))[: len(data) - 5000]:
            data.pop(k, None)
    store.set(QUIZ_KEY, data)
    return entry


def get(store, uid: int) -> dict | None:
    return (store.get(QUIZ_KEY) or {}).get(str(uid))


def forget(store, uid: int) -> None:
    data = store.get(QUIZ_KEY) or {}
    if data.pop(str(uid), None) is not None:
        store.set(QUIZ_KEY, data)


def is_open(store) -> bool:
    return bool(store.get(APP_OPEN_KEY, False))


def auto_at(entry: dict | None, created: str) -> datetime:
    """Wann eine Anmeldung bei „App offen“ automatisch angenommen wird."""
    t = datetime.fromisoformat(created)
    return t if entry and entry.get("score", 0) >= OPEN_MIN else t + DELAY


def sources(store) -> list[dict]:
    """Woher kommen die Leute? (ohne Namen, in Prozent)"""
    n: dict[str, int] = {}
    for e in (store.get(QUIZ_KEY) or {}).values():
        q = (e.get("a") or {}).get("quelle")
        if q:
            n[q] = n.get(q, 0) + 1
    total = sum(n.values())
    return [{"key": k, "label": SOURCES.get(k, k), "n": v, "pct": round(100 * v / total)}
            for k, v in sorted(n.items(), key=lambda x: -x[1])] if total else []


def memory_text(a: dict) -> str:
    """Was YPA sich zur Ansprache merkt (nur wenn angegeben)."""
    g = ANREDE.get(a.get("anrede", ""))
    return f"Möchte als {g} angesprochen werden (aus der Anmeldung)." if g else ""
