"""„Über dich“: was YPA über den Nutzer wissen sollte (Wohnorte, Schule, Klasse, Arbeit, Hobby).

Liegt im eigenen Tresor des Kontos. Genutzt von „A nach B“ (Schnellwahl), dem Bus-Wecker (Haltestellen)
und dem Assistenten (kurze Zusammenfassung im Hintergrundwissen).
"""
from __future__ import annotations

KEY = "about"
PLACES = ("home1", "home2", "school", "work")
PLACE_DEFAULT = {"home1": ("🏠", "Zuhause"), "home2": ("🏡", "Zweites Zuhause"),
                 "school": ("🏫", "Schule"), "work": ("💼", "Arbeit / Nebenjob")}
TEXTS = ("klasse", "hobby", "hobby_when", "notes")
MAXLEN = 80


def _clean(v, n: int = MAXLEN) -> str:
    return " ".join(str(v or "").split())[:n]


def get(svc) -> dict:
    d = svc.store.get(KEY) or {}
    out = {}
    for k in PLACES:
        p = d.get(k) or {}
        out[k] = {"label": p.get("label") or "", "ort": p.get("ort") or "", "stop": p.get("stop") or ""}
    for k in TEXTS:
        out[k] = d.get(k) or ""
    return out


def save(svc, data: dict) -> dict:
    cur = get(svc)
    for k in PLACES:
        if isinstance(data.get(k), dict):
            p = data[k]
            cur[k] = {"label": _clean(p.get("label"), 30), "ort": _clean(p.get("ort")), "stop": _clean(p.get("stop"))}
    for k in TEXTS:
        if k in data:
            cur[k] = _clean(data[k], 200 if k == "notes" else MAXLEN)
    svc.store.set(KEY, cur)
    return cur


def filled(d: dict) -> int:
    """Wie viele Punkte ausgefüllt sind (für die Anzeige in der Einrichtung)."""
    return sum(1 for k in PLACES if d[k]["ort"] or d[k]["stop"]) + sum(1 for k in TEXTS if d[k])


def places(svc) -> list[dict]:
    """Orte mit Haltestelle – für die Schnellwahl in „A nach B“."""
    d, out = get(svc), []
    for k in PLACES:
        p = d[k]
        if p["stop"]:
            e, name = PLACE_DEFAULT[k]
            out.append({"k": {"home1": "home"}.get(k, k), "e": e, "name": p["label"] or name, "stop": p["stop"]})
    return out


def summary(svc) -> str:
    """Kurztext fürs Hintergrundwissen des Assistenten (leer, wenn nichts eingetragen)."""
    d, parts = get(svc), []
    for k in PLACES:
        p = d[k]
        if p["ort"] or p["stop"]:
            name = p["label"] or PLACE_DEFAULT[k][1]
            bits = [x for x in (p["ort"], f"Haltestelle {p['stop']}" if p["stop"] else "") if x]
            parts.append(f"{name}: {', '.join(bits)}")
    if d["klasse"]:
        parts.append(f"Klasse/Jahrgang: {d['klasse']}")
    if d["hobby"]:
        parts.append(f"Hobby/Verein: {d['hobby']}" + (f" ({d['hobby_when']})" if d["hobby_when"] else ""))
    if d["notes"]:
        parts.append(f"Sonst wichtig: {d['notes']}")
    return ("Über den Nutzer (selbst eingetragen): " + "; ".join(parts) + ".") if parts else ""
