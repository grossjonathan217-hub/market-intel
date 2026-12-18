"""Mitschrift (Premium): in der App aufnehmen → Stück für Stück abschreiben → Zusammenfassung + To-dos.
Der Ton wird nie gespeichert: jedes Stück (ca. 5 Min.) wird sofort abgeschrieben und dann verworfen – nur der Text bleibt.
"""
from __future__ import annotations

import json
import logging
import re
import secrets

log = logging.getLogger(__name__)

KEY = "notes"
MAX_NOTES = 30
MAX_TEXT = 80_000       # ca. 90 Min. Gesprochenes
MAX_PART = 15_000_000   # ein Stück (5 Min.) ist meist 2–5 MB


def load(svc) -> list[dict]:
    return svc.store.get(KEY) or []


def _save(svc, notes: list[dict]) -> None:
    svc.store.set(KEY, notes[-MAX_NOTES:])


def get(svc, nid: str) -> dict:
    n = next((x for x in load(svc) if x["id"] == nid), None)
    if n is None:
        raise LookupError("Diese Mitschrift gibt es nicht mehr.")
    return n


def _put(svc, note: dict) -> None:
    notes = [x for x in load(svc) if x["id"] != note["id"]]
    _save(svc, notes + [note])


def start(svc) -> dict:
    note = {"id": secrets.token_hex(5), "at": svc.now().isoformat(timespec="minutes"), "title": "", "state": "rec",
            "text": "", "parts": 0, "min": 0, "sum": [], "todos": [], "added": []}
    _put(svc, note)
    return note


async def add_part(svc, nid: str, audio: bytes, mime: str) -> dict:
    """Ein Stück abschreiben und anhängen. Der Ton wird danach verworfen."""
    from . import load as _load
    from .main import to_mp3
    note = get(svc, nid)
    if note["state"] != "rec":
        raise ValueError("Diese Aufnahme ist schon beendet.")
    if len(audio) > MAX_PART:
        raise ValueError("Das Stück ist zu groß.")
    if len(audio) < 1000:
        return note
    async with _load.guest_slot(svc):
        data, m = await to_mp3(audio, mime or "audio/mp4")
        text = await svc.llm.transcribe(data, m)
    del audio, data
    note = get(svc, nid)
    note["text"] = (note["text"] + ("\n" if note["text"] and text else "") + (text or ""))[:MAX_TEXT]
    note["parts"] += 1
    _put(svc, note)
    return note


def prompt(text: str) -> str:
    return ("Das ist die Mitschrift einer Unterrichtsstunde, eines Gesprächs oder Treffens (automatisch abgeschrieben, "
            "kann Fehler haben). Fasse sie für einen Schüler kurz zusammen.\n"
            "Antworte NUR mit JSON, ohne weiteren Text: {\"titel\": \"kurzer Titel, z. B. Bio: Fotosynthese\", "
            "\"zusammenfassung\": [\"3–6 kurze Stichpunkte, Wichtiges mit **fett**\"], "
            "\"todos\": [\"konkrete Aufgaben, die genannt wurden (Hausaufgaben, Tests, Mitbringen) – mit Datum, falls genannt\"]}. "
            "Keine To-dos erfinden: wenn keine genannt wurden, leere Liste.\n\nMitschrift:\n" + text[:MAX_TEXT])


def parse(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    lst = lambda v: [str(x).strip()[:200] for x in (v if isinstance(v, list) else []) if str(x).strip()]  # noqa: E731
    return {"title": str(d.get("titel") or "").strip()[:60], "sum": lst(d.get("zusammenfassung"))[:8],
            "todos": lst(d.get("todos"))[:8]}


async def finish(svc, nid: str, minutes: int) -> None:
    """Aufnahme beendet → im Hintergrund zusammenfassen und Bescheid geben."""
    from . import load as _load
    note = get(svc, nid)
    note.update(state="work", min=max(0, min(int(minutes or 0), 240)))
    _put(svc, note)
    try:
        if not note["text"].strip():
            note.update(state="done", title=note["title"] or "Mitschrift", sum=["Es war nichts zu verstehen."])
        else:
            async with _load.guest_slot(svc):
                reply = await svc.llm.chat([], prompt(note["text"]), svc.now())
            r = parse(reply)
            note = get(svc, nid)
            note.update(state="done", title=r["title"] or "Mitschrift", sum=r["sum"], todos=r["todos"])
    except Exception:  # noqa: BLE001
        log.exception("Mitschrift-Zusammenfassung fehlgeschlagen")
        note = get(svc, nid)
        note.update(state="err", title=note["title"] or "Mitschrift")
    _put(svc, note)
    if note["state"] == "done":
        await svc.wa.send(f"📝 Deine Mitschrift „{note['title']}“ ist fertig"
                          + (f" – {len(note['todos'])} To-do{'s' if len(note['todos']) != 1 else ''} gefunden." if note["todos"] else ".")
                          + " Schau unter Heute → Mitschrift.")


def add_todo(svc, nid: str, i: int) -> int:
    note = get(svc, nid)
    if not 0 <= i < len(note["todos"]):
        raise LookupError("Dieses To-do gibt es nicht.")
    if i in note["added"]:
        raise ValueError("Steht schon auf deiner To-do-Liste.")
    tid = svc.store.add_todo(note["todos"][i][:200])
    note["added"].append(i)
    _put(svc, note)
    return tid


def delete(svc, nid: str) -> None:
    get(svc, nid)
    _save(svc, [x for x in load(svc) if x["id"] != nid])


def rename(svc, nid: str, title: str) -> None:
    note = get(svc, nid)
    note["title"] = re.sub(r"\s+", " ", title or "").strip()[:60] or note["title"]
    _put(svc, note)


def overview(svc) -> list[dict]:
    """Ohne den langen Text – für die Liste."""
    out = []
    for n in reversed(load(svc)):
        out.append({k: n[k] for k in ("id", "at", "title", "state", "min", "parts")}
                   | {"todos": len(n["todos"]), "chars": len(n["text"])})
    return out
