"""Geteilte Listen (Einkauf, To-dos, freie Listen) – über Konten hinweg.

Alle Listen liegen in der Besitzer-Datenbank (root.store), weil mehrere Konten darauf zugreifen.
Ein Mitglied ist ein Konto-Ordner („" = Besitzer/Admin). Erstellen braucht Premium, mitmachen kann jeder.
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

KINDS = {"einkauf": ("🛒", "Einkaufsliste"), "todo": ("📋", "To-do-Liste"), "frei": ("📝", "Liste"),
         "wunsch": ("🎁", "Wunschliste"), "geschenk": ("🎀", "Geschenkliste")}
NOTIFY = ("wichtig", "alle")
MAX_LISTS = 30
MAX_ITEMS = 300
MAX_MEMBERS = 12
INVITE_DAYS = 7
COLORS = ["#1d4fc4", "#e5484d", "#1d9a5b", "#8b5cf6", "#f97316", "#0ea5a4", "#d946ef", "#ca8a04"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shared_lists (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL,
  owner TEXT NOT NULL, notify TEXT NOT NULL DEFAULT 'wichtig', created TEXT NOT NULL, done_note TEXT);
CREATE TABLE IF NOT EXISTS shared_members (list_id INTEGER NOT NULL, folder TEXT NOT NULL, joined TEXT NOT NULL,
  PRIMARY KEY (list_id, folder));
CREATE TABLE IF NOT EXISTS shared_items (id INTEGER PRIMARY KEY AUTOINCREMENT, list_id INTEGER NOT NULL, text TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0, added_by TEXT, done_by TEXT, assignee TEXT, due TEXT, dish TEXT,
  created TEXT NOT NULL, done_at TEXT);
CREATE TABLE IF NOT EXISTS shared_invites (code TEXT PRIMARY KEY, list_id INTEGER NOT NULL, created TEXT NOT NULL,
  expires TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS shared_items_list ON shared_items(list_id, done);
CREATE INDEX IF NOT EXISTS shared_members_folder ON shared_members(folder)
"""


def ensure(root) -> None:
    if not root.store.get("_shared_lists_v1"):
        for stmt in _SCHEMA.strip().split(";"):
            if stmt.strip():
                root.store.execute(stmt)
        root.store.set("_shared_lists_v1", 1)
    if not root.store.get("_shared_lists_v2"):  # Wünsche/Geschenke: Preis, Budget, „für wen“
        for stmt in ("ALTER TABLE shared_items ADD COLUMN price INTEGER", "ALTER TABLE shared_lists ADD COLUMN budget INTEGER",
                     "ALTER TABLE shared_lists ADD COLUMN for_name TEXT"):
            try:
                root.store.execute(stmt)
            except Exception:
                pass  # Spalte gibt es schon
        root.store.set("_shared_lists_v2", 1)


def _now(root) -> str:
    return root.now().isoformat(timespec="seconds")


# --- Personen -----------------------------------------------------------------------------------------------
def member_name(root, folder: str) -> str:
    if folder:
        rows = root.store.query("SELECT name FROM app_users WHERE folder = ? ORDER BY id LIMIT 1", (folder,))
    else:
        rows = root.store.query("SELECT name FROM app_users WHERE folder IS NULL OR folder = '' ORDER BY id LIMIT 1")
    name = (rows[0]["name"] if rows else "") or ("Admin" if not folder else "Jemand")
    return name.split(" ")[0][:20]


def _color(folder: str) -> str:
    return COLORS[sum(map(ord, folder or "admin")) % len(COLORS)]


def _person(root, folder: str, me: str) -> dict:
    n = member_name(root, folder)
    return {"id": folder, "name": "Du" if folder == me else n, "initial": (n[:1] or "?").upper(),
            "color": _color(folder), "me": folder == me}


# --- Zugriff ------------------------------------------------------------------------------------------------
def _row(root, lid: int) -> dict | None:
    rows = root.store.query("SELECT * FROM shared_lists WHERE id = ?", (int(lid),))
    return dict(rows[0]) if rows else None


def members(root, lid: int) -> list[str]:
    return [r["folder"] for r in root.store.query(
        "SELECT folder FROM shared_members WHERE list_id = ? ORDER BY joined", (int(lid),))]


