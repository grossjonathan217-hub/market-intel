"""Selbstverbesserung: Der Assistent schaut regelmäßig auf die letzte Woche und schlägt Verbesserungen vor.

- „Verhalten“: Dinge, die er ohne neuen Code ändern kann (Ton, Zeitpunkte, was er automatisch tut).
  Sagst du Ja, wird daraus eine feste Regel, die er ab sofort befolgt. Sagst du Nein, schlägt er es
  nicht noch einmal vor.
- „Funktion“: braucht neuen Code oder eine neue Verbindung. Das kann er nicht selbst (Sicherheit) –
  er sammelt es in einer Liste, die du mit /verbesserungen abrufen und an den Entwickler geben kannst.
Außerdem merkt er sich, wenn er etwas nicht konnte oder eine Funktion einen Fehler hatte.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from .services import Services

log = logging.getLogger(__name__)

STATUS_DE = {"vorgeschlagen": "💡 vorgeschlagen", "angenommen": "✅ angenommen", "abgelehnt": "🚫 abgelehnt",
             "abgeschaltet": "⏸️ abgeschaltet", "umgesetzt": "🎉 umgesetzt"}


def _ensure_table(svc: Services) -> None:
    svc.store.execute("""CREATE TABLE IF NOT EXISTS improvements (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL, detail TEXT,
        rule TEXT, status TEXT NOT NULL DEFAULT 'vorgeschlagen', note TEXT, created TEXT NOT NULL, decided TEXT)""")


def _push(svc: Services, key: str, item: dict, keep: int = 50) -> None:
    items = svc.store.get(key, [])
    items.append(item)
    svc.store.set(key, items[-keep:])


def log_tool_error(svc: Services, name: str, error: str) -> None:
    _push(svc, "tool_errors", {"ts": svc.now().isoformat(timespec="minutes"), "tool": name, "error": error[:200]})


def log_gap(svc: Services, request: str, idea: str | None = None) -> None:
    _push(svc, "capability_gaps", {"ts": svc.now().isoformat(timespec="minutes"), "request": request[:300],
                                   "idea": (idea or "")[:300]})


def items(svc: Services, status: str | None = None) -> list[dict]:
    _ensure_table(svc)
    if status:
        return svc.store.query("SELECT * FROM improvements WHERE status = ? ORDER BY id", (status,))
    return svc.store.query("SELECT * FROM improvements ORDER BY id")


def active_rules(svc: Services) -> list[str]:
    return [r["rule"] for r in items(svc, "angenommen") if r["kind"] == "verhalten" and r["rule"]]


def add_proposal(svc: Services, kind: str, title: str, detail: str, rule: str | None = None) -> int:
    _ensure_table(svc)
    kind = "verhalten" if kind == "verhalten" else "funktion"
    return svc.store.insert("INSERT INTO improvements(kind, title, detail, rule, created) VALUES(?, ?, ?, ?, ?)",
                            (kind, title.strip(), (detail or "").strip(), (rule or "").strip() or None,
                             svc.now().isoformat(timespec="minutes")))


def decide(svc: Services, imp_id: int, accept: bool, note: str | None = None) -> dict:
    _ensure_table(svc)
    rows = svc.store.query("SELECT * FROM improvements WHERE id = ?", (int(imp_id),))
    if not rows:
        return {"error": f"Vorschlag #{imp_id} gibt es nicht."}
    r = rows[0]
    status = "angenommen" if accept else "abgelehnt"
    svc.store.execute("UPDATE improvements SET status = ?, note = ?, decided = ? WHERE id = ?",
                      (status, note, svc.now().isoformat(timespec="minutes"), r["id"]))
    res = {"ok": True, "id": r["id"], "title": r["title"], "status": status, "kind": r["kind"]}
    if accept and r["kind"] == "verhalten":
        res["wirkung"] = "Gilt ab sofort als feste Regel."
    elif accept:
        res["wirkung"] = ("Braucht neuen Code – steht jetzt auf der Entwickler-Liste (/verbesserungen). Diese Liste "
                          "kann Jonathan an Claude geben, der baut es dann ein.")
    else:
        res["wirkung"] = "Wird nicht noch einmal vorgeschlagen."
    return res


def switch_off(svc: Services, imp_id: int) -> dict:
    _ensure_table(svc)
    n = svc.store.execute("UPDATE improvements SET status = 'abgeschaltet' WHERE id = ? AND status = 'angenommen'",
                          (int(imp_id),))
    return {"ok": n > 0}


def _material(svc: Services, days: int) -> str:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    msgs = svc.store.query("SELECT role, text FROM messages WHERE ts >= ? ORDER BY id", (cutoff,))
    chat = "\n".join(f"{'ICH' if m['role'] == 'user' else 'ASSISTENT'}: {m['text'][:300]}" for m in msgs[-200:])
    errors = "\n".join(f"- {e['ts']} {e['tool']}: {e['error']}" for e in svc.store.get("tool_errors", [])[-30:])
    gaps = "\n".join(f"- {g['ts']} {g['request']} (Idee: {g['idea']})" for g in svc.store.get("capability_gaps", [])[-30:])
    known = "\n".join(f"- #{r['id']} [{r['kind']}, {r['status']}] {r['title']}" for r in items(svc))
    return (f"=== Chat der letzten {days} Tage ===\n{chat or '(keine Nachrichten)'}\n\n"
            f"=== Fehler von Funktionen ===\n{errors or '(keine)'}\n\n"
            f"=== Dinge, die du nicht konntest ===\n{gaps or '(keine)'}\n\n"
            f"=== Bisherige Vorschläge (nicht wiederholen, abgelehnte NIE erneut) ===\n{known or '(keine)'}")


REVIEW_TASK = (
    "Du bist mein persönlicher Assistent und prüfst dich selbst. Lies den Chat der letzten Tage, die Fehler und "
    "was du nicht konntest. Finde höchstens 3 konkrete Verbesserungen, die mir wirklich helfen würden (lieber "
    "0 als schwache oder allgemeine Vorschläge). Zwei Arten:\n"
    "- kind 'verhalten': Etwas, das du ab sofort anders machen kannst, ohne neuen Code (z. B. Ton, Länge, "
    "Zeitpunkte, was du automatisch tust oder nachfragst). Gib dann in 'rule' eine klare Anweisung an dich selbst.\n"
    "- kind 'funktion': Etwas, das neue Programmierung oder eine neue Verbindung braucht.\n"
    "Wiederhole nichts aus 'Bisherige Vorschläge'. Abgelehnte Vorschläge oder sehr ähnliche NIE erneut. "
    "Schreib 'title' kurz, 'detail' in 1–2 Sätzen mit Begründung aus dem Chat (Du-Form, auf Deutsch).\n"
    "Antworte NUR mit JSON: [{\"kind\": \"verhalten\"|\"funktion\", \"title\": \"…\", \"detail\": \"…\", "
    "\"rule\": \"…\"}]"
)


def parse_json_list(text: str) -> list[dict]:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\[.*\]", t, re.S)
        if not m:
            return []
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return []
    if isinstance(data, dict):
        data = data.get("proposals") or data.get("vorschlaege") or [data]
    return [d for d in data if isinstance(d, dict) and d.get("title")]


async def review(svc: Services, days: int = 7) -> list[dict]:
    """Erzeugt neue Vorschläge (höchstens 3) und speichert sie."""
    if svc.llm is None or not hasattr(svc.llm, "json_task"):
        return []
    text = await svc.llm.json_task(REVIEW_TASK, _material(svc, days))
    new = []
    for p in parse_json_list(text)[:3]:
        pid = add_proposal(svc, p.get("kind", "funktion"), p["title"], p.get("detail", ""), p.get("rule"))
        new.append({"id": pid, **p})
    svc.store.set("last_proposals", {"at": svc.now().isoformat(), "ids": [p["id"] for p in new]})
    return new


def format_proposals(new: list[dict]) -> str:
    lines = ["🛠️ *Ideen, wie ich besser werden kann:*"]
    for p in new:
        art = "ich kann das sofort umsetzen" if p.get("kind") == "verhalten" else "braucht ein Update vom Entwickler"
        lines.append(f"\n*#{p['id']} {p['title']}* _({art})_\n{p.get('detail', '')}")
    lines.append("\nSoll ich mich so verbessern? Antworte z. B. „#" + str(new[0]["id"]) + " ja“ oder „alle nein“.")
    return "\n".join(lines)


async def job_review(svc: Services) -> None:
    try:
        new = await review(svc)
    except Exception:  # noqa: BLE001
        log.exception("Selbstprüfung fehlgeschlagen")
        return
    if new:
        await svc.wa.send(format_proposals(new))


def quick_answer(svc: Services, text: str, now: datetime) -> str | None:
    """„#12 ja, #13 nein“ / „alle ja“ direkt nach den Vorschlägen – ohne KI."""
    last = svc.store.get("last_proposals") or {}
    ids = last.get("ids") or []
    if not ids or not last.get("at") or now - datetime.fromisoformat(last["at"]) > timedelta(days=4):
        return None
    t = text.strip().lower()
    pairs = re.findall(r"#?\s*(\d+)\s*[:\-]?\s*(ja|nein|yes|no|nö|ne)\b", t)
    m_all = re.fullmatch(r"(alle|alles|beide)\s+(ja|nein)[.!]?", t)
    decisions: list[tuple[int, bool]] = []
    if m_all:
        decisions = [(i, m_all.group(2) == "ja") for i in ids]
    elif pairs and re.fullmatch(r"[#\d\s:,\-und&janeinyesoö]+[.!]?", t):
        decisions = [(int(n), a in ("ja", "yes")) for n, a in pairs if int(n) in ids]
    if not decisions:
        return None
    lines = []
    for i, ok in decisions:
        r = decide(svc, i, ok)
        if "error" not in r:
            lines.append(f"{'✅' if ok else '🚫'} #{i} {r['title']} – {r['wirkung']}")
    return "\n".join(lines) or None


