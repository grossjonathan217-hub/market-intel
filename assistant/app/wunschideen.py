"""Wunschliste: der Assistent schlägt Dinge vor, die man sich wünschen könnte – passend zu Interessen und Hobbys.

Ideen liegen je Konto im eigenen Speicher (Schlüssel „wish_ideas“), werden höchstens einmal pro Woche neu geholt
und verschwinden, sobald man sie übernimmt oder wegtippt.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

KEY = "wish_ideas"
MAX_IDEAS = 6
FRESH = timedelta(days=7)


def state(svc) -> dict:
    s = svc.store.get(KEY) or {}
    return {"ideas": s.get("ideas") or [], "dismissed": s.get("dismissed") or [], "at": s.get("at"), "run": s.get("run")}


def _save(svc, s: dict) -> None:
    s["dismissed"] = s["dismissed"][-60:]
    svc.store.set(KEY, s)


def running(s: dict, now: datetime) -> bool:
    try:
        return bool(s.get("run")) and (now - datetime.fromisoformat(s["run"])).total_seconds() < 300
    except ValueError:
        return False


def due(svc) -> bool:
    """Neue Ideen von selbst holen? Nur beim ersten Mal und danach höchstens einmal pro Woche (spart KI-Aufrufe);
    sonst auf Knopfdruck („Ideen vom Assistenten holen“)."""
    s, now = state(svc), svc.now()
    if running(s, now) or len(s["ideas"]) >= 3:
        return False
    try:
        return not s["at"] or now - datetime.fromisoformat(s["at"]) > FRESH
    except ValueError:
        return True


def profile(svc) -> str:
    from . import about
    parts = []
    try:
        if t := about.summary(svc):
            parts.append(t)
    except Exception:  # noqa: BLE001
        pass
    try:
        parts += [f"- {m['text']}" for m in svc.store.memories()][-40:]
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(parts)[:4000]


def prompt(info: str, avoid: list[str]) -> str:
    return (f"Schlag genau {MAX_IDEAS} konkrete, unterschiedliche Dinge vor, die ich mir wünschen könnte – passend zu "
            "meinen Interessen und Hobbys (Ausrüstung, Bücher, Spiele, Kleinigkeiten, Erlebnisse). Realistische Preise, "
            "meist unter 60 €. Keine Marken erfinden. "
            + (f"Diese NICHT vorschlagen: {'; '.join(avoid[-30:])}. " if avoid else "")
            + "Antworte NUR mit einem JSON-Array, ohne weiteren Text: [{\"emoji\": \"🎧\", \"titel\": \"…\", "
              "\"warum\": \"kurzer Grund, max. 6 Wörter\", \"preis\": 19.9}]. preis = geschätzter Preis in Euro.\n\n"
              "Was du über mich weißt:\n" + (info or "(noch nichts – schlag beliebte, allgemeine Ideen für Jugendliche vor)"))


def parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for a in arr if isinstance(arr, list) else []:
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


async def run(svc, existing: list[str] | None = None) -> None:
    """Ideen im Hintergrund holen (KI). Bleibt beim Fehler einfach wie vorher."""
    from . import load as _load
    s = state(svc)
    s["run"] = svc.now().isoformat()
    _save(svc, s)
    try:
        avoid = s["dismissed"] + [i["t"] for i in s["ideas"]] + list(existing or [])
        async with _load.guest_slot(svc):
            reply = await svc.llm.chat([], prompt(profile(svc), avoid), svc.now())
        s = state(svc)
        seen = {x.lower() for x in s["dismissed"] + [i["t"] for i in s["ideas"]] + list(existing or [])}
        new = [i for i in parse(reply) if i["t"].lower() not in seen]
        s["ideas"] = (s["ideas"] + new)[-MAX_IDEAS:]
        s["at"] = svc.now().isoformat()
    except Exception:  # noqa: BLE001
        log.exception("Wunsch-Ideen fehlgeschlagen")
        s = state(svc)
    s["run"] = None
    _save(svc, s)


def take(svc, iid: str) -> dict | None:
    """Idee übernehmen: verschwindet aus den Vorschlägen und kommt (vom Aufrufer) auf die Liste."""
    s = state(svc)
    it = next((i for i in s["ideas"] if i["id"] == iid), None)
    if it:
        s["ideas"] = [i for i in s["ideas"] if i["id"] != iid]
        s["dismissed"].append(it["t"])
        _save(svc, s)
    return it


def dismiss(svc, iid: str) -> None:
    take(svc, iid)
