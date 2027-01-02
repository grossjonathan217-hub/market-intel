"""Geschenke-Helfer (Premium): bald Geburtstag → Ideen vom Assistenten (im Hintergrund), wischen = auf die
Geschenkliste der Person oder weg. Geburtstage kommen aus dem Kalender (Termin mit „Geburtstag“ im Namen).
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

KEY = "gifts"            # {person: {budget, ideas: [...], dismissed: [...], run}}
UP = "gifts_up"          # Zwischenspeicher der nächsten Geburtstage (max. alle 6 Std. neu aus dem Kalender)
SENT = "gifts_sent"      # schon verschickte Hinweise (14 Tage vorher)
DAYS = 60
NOTIFY_DAYS = 14
MAX_IDEAS = 3


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())[:30]


def load(svc) -> dict:
    return svc.store.get(KEY) or {}


def person(svc, name: str) -> dict:
    p = load(svc).get(_key(name)) or {}
    return {"budget": p.get("budget"), "ideas": p.get("ideas") or [], "dismissed": p.get("dismissed") or [],
            "run": p.get("run")}


def _save_person(svc, name: str, p: dict) -> None:
    d = load(svc)
    d[_key(name)] = {**p, "dismissed": (p.get("dismissed") or [])[-40:]}
    while len(d) > 40:
        d.pop(next(iter(d)))
    svc.store.set(KEY, d)


async def upcoming(svc, now: datetime | None = None, fresh: bool = False) -> list[dict]:
    """Geburtstage der nächsten 60 Tage: [{name, date, days}] – aus dem Kalender, zwischengespeichert."""
    from .routines import _events, _is, birthday_name
    now = now or svc.now()
    c = svc.store.get(UP) or {}
    try:
        fresh_enough = not fresh and c.get("at") and now - datetime.fromisoformat(c["at"]) < timedelta(hours=6)
    except ValueError:
        fresh_enough = False
    if not fresh_enough and not fresh and c.get("list") is not None and c.get("at"):
        from . import schnell  # sofort der letzte Stand, der Kalender wird im Hintergrund neu gelesen
        schnell.refresh(svc, "gifts", lambda: upcoming(svc, now, fresh=True))
        fresh_enough = True
    if not fresh_enough:
        events = await _events(svc, now.date(), DAYS) or []
        seen, lst = set(), []
        for e in events:
            if not _is(e, "geburtstag"):
                continue
            name = birthday_name(e["summary"])[:30]
            if _key(name) in seen:
                continue
            seen.add(_key(name))
            lst.append({"name": name, "date": e["start"].date().isoformat()})
        c = {"at": now.isoformat(), "list": sorted(lst, key=lambda x: x["date"])[:12]}
        svc.store.set(UP, c)
    out = []
    for x in c.get("list") or []:
        n = (datetime.fromisoformat(x["date"]).date() - now.date()).days
        if n >= 0:
            out.append({**x, "days": n})
    return out


def running(p: dict, now: datetime) -> bool:
    try:
        return bool(p.get("run")) and (now - datetime.fromisoformat(p["run"])).total_seconds() < 300
    except ValueError:
        return False


def prompt(name: str, budget: int | None, mems: str, avoid: list[str]) -> str:
    b = f"bis {budget / 100:.0f} €" if budget else "mit kleinem Schüler-Budget (meist unter 25 €)"
    return (f"{name} hat bald Geburtstag. Schlag genau {MAX_IDEAS} konkrete, unterschiedliche Geschenkideen {b} vor. "
            "Nutze, was du über die Person weißt (Hobbys, Vorlieben). "
            + (f"Diese NICHT nochmal vorschlagen: {'; '.join(avoid[-20:])}. " if avoid else "")
            + "Antworte NUR mit einem JSON-Array, ohne weiteren Text: [{\"emoji\": \"🎧\", \"titel\": \"…\", "
              "\"warum\": \"kurzer Grund, max. 6 Wörter\", \"preis\": 19.9}]. preis = geschätzter Preis in Euro.\n\n"
              "Was ich über die Person weiß:\n" + (mems or "(nichts)"))


def parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for a in arr:
        if not isinstance(a, dict) or not str(a.get("titel") or "").strip():
            continue
        try:
            price = round(float(a.get("preis") or 0) * 100)
        except (TypeError, ValueError):
            price = 0
        out.append({"id": secrets.token_hex(4), "e": str(a.get("emoji") or "🎁")[:4],
                    "t": str(a["titel"]).strip()[:60], "why": str(a.get("warum") or "").strip()[:60],
                    "price": max(0, min(price, 100_000_00))})
    return out[:MAX_IDEAS]


async def run(svc, name: str) -> None:
    """Ideen im Hintergrund holen (KI). Bleibt beim Fehler einfach leer."""
    from . import load as _load
    p = person(svc, name)
    p["run"] = svc.now().isoformat()
    _save_person(svc, name, p)
    try:
        mems = "\n".join(f"- {m['text']}" for m in svc.store.memories() if name.split()[0].lower() in m["text"].lower())
        avoid = p["dismissed"] + [i["t"] for i in p["ideas"]]
        async with _load.guest_slot(svc):
            reply = await svc.llm.chat([], prompt(name, p.get("budget"), mems, avoid), svc.now())
        new = parse(reply)
        p = person(svc, name)
        p["ideas"] = (p["ideas"] + new)[-6:]
    except Exception:  # noqa: BLE001
        log.exception("Geschenkideen fehlgeschlagen")
        p = person(svc, name)
    finally:
        p["run"] = None
        _save_person(svc, name, p)


def set_budget(svc, name: str, budget) -> None:
    from .finanzen import cents
    p = person(svc, name)
    p["budget"] = abs(cents(budget)) or None if str(budget or "").strip() else None
    _save_person(svc, name, p)


def dismiss(svc, name: str, iid: str) -> dict | None:
    p = person(svc, name)
    idea = next((i for i in p["ideas"] if i["id"] == iid), None)
    if not idea:
        return None
    p["ideas"] = [i for i in p["ideas"] if i["id"] != iid]
    p["dismissed"].append(idea["t"])
    _save_person(svc, name, p)
    return idea


def take(svc, root, me: str, name: str, iid: str) -> dict:
    """Idee auf die Geschenkliste der Person (wird bei Bedarf angelegt)."""
    from . import lists as L
    idea = dismiss(svc, name, iid)
    if not idea:
        raise LookupError("Diese Idee gibt es nicht mehr.")
    p = person(svc, name)
    p["dismissed"] = [t for t in p["dismissed"] if t != idea["t"]]
    _save_person(svc, name, p)
    lid = list_for(root, me, name)
    if lid is None:
        lid = L.create(root, me, f"Für {name}", "geschenk", (p.get("budget") or 0) / 100 or None, name)["id"]
    L.add_items(root, lid, me, [idea["t"]], price=idea["price"] / 100 if idea["price"] else None)
    return {"list": lid, "idea": idea}


def list_for(root, me: str, name: str) -> int | None:
    from . import lists as L
    for x in L.overview(root, me):
        if x["kind"] == "geschenk" and _key(x.get("for_name") or "") == _key(name):
            return x["id"]
    return None


async def tick(svc, now: datetime) -> None:
    """Einmal am Tag ab 9 Uhr: 14 Tage vor einem Geburtstag Ideen holen und Bescheid geben (Premium-Konten)."""
    if now.hour < 9 or svc.store.get("gifts_day") == now.date().isoformat():
        return
    svc.store.set("gifts_day", now.date().isoformat())
    sent = set(svc.store.get(SENT) or [])
    for b in await upcoming(svc, now, fresh=True):
        k = f"{_key(b['name'])}@{b['date']}"
        if b["days"] != NOTIFY_DAYS or k in sent:
            continue
        sent.add(k)
        if svc.llm is not None and not person(svc, b["name"])["ideas"]:
            await run(svc, b["name"])
        n = len(person(svc, b["name"])["ideas"])
        await svc.wa.send(f"🎁 *{b['name']}* hat in {NOTIFY_DAYS} Tagen Geburtstag."
                          + (f" Ich habe {n} Geschenk-Ideen für dich – schau unter Heute → Geschenke." if n else ""))
    svc.store.set(SENT, sorted(sent)[-100:])


def svc_cached(svc, now: datetime) -> list[dict]:
    """Nur aus dem Zwischenspeicher (für Heute – ohne Kalender-Abruf)."""
    out = []
    for x in (svc.store.get(UP) or {}).get("list") or []:
        n = (datetime.fromisoformat(x["date"]).date() - now.date()).days
        if n >= 0:
            out.append({**x, "days": n})
    return out