def get_list(root, lid: int, me: str) -> dict:
    """Liste holen – nur für Mitglieder."""
    ensure(root)
    L = _row(root, lid)
    if not L or me not in members(root, lid):
        raise LookupError("Diese Liste gibt es nicht (mehr) oder du bist kein Mitglied.")
    return L


def my_lists(root, me: str) -> list[dict]:
    ensure(root)
    return [dict(r) for r in root.store.query(
        "SELECT l.* FROM shared_lists l JOIN shared_members m ON m.list_id = l.id WHERE m.folder = ? "
        "ORDER BY CASE l.kind WHEN 'einkauf' THEN 0 WHEN 'todo' THEN 1 WHEN 'wunsch' THEN 3 WHEN 'geschenk' THEN 4 ELSE 2 END, l.id", (me,))]


def has_any(root, me: str) -> bool:
    ensure(root)
    return bool(root.store.query("SELECT 1 FROM shared_members WHERE folder = ? LIMIT 1", (me,)))


def overview(root, me: str) -> list[dict]:
    out = []
    for L in my_lists(root, me):
        cnt = root.store.query("SELECT SUM(done = 0) AS open, SUM(done = 1) AS done, "
                               "SUM(done = 0 AND assignee = ?) AS mine, SUM(CASE WHEN done = 0 THEN COALESCE(price, 0) ELSE 0 END) AS summe, "
                               "SUM(CASE WHEN done = 1 THEN COALESCE(price, 0) ELSE 0 END) AS gekauft FROM shared_items WHERE list_id = ?",
                               (me, L["id"]))[0]
        mem = members(root, L["id"])
        out.append({"id": L["id"], "kind": L["kind"], "name": L["name"], "emoji": KINDS[L["kind"]][0],
                    "open": cnt["open"] or 0, "done": cnt["done"] or 0, "mine": cnt["mine"] or 0,
                    "shared": len(mem) > 1, "owner": L["owner"] == me,
                    "budget": L.get("budget"), "for_name": L.get("for_name"),
                    "summe": cnt["summe"] or 0, "gekauft": cnt["gekauft"] or 0,
                    "members": [_person(root, f, me) for f in mem if f != me][:5]})
    return out


def detail(root, lid: int, me: str) -> dict:
    L = get_list(root, lid, me)
    items = [dict(r) for r in root.store.query(
        "SELECT * FROM shared_items WHERE list_id = ? ORDER BY done, CASE WHEN due IS NULL THEN 1 ELSE 0 END, due, id",
        (L["id"],))]
    names: dict[str, str] = {}

    def nm(f):
        if f is None:
            return None
        if f not in names:
            names[f] = "du" if f == me else member_name(root, f)
        return names[f]
    for it in items:
        it["von"] = nm(it.get("added_by"))
        it["zustaendig"] = nm(it.get("assignee"))
        it["mir"] = it.get("assignee") == me
    mem = members(root, L["id"])
    seit = {r["folder"]: r["joined"] for r in root.store.query(
        "SELECT folder, joined FROM shared_members WHERE list_id = ?", (L["id"],))}
    return {"id": L["id"], "kind": L["kind"], "name": L["name"], "emoji": KINDS[L["kind"]][0],
            "notify": L["notify"], "owner": L["owner"] == me, "budget": L.get("budget"), "for_name": L.get("for_name"),
            "summe": sum(i.get("price") or 0 for i in items if not i["done"]),
            "gekauft": sum(i.get("price") or 0 for i in items if i["done"]), "owner_name": member_name(root, L["owner"]),
            "members": [_person(root, f, me) | {"owner": f == L["owner"], "seit": (seit.get(f) or "")[:10]} for f in mem],
            "items": items, "open": sum(1 for i in items if not i["done"]),
            "done": sum(1 for i in items if i["done"])}


# --- Listen anlegen / ändern --------------------------------------------------------------------------------
def _cents(v) -> int | None:
    try:
        c = int(round(float(str(v).replace(",", ".")) * 100))
    except (TypeError, ValueError):
        return None
    return c if 0 < c <= 10_000_000 else None