def developer_list(svc: Services) -> str:
    feats = items(svc, "angenommen")
    feats = [r for r in feats if r["kind"] == "funktion"]
    gaps = svc.store.get("capability_gaps", [])[-15:]
    rules = [r for r in items(svc, "angenommen") if r["kind"] == "verhalten"]
    lines = ["🛠️ *Verbesserungen*"]
    if rules:
        lines.append("\n*Schon gelernt (aktive Regeln):*")
        lines += [f"• #{r['id']} {r['title']}" for r in rules]
    lines.append("\n*Für den Entwickler (neue Funktionen, von dir gewünscht):*")
    lines += [f"• #{r['id']} {r['title']}: {r['detail']}" for r in feats] or ["• (nichts offen)"]
    if gaps:
        lines.append("\n*Das konnte ich zuletzt nicht:*")
        lines += [f"• {g['request']}" + (f" → Idee: {g['idea']}" if g["idea"] else "") for g in gaps]
    lines.append("\n_Tipp: Kopier diese Nachricht und gib sie Claude – dann wird es eingebaut._")
    return "\n".join(lines)


def read_update_note(svc: Services) -> str | None:
    """Nach einem automatischen Update legt deploy/auto_update.sh eine Notiz ab -> einmal melden."""
    import os
    path = os.path.join(svc.settings.data_dir, "update_note.txt")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            changes = [line.strip() for line in f if line.strip()]
        os.remove(path)
    except OSError:
        return None
    if not changes:
        return None
    return "🆕 *Ich habe mich gerade aktualisiert.* Neu:\n" + "\n".join(f"• {c}" for c in changes[:15])