def create(root, me: str, name: str, kind: str = "frei", budget=None, for_name: str | None = None) -> dict:
    ensure(root)
    kind = kind if kind in KINDS else "frei"
    name = re.sub(r"\s+", " ", (name or "").strip())[:40] or KINDS[kind][1]
    if len(my_lists(root, me)) >= MAX_LISTS:
        raise ValueError(f"Du hast schon {MAX_LISTS} Listen – lösche eine alte, dann geht es wieder.")
    lid = root.store.insert("INSERT INTO shared_lists(kind, name, owner, created, budget, for_name) VALUES(?, ?, ?, ?, ?, ?)",
                            (kind, name, me, _now(root), _cents(budget) if kind == "geschenk" else None,
                             re.sub(r"\s+", " ", (for_name or "").strip())[:30] or None if kind == "geschenk" else None))
    root.store.execute("INSERT INTO shared_members(list_id, folder, joined) VALUES(?, ?, ?)", (lid, me, _now(root)))
    return {"id": lid, "name": name, "kind": kind}


def rename(root, lid: int, me: str, name: str) -> None:
    get_list(root, lid, me)
    name = re.sub(r"\s+", " ", (name or "").strip())[:40]
    if not name:
        raise ValueError("Bitte gib einen Namen ein.")
    root.store.execute("UPDATE shared_lists SET name = ? WHERE id = ?", (name, int(lid)))


def set_notify(root, lid: int, me: str, mode: str) -> None:
    get_list(root, lid, me)
    if mode not in NOTIFY:
        raise ValueError("Unbekannte Einstellung.")
    root.store.execute("UPDATE shared_lists SET notify = ? WHERE id = ?", (mode, int(lid)))


def delete_or_leave(root, lid: int, me: str) -> str:
    """Ersteller löscht die Liste für alle, Mitglieder verlassen sie nur."""
    L = get_list(root, lid, me)
    if L["owner"] == me:
        for t in ("shared_items", "shared_members", "shared_invites"):
            root.store.execute(f"DELETE FROM {t} WHERE list_id = ?", (L["id"],))
        root.store.execute("DELETE FROM shared_lists WHERE id = ?", (L["id"],))
        return "deleted"
    root.store.execute("DELETE FROM shared_members WHERE list_id = ? AND folder = ?", (L["id"], me))
    root.store.execute("UPDATE shared_items SET assignee = NULL WHERE list_id = ? AND assignee = ?", (L["id"], me))
    return "left"


def remove_member(root, lid: int, me: str, folder: str) -> None:
    L = get_list(root, lid, me)
    if L["owner"] != me:
        raise PermissionError("Nur wer die Liste erstellt hat, kann Personen entfernen.")
    if folder == me:
        raise ValueError("Du kannst dich nicht selbst entfernen – lösche die Liste stattdessen.")
    root.store.execute("DELETE FROM shared_members WHERE list_id = ? AND folder = ?", (L["id"], folder))
    root.store.execute("UPDATE shared_items SET assignee = NULL WHERE list_id = ? AND assignee = ?", (L["id"], folder))


# --- Einladen ------------------------------------------------------------------------------------------------
def _norm_code(code: str) -> str:
    c = re.sub(r"[^A-Z0-9]", "", (code or "").upper())
    return f"{c[:3]}-{c[3:6]}" if len(c) == 6 else c


def invite(root, lid: int, me: str) -> dict:
    L = get_list(root, lid, me)
    if len(members(root, lid)) >= MAX_MEMBERS:
        raise ValueError(f"Eine Liste kann höchstens {MAX_MEMBERS} Personen haben.")
    now = root.now()
    for r in root.store.query("SELECT * FROM shared_invites WHERE list_id = ?", (L["id"],)):
        if r["expires"] > now.isoformat():
            return {"code": r["code"], "expires": r["expires"][:10], "name": L["name"]}
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(secrets.choice(alphabet) for _ in range(3)) + "-" + "".join(secrets.choice(alphabet) for _ in range(3))
    exp = (now + timedelta(days=INVITE_DAYS)).isoformat(timespec="seconds")
    root.store.execute("DELETE FROM shared_invites WHERE list_id = ?", (L["id"],))
    root.store.execute("INSERT INTO shared_invites(code, list_id, created, expires) VALUES(?, ?, ?, ?)",
                       (code, L["id"], _now(root), exp))
    return {"code": code, "expires": exp[:10], "name": L["name"]}


def invite_info(root, code: str) -> dict | None:
    ensure(root)
    rows = root.store.query("SELECT i.*, l.name, l.kind, l.owner FROM shared_invites i JOIN shared_lists l "
                            "ON l.id = i.list_id WHERE i.code = ?", (_norm_code(code),))
    if not rows or rows[0]["expires"] < root.now().isoformat():
        return None
    r = dict(rows[0])
    return {"list_id": r["list_id"], "name": r["name"], "kind": r["kind"], "emoji": KINDS[r["kind"]][0],
            "von": member_name(root, r["owner"])}


def join(root, code: str, me: str) -> dict:
    info = invite_info(root, code)
    if not info:
        raise ValueError("Der Code stimmt nicht oder ist abgelaufen. Lass dir einen neuen schicken.")
    lid = info["list_id"]
    if me in members(root, lid):
        return {"id": lid, "name": info["name"], "schon": True}
    if len(members(root, lid)) >= MAX_MEMBERS:
        raise ValueError("Diese Liste ist schon voll.")
    root.store.execute("INSERT INTO shared_members(list_id, folder, joined) VALUES(?, ?, ?)", (lid, me, _now(root)))
    return {"id": lid, "name": info["name"], "schon": False}


# --- Einträge ------------------------------------------------------------------------------------------------
def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip())[:120]


def add_items(root, lid: int, me: str, texts: list[str], dish: str | None = None, price=None) -> list[int]:
    L = get_list(root, lid, me)
    texts = [_clean(t) for t in texts if _clean(t)]
    if not texts:
        raise ValueError("Was soll auf die Liste?")
    n = root.store.query("SELECT COUNT(*) AS n FROM shared_items WHERE list_id = ?", (L["id"],))[0]["n"]
    if n + len(texts) > MAX_ITEMS:
        raise ValueError("Die Liste ist voll – lösche erledigte Einträge.")
    have = {r["text"].lower() for r in root.store.query(
        "SELECT text FROM shared_items WHERE list_id = ? AND done = 0", (L["id"],))}
    ids = []
    for t in texts:
        if t.lower() in have:
            continue
        have.add(t.lower())
        ids.append(root.store.insert("INSERT INTO shared_items(list_id, text, added_by, dish, created, price) "
                                     "VALUES(?, ?, ?, ?, ?, ?)", (L["id"], t, me, (dish or None), _now(root),
                                                                  _cents(price) if len(texts) == 1 else None)))
    return ids


def _item(root, lid: int, iid: int) -> dict:
    rows = root.store.query("SELECT * FROM shared_items WHERE id = ? AND list_id = ?", (int(iid), int(lid)))
    if not rows:
        raise LookupError("Den Eintrag gibt es nicht mehr.")
    return dict(rows[0])


def set_done(root, lid: int, me: str, iid: int, done: bool) -> bool:
    """Gibt True zurück, wenn dadurch alles erledigt ist."""
    get_list(root, lid, me)
    _item(root, lid, iid)
    root.store.execute("UPDATE shared_items SET done = ?, done_by = ?, done_at = ? WHERE id = ?",
                       (1 if done else 0, me if done else None, _now(root) if done else None, int(iid)))
    if not done:
        return False
    left = root.store.query("SELECT COUNT(*) AS n FROM shared_items WHERE list_id = ? AND done = 0", (int(lid),))[0]["n"]
    return left == 0


def edit_item(root, lid: int, me: str, iid: int, text: str | None = None, assignee: str | None = "-",
              due: str | None = "-", price="-") -> dict:
    get_list(root, lid, me)
    it = _item(root, lid, iid)
    if text is not None and _clean(text):
        root.store.execute("UPDATE shared_items SET text = ? WHERE id = ?", (_clean(text), it["id"]))
    if price != "-":
        root.store.execute("UPDATE shared_items SET price = ? WHERE id = ?", (_cents(price), it["id"]))
    if assignee != "-":
        if assignee and assignee not in members(root, lid):
            raise ValueError("Diese Person ist nicht in der Liste.")
        root.store.execute("UPDATE shared_items SET assignee = ? WHERE id = ?", (assignee or None, it["id"]))
    if due != "-":
        if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            raise ValueError("Datum bitte als JJJJ-MM-TT.")
        root.store.execute("UPDATE shared_items SET due = ? WHERE id = ?", (due or None, it["id"]))
    return {**it, "new_assignee": None if assignee == "-" else assignee}


def delete_item(root, lid: int, me: str, iid: int) -> None:
    get_list(root, lid, me)
    root.store.execute("DELETE FROM shared_items WHERE id = ? AND list_id = ?", (int(iid), int(lid)))


def clear_done(root, lid: int, me: str) -> int:
    get_list(root, lid, me)
    return root.store.execute("DELETE FROM shared_items WHERE list_id = ? AND done = 1", (int(lid),)) or 0


def clear_all(root, lid: int, me: str) -> int:
    get_list(root, lid, me)
    return root.store.execute("DELETE FROM shared_items WHERE list_id = ?", (int(lid),)) or 0


def find_list(root, me: str, name: str | None, kind: str | None = None) -> dict | None:
    """Liste über den Namen finden (für den Chat). Ohne Namen: die erste passende Art."""
    lists = my_lists(root, me)
    if kind:
        lists_k = [L for L in lists if L["kind"] == kind]
    else:
        lists_k = lists
    n = (name or "").strip().lower()
    if n:
        for L in lists:
            if L["name"].lower() == n:
                return L
        words = [w for w in re.split(r"\W+", n) if len(w) > 2 and w not in ("liste", "die", "der", "das")]
        for L in lists:
            ln = L["name"].lower()
            if words and all(w in ln for w in words):
                return L
        for L in lists:
            ln = L["name"].lower()
            if any(w in ln for w in words):
                return L
    return lists_k[0] if lists_k else None


# --- Lieblingsgerichte (pro Konto, im eigenen Tresor) --------------------------------------------------------
FAV_KEY = "fav_dishes"


def favs(svc) -> list[str]:
    return list(svc.store.get(FAV_KEY) or [])


def fav_add(svc, name: str) -> list[str]:
    name = _clean(name)[:40]
    if not name:
        raise ValueError("Wie heißt das Gericht?")
    f = [x for x in favs(svc) if x.lower() != name.lower()] + [name]
    svc.store.set(FAV_KEY, f[-20:])
    return f[-20:]


def fav_remove(svc, name: str) -> list[str]:
    f = [x for x in favs(svc) if x.lower() != (name or "").strip().lower()]
    svc.store.set(FAV_KEY, f)
    return f


# --- Mitteilungen ------------------------------------------------------------------------------------------
def _svc_of(root, folder: str):
    if not folder:
        return root
    t = getattr(root, "tenants", None)
    return t.open(folder, tick=True)[0] if t else None


async def _push(root, folder: str, title: str, text: str) -> None:
    try:
        svc = _svc_of(root, folder)
        if svc is None:
            return
        from .webapp import push_all
        await push_all(svc, text, title=title, url="/app/#todos")
    except Exception:
        log.warning("Listen-Mitteilung an %s fehlgeschlagen", folder or "admin", exc_info=True)


def notify(root, lid: int, me: str, event: str, text: str, to: list[str] | None = None) -> list[str]:
    """event: 'aenderung' (nur bei notify=alle), 'zugeteilt' / 'fertig' (immer). Gibt die Empfänger zurück."""
    L = _row(root, lid)
    if not L:
        return []
    if event == "aenderung" and L["notify"] != "alle":
        return []
    who = to if to is not None else [f for f in members(root, lid) if f != me]
    who = [f for f in who if f != me]
    if not who:
        return []
    title = f"{KINDS[L['kind']][0]} {L['name']}"
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return who
    for f in who:
        loop.create_task(_push(root, f, title, text))
    return who


def actor(root, me: str) -> str:
    return member_name(root, me)


def stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")
