"""Kleine SQLite-Ablage: Chatverlauf, Zustände, To-dos, Noten, Gedächtnis."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    role TEXT NOT NULL,          -- 'user' oder 'model'
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    due TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    grade REAL NOT NULL,
    weight REAL NOT NULL DEFAULT 1,
    kind TEXT,
    date TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_ids (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    due_at TEXT NOT NULL,        -- ISO-Zeitpunkt mit Zeitzone
    repeat TEXT NOT NULL DEFAULT 'none',
    weekdays TEXT,               -- z. B. '0,6' für Mo + So (bei repeat='weekly')
    active INTEGER NOT NULL DEFAULT 1,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS countdowns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learn_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    set_name TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    right_count INTEGER NOT NULL DEFAULT 0,
    wrong_count INTEGER NOT NULL DEFAULT 0,
    last_asked TEXT
);
CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    remind_time TEXT,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS habit_log (
    habit_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    PRIMARY KEY (habit_id, date)
);
CREATE TABLE IF NOT EXISTS trainings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    title TEXT,
    rating INTEGER,
    duration_min INTEGER,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS list_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_name TEXT NOT NULL,     -- 'einkauf' oder 'wunsch'
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    target_price REAL,
    last_price REAL,
    alerted_price REAL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT,
    above REAL,
    below REAL,
    created TEXT NOT NULL
);
"""

# Spalten, die nach der ersten Version dazugekommen sind (werden bei alten Datenbanken ergänzt)
_MIGRATIONS = {
    "messages": {"chat": "INTEGER NOT NULL DEFAULT 0"},
    "todos": {"due_time": "TEXT", "remind_date": "TEXT", "kind": "TEXT", "subject": "TEXT",
              "next_nag": "TEXT", "done_at": "TEXT"},
}


# Thema für Nachrichten, die der Bot VON SICH AUS schickt (Tagesupdate, Erinnerungen, Routinen …):
# solche Nachrichten landen automatisch in einem eigenen Chat je Thema statt im offenen Gespräch.
TOPIC: ContextVar[tuple[str, str] | None] = ContextVar("chat_topic", default=None)
# Fester Chat für eine Anfrage (Gesprächsmodus): Antworten landen dort, auch wenn man inzwischen gewechselt hat
CHAT: ContextVar[int | None] = ContextVar("chat_fixed", default=None)
TALK_KEY = "talk_chats"  # Chats aus dem Gesprächsmodus (im Verlauf unter „Gespräche“)


@contextmanager
def topic(key: str, title: str):
    """Alles, was in diesem Block in den Verlauf geschrieben wird, kommt in den Themen-Chat „title“."""
    tok = TOPIC.set((key, title))
    try:
        yield
    finally:
        TOPIC.reset(tok)


TOPICS = {  # automatisch angelegte Chats (Schlüssel -> Name in der App)
    "tagesupdate": "☀️ Tagesupdate", "planung": "🗓️ Planung", "todos": "✅ To-dos & Erinnerungen",
    "termine": "📅 Termine", "boerse": "📈 Börse & Finanzen", "beobachtet": "👀 Beobachtet",
    "auftraege": "🧠 Aufträge", "lernen": "📚 Lernen", "konto": "💳 Konto & Abo", "system": "🛠️ System",
    "mitteilungen": "🔔 Mitteilungen", "bildschirm": "📱 Bildschirmzeit", "licht": "💡 Licht",
    "unterwegs": "🚌 Unterwegs", "fristen": "📌 Fristen & Abos",
}


# Einmaliges Umsortieren alter Bot-Nachrichten (vor den Themen-Chats lag alles in einem Chat).
# Zuerst zählt, WOMIT die Nachricht beginnt (sicher), erst dann Stichworte im Text.
_SORT_START: list[tuple[str, tuple[str, ...]]] = [
    ("todos", ("⏰ *Erinnerung", "🔁 *Erinnerung", "⏰ *Noch offen", "✨ *")),
    ("termine", ("⏰ In ", "🏫", "💬 Und, wie lief", "💪 Wie war", "📅")),
    ("tagesupdate", ("☀️", "🌙")),
    ("planung", ("🗓️",)),
    ("fristen", ("📌",)),
    ("auftraege", ("✅ *Hintergrundauftrag",)),
    ("beobachtet", ("🔔 *Es ist so weit", "🔔 *Seite hat sich", "💸")),
    ("boerse", ("📈", "📉")),
    ("unterwegs", ("🚌", "🚆", "🚪")),
    ("lernen", ("📇", "📚")),
    ("bildschirm", ("📱",)),
    ("licht", ("💡", "🎉 Fokus-Session", "☕ Pause", "▶️ Weiter geht", "🍅")),
    ("konto", ("💎", "🧾", "🚀", "↩️", "💳")),
    ("system", ("⚠️ *Selbsttest", "🧩", "🛠️", "🐞")),
]
_SORT_WORDS: list[tuple[str, tuple[str, ...]]] = [
    ("konto", ("PREMIUM", "Premium", "PRO-Anfrage", "Pro-Anfrage", "Pro-Abo", "Pro-Jahr", "Zahlungsmittel", "Abbuchung", "abgebucht", "Kündigung")),
    ("boerse", ("Börse", "DAX", "Kursalarm", "Marktbericht", "Nasdaq", "S&P")),
    ("todos", ("*Erinnerung:*", "*Noch offen:*")),
    ("lernen", ("Karteikarten", "Vokabel")),
    ("system", ("Fehlerbericht", "*Fehler*")),
]


def sort_key_for(text: str) -> str:
    t = (text or "").lstrip()
    if t.startswith("🔁 ") and "*Erinnerung" not in t[:40]:
        return "routinen"
    for key, starts in _SORT_START:
        if t.startswith(starts):
            return key
    for key, words in _SORT_WORDS:
        if any(w in t for w in words):
            return key
    return "mitteilungen"


TOPICS_EXTRA = {"routinen": "🔁 Routinen", "kalender": "📅 Kalender übertragen",
                "finanzen": "💶 Beleg oder Überweisung"}
MAIN_KEY, MAIN_TITLE = "haupt", "💬 Hauptchat"  # hier landet man beim Öffnen der App

# Hauptchat aufräumen (beim Schließen der App): eine Frage samt Antworten wandert in einen Themen-Chat,
# wenn die eigene Nachricht eindeutig zu GENAU einem Thema passt. Alles andere bleibt im Hauptchat.
_MAIN_SORT: list[tuple[str, tuple[str, ...]]] = [
    ("lernen", ("vokabel", "karteikart", "abfragen", "abfrage", "lernplan", "klausur", "lernen")),
    ("boerse", ("aktie", "börse", "dax", "depot", "etf", "bitcoin", "kursalarm")),
    ("unterwegs", ("bus ", "bahn", "zug ", "verbindung", "abfahrt", "haltestelle")),
    ("licht", ("licht", "lampe")),
    ("termine", ("termin", "kalender")),
    ("todos", ("erinner", "to-do", "todo")),
    ("bildschirm", ("bildschirmzeit",)),
]


def main_sort_key(text: str) -> str | None:
    t = (text or "").lower()
    # Stichwort am Wortanfang; endet es mit Leerzeichen, muss es ein ganzes Wort sein („zug“, nicht „Zugang“)
    hits = {key for key, words in _MAIN_SORT
            if any(re.search(r"\b" + re.escape(w.strip()) + (r"\b" if w.endswith(" ") else ""), t) for w in words)}
    return hits.pop() if len(hits) == 1 else None


def topic_for(key: str, title: str | None = None):
    return topic(key, title or TOPICS.get(key) or TOPICS_EXTRA.get(key, key))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            if path != ":memory:":
                # WAL: Lesen blockiert Schreiben nicht, übersteht Abstürze besser
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=30000")
            self._conn.executescript(_SCHEMA)
            for table, cols in _MIGRATIONS.items():
                have = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
                for col, typ in cols.items():
                    if col not in have:
                        self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat, id)")
            self._conn.commit()

    def backup(self, dest: str) -> None:
        """Konsistente Kopie der Datenbank (auch während der Bot läuft)."""
        target = sqlite3.connect(dest)
        try:
            with self._lock:
                self._conn.backup(target)
        finally:
            target.close()

    def _exec(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        if "messages" in sql and sql.lstrip()[:6].upper() in ("DELETE", "UPDATE"):
            self._unread_cache = None  # Nachrichten verschoben/gelöscht -> Ungelesen-Zahl neu berechnen
        with self._lock:
            cur = self._conn.execute(sql, args)
            rows = cur.fetchall()
            self._conn.commit()
            return rows

    def _insert(self, sql: str, args: tuple) -> int:
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return int(cur.lastrowid)

    # --- allgemeine Helfer für die Zusatzfunktionen -------------------------
    def query(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(r) for r in self._exec(sql, args)]

    def execute(self, sql: str, args: tuple = ()) -> int:
        """Führt UPDATE/DELETE aus und gibt die Anzahl betroffener Zeilen zurück."""
        if "messages" in sql:
            self._unread_cache = None
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur.rowcount

    def insert(self, sql: str, args: tuple) -> int:
        return self._insert(sql, args)

    # --- Schlüssel/Wert ---------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        rows = self._exec("SELECT value FROM kv WHERE key = ?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set(self, key: str, value: Any) -> None:
        self._exec(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    # --- Doppelte Webhook-Zustellungen erkennen -----------------------------
    def first_time_seen(self, msg_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("INSERT OR IGNORE INTO seen_ids(id, ts) VALUES(?, ?)", (msg_id, _now()))
            self._conn.commit()
            return cur.rowcount == 1

    # --- Chatverlauf ------------------------------------------------------
    def current_chat(self) -> int:
        fixed = CHAT.get()
        return int(fixed) if fixed is not None else int(self.get("chat_cur", 0) or 0)

    def talk_chats(self) -> list[int]:
        return [int(c) for c in (self.get(TALK_KEY) or [])]

    def start_talk(self) -> int:
        """Gesprächsmodus: eigener, neuer Chat (ist der aktuelle ein leerer Gesprächs-Chat, bleibt er es)."""
        cur, talks = self.current_chat(), self.talk_chats()
        if cur in talks and not self._exec("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (cur,)):
            return cur
        nxt = self._next_chat_id()
        self._mark_new(nxt)
        self.set(TALK_KEY, (talks + [nxt])[-500:])
        self.set("chat_cur", nxt)
        return nxt

    def add_message(self, role: str, text: str, chat: int | None = None) -> int:
        t = TOPIC.get()
        if chat is None:
            chat = self.topic_chat(*t) if t else self.current_chat()
        return self._insert("INSERT INTO messages(ts, role, text, chat) VALUES(?, ?, ?, ?)",
                            (_now(), role, text, chat))

    def note(self, key: str, text: str, title: str | None = None) -> int:
        """Bot-Nachricht direkt in den Themen-Chat legen."""
        return self.add_message("model", text, self.topic_chat(key, title or TOPICS.get(key, key)))

    def sort_old_into_topics(self, gap_min: int = 15) -> int:
        """Einmalig: alte Nachrichten, die der Bot VON SICH AUS geschickt hat, in die passenden Themen-Chats
        verschieben. Von sich aus = keine eigene Frage in den {gap_min} Minuten davor im selben Chat.
        Antworten auf Fragen, die Begrüßung und alles vom Nutzer bleiben, wo sie sind."""
        if self.get("topics_sorted"):
            return self.resort_topics()
        if not self._max_id():  # neues Konto: nichts zu tun
            self.set("topics_sorted", 1)
            self.set("topics_sorted_v", 2)
            return 0
        self._read_map_init()  # Altes gilt als gelesen – nichts leuchtet nach dem Umsortieren rot
        from datetime import timedelta
        topic_ids = {int(c) for c in (self.get("chat_meta") or {})}
        last_user: dict[int, datetime] = {}
        first_seen: set[int] = set()
        moves: dict[str, list[int]] = {}
        for r in self._exec("SELECT id, ts, role, text, chat FROM messages ORDER BY id"):
            chat = r["chat"]
            if chat in topic_ids:
                continue
            try:
                ts = datetime.fromisoformat(r["ts"])
            except (TypeError, ValueError):
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if r["role"] == "user":
                last_user[chat] = ts
                first_seen.add(chat)
                continue
            text = r["text"] or ""
            if chat not in first_seen and text.startswith("👋"):  # Begrüßung bleibt im ersten Chat
                first_seen.add(chat)
                continue
            first_seen.add(chat)
            lu = last_user.get(chat)
            if lu is not None and ts - lu <= timedelta(minutes=gap_min):
                continue  # Antwort auf eine eigene Frage
            if text.startswith(("📎", "🖼️")):
                continue  # Dateien gehören zum Gespräch
            moves.setdefault(sort_key_for(text), []).append(r["id"])
        n = 0
        for key, ids in moves.items():
            cid = self.topic_chat(key, TOPICS.get(key) or TOPICS_EXTRA.get(key, key))
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                n += self._exec_count(f"UPDATE messages SET chat = ? WHERE id IN ({','.join('?' * len(part))})",
                                      (cid, *part))
        self.set("topics_sorted", self._max_id() or 1)
        self.set("topics_sorted_v", 2)  # schon mit den aktuellen Regeln sortiert
        return n

    def resort_topics(self) -> int:
        """Einmal nachsortieren: früher einsortierte Nachrichten mit den genaueren Regeln prüfen
        (nur, was beim ersten Umsortieren verschoben wurde – nichts, was danach gezielt dort ankam)."""
        if int(self.get("topics_sorted_v", 0) or 0) >= 2:
            return 0
        upto = int(self.get("topics_sorted", 0) or 0)
        meta = self.get("chat_meta") or {}
        by_key = {m.get("topic"): int(c) for c, m in meta.items()}
        n = 0
        if upto > 1:
            auto = {int(c): m.get("topic") for c, m in meta.items()
                    if m.get("topic") in TOPICS or m.get("topic") in TOPICS_EXTRA}
            moves: dict[str, list[int]] = {}
            for r in self._exec("SELECT id, text, chat FROM messages WHERE role = 'model' AND id <= ?", (upto,)):
                cur_key = auto.get(r["chat"])
                if cur_key is None:
                    continue
                key = sort_key_for(r["text"])
                if key != cur_key:
                    moves.setdefault(key, []).append(r["id"])
            for key, ids in moves.items():
                cid = by_key.get(key) or self.topic_chat(key, TOPICS.get(key) or TOPICS_EXTRA.get(key, key))
                for i in range(0, len(ids), 500):
                    part = ids[i:i + 500]
                    n += self._exec_count(f"UPDATE messages SET chat = ? WHERE id IN ({','.join('?' * len(part))})",
                                          (cid, *part))
        self.set("topics_sorted_v", 2)
        return n

    def _exec_count(self, sql: str, args: tuple) -> int:
        self._unread_cache = None
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur.rowcount

    def _next_chat_id(self) -> int:
        top = self._exec("SELECT MAX(chat) AS m FROM messages")[0]["m"] or 0
        nxt = max(int(top), int(self.get("chat_seq", 0) or 0), self.current_chat()) + 1
        self.set("chat_seq", nxt)
        return nxt

    def _max_id(self) -> int:
        return int(self._exec("SELECT MAX(id) AS m FROM messages")[0]["m"] or 0)

    def topic_chat(self, key: str, title: str) -> int:
        """Chat für ein Thema (legt ihn beim ersten Mal an – der Nutzer muss nichts tun)."""
        topics = self.get("chat_topics") or {}
        cid = topics.get(key)
        meta = self.get("chat_meta") or {}
        if cid is None:
            cid = self._next_chat_id()
            topics[key] = cid
            self.set("chat_topics", topics)
            self._mark_new(cid)
        if (meta.get(str(cid)) or {}).get("title") != title:
            meta[str(cid)] = {"title": title, "topic": key}
            self.set("chat_meta", meta)
        return int(cid)

    def main_chat(self) -> int:
        return self.topic_chat(MAIN_KEY, MAIN_TITLE)

    def open_main(self) -> int:
        """Beim Öffnen der App: zurück in den Hauptchat."""
        cid = self.main_chat()
        self.set("chat_cur", cid)
        return cid

    def sort_main(self) -> int:
        """Hauptchat aufräumen: eindeutige Themen wandern samt Antworten in ihren Themen-Chat (ohne roten Punkt)."""
        main = self.main_chat()
        since = int(self.get("main_sorted", 0) or 0)
        rows = self._exec("SELECT id, role, text FROM messages WHERE chat = ? AND id > ? ORDER BY id", (main, since))
        if not rows:
            return 0
        groups: list[list] = []
        for r in rows:
            if r["role"] == "user" and not (r["text"] or "").startswith(("📎", "🖼️")):
                groups.append([r["text"] or "", []])
            if groups:
                groups[-1][1].append(r["id"])
        n, before = 0, self.unread()
        for text, ids in groups:
            key = main_sort_key(text)
            if not key:
                continue
            cid = self.topic_chat(key, TOPICS.get(key) or TOPICS_EXTRA.get(key, key))
            n += self._exec_count(f"UPDATE messages SET chat = ? WHERE id IN ({','.join('?' * len(ids))})", (cid, *ids))
            if not before.get(cid):  # eigenes Gespräch -> kein roter Punkt
                self.mark_read(cid)
        self.set("main_sorted", rows[-1]["id"])
        return n

    # --- Gelesen / ungelesen ------------------------------------------------
    def _read_map_init(self) -> dict:
        """Beim ersten Mal gilt alles Bisherige als gelesen."""
        rm = self.get("chat_read")
        if rm is None:
            top = self._max_id()
            rm = {str(r["chat"]): top for r in self._exec("SELECT DISTINCT chat FROM messages")}
            rm["*"] = top
            self.set("chat_read", rm)
        return rm

    def mark_read(self, chat: int) -> None:
        rm = self._read_map_init()
        top = self._exec("SELECT MAX(id) AS m FROM messages WHERE chat = ?", (int(chat),))[0]["m"] or 0
        changed = int(rm.get(str(chat), 0)) < top
        if changed:
            rm[str(chat)] = top
        # Chats ohne eigenen Merker gibt es nur von früher – den Sammel-Merker nachziehen, damit die Abfrage klein bleibt
        known = {int(k) for k in rm if k != "*"}
        missing = [r["chat"] for r in self._exec("SELECT DISTINCT chat FROM messages") if r["chat"] not in known]
        for c in missing:
            rm[str(c)] = int(rm.get("*", 0))
        allm = self._max_id()
        if missing or int(rm.get("*", 0)) < allm:
            rm["*"] = allm
            changed = True
        if changed:
            self.set("chat_read", rm)

    def unread(self) -> dict[int, int]:
        """Ungelesene Bot-Nachrichten je Chat (eine kleine Abfrage, nur neue Zeilen über den Index)."""
        rm = self._read_map_init()
        key = (self._max_id(), json.dumps(rm, sort_keys=True))
        hit = getattr(self, "_unread_cache", None)
        if hit and hit[0] == key:  # nichts Neues und nichts gelesen seit der letzten Abfrage
            return dict(hit[1])
        floor = min([int(v) for v in rm.values()] or [0])
        out: dict[int, int] = {}
        for r in self._exec("SELECT chat, id FROM messages WHERE role = 'model' AND id > ?", (floor,)):
            if r["id"] > int(rm.get(str(r["chat"]), rm.get("*", 0))):
                out[r["chat"]] = out.get(r["chat"], 0) + 1
        self._unread_cache = (key, dict(out))
        return out

    def history(self, limit: int = 20, recent_hours: int = 6) -> list[dict]:
        """Verlauf für die KI: der offene Chat plus automatische Nachrichten der letzten Stunden aus den
        Themen-Chats – so versteht sie auch eine Antwort auf das Tagesupdate oder eine Erinnerung."""
        cur = self.current_chat()
        topics = [int(c) for c in (self.get("chat_meta") or {}) if int(c) != cur]
        if topics:
            from datetime import timedelta
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=recent_hours)).isoformat()
            marks = ",".join("?" * len(topics))
            rows = self._exec(f"SELECT role, text FROM messages WHERE chat = ? OR (chat IN ({marks}) AND role = 'model' "
                              f"AND ts > ?) ORDER BY id DESC LIMIT ?", (cur, *topics, cutoff, limit))
        else:
            rows = self._exec("SELECT role, text FROM messages WHERE chat = ? ORDER BY id DESC LIMIT ?", (cur, limit))
        return [dict(r) for r in reversed(rows)]

    # --- Mehrere Chats: neu beginnen, wechseln, löschen -------------------------
    def new_chat(self) -> int:
        """Neuen, leeren Chat beginnen (ist der aktuelle noch leer, bleibt er es)."""
        cur = self.current_chat()
        if (not self._exec("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (cur,)) and not self._is_topic(cur)
                and cur not in self.talk_chats()):
            return cur
        nxt = self._next_chat_id()
        self._mark_new(nxt)
        self.set("chat_cur", nxt)
        return nxt

    def _mark_new(self, chat: int) -> None:
        rm = self._read_map_init()
        rm[str(chat)] = self._max_id()
        self.set("chat_read", rm)

    def _is_topic(self, chat: int) -> bool:
        return str(chat) in (self.get("chat_meta") or {})

    def switch_chat(self, chat: int) -> bool:
        if not self._exec("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (int(chat),)):
            return False
        self.set("chat_cur", int(chat))
        return True

    def chats(self) -> list[dict]:
        rows = self._exec(
            "SELECT chat, COUNT(*) AS n, MIN(id) AS first_id, MAX(id) AS last_id, MAX(ts) AS last_ts, "
            "(SELECT substr(text, 1, 120) FROM messages m2 WHERE m2.chat = m.chat AND m2.role = 'user' "
            " ORDER BY id LIMIT 1) AS title, "
            "(SELECT substr(text, 1, 160) FROM messages m3 WHERE m3.chat = m.chat ORDER BY id DESC LIMIT 1) AS last "
            "FROM messages m GROUP BY chat ORDER BY last_id DESC")
        meta, unread, talks = self.get("chat_meta") or {}, self.unread(), set(self.talk_chats())
        out = []
        for r in rows:
            d = dict(r)
            d["talk"] = d["chat"] in talks
            m = meta.get(str(d["chat"]))
            if m:  # automatisch angelegter Themen-Chat
                d["title"], d["topic"] = m["title"], m.get("topic")
            d["unread"] = unread.get(d["chat"], 0)
            out.append(d)
        return out

    def chat_title(self, chat: int) -> str:
        """Name eines Chats für die Anzeige oben: Themen-Chat -> sein Name, sonst die erste eigene Frage."""
        m = (self.get("chat_meta") or {}).get(str(int(chat)))
        if m:
            return m.get("title") or ""
        r = self._exec("SELECT substr(text, 1, 80) AS t FROM messages WHERE chat = ? AND role = 'user' "
                       "ORDER BY id LIMIT 1", (int(chat),))
        return (r[0]["t"] if r else "") or "Neuer Chat"

    def delete_chat(self, chat: int) -> int:
        """Chat endgültig löschen. War es der aktuelle, geht es mit einem neuen, leeren Chat weiter."""
        self._unread_cache = None
        with self._lock:
            cur = self._conn.execute("DELETE FROM messages WHERE chat = ?", (int(chat),))
            self._conn.commit()
            n = cur.rowcount
        rm = self._read_map_init()
        if self._is_topic(int(chat)):
            rm[str(chat)] = self._max_id()  # Themen-Chat bleibt reserviert, beginnt aber leer und gelesen
        else:
            rm.pop(str(chat), None)
        self.set("chat_read", rm)
        if int(chat) == self.current_chat():
            nxt = self._next_chat_id()
            self._mark_new(nxt)
            self.set("chat_cur", nxt)
        return n

    # --- To-dos -----------------------------------------------------------
    def add_todo(self, text: str, due: str | None = None, due_time: str | None = None, kind: str | None = None,
                 subject: str | None = None, remind_date: str | None = None, next_nag: str | None = None) -> int:
        return self._insert(
            "INSERT INTO todos(text, due, due_time, kind, subject, remind_date, next_nag, created) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (text, due, due_time, kind, subject, remind_date or due, next_nag, _now()))

    def open_todos(self) -> list[dict]:
        rows = self._exec(
            "SELECT id, text, due, due_time, kind, subject, remind_date, next_nag FROM todos WHERE done = 0 "
            "ORDER BY due IS NULL, due, due_time IS NULL, due_time, id"
        )
        return [dict(r) for r in rows]

    def complete_todo(self, todo_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("UPDATE todos SET done = 1, done_at = ? WHERE id = ? AND done = 0",
                                     (_now(), todo_id))
            self._conn.commit()
            return cur.rowcount == 1

    # --- Noten ------------------------------------------------------------
    def add_grade(self, subject: str, grade: float, weight: float = 1.0, kind: str | None = None,
                  date: str | None = None, note: str | None = None) -> int:
        return self._insert(
            "INSERT INTO grades(subject, grade, weight, kind, date, note) VALUES(?, ?, ?, ?, ?, ?)",
            (subject.strip(), grade, weight, kind, date, note),
        )

    def grades(self, subject: str | None = None) -> list[dict]:
        if subject:
            rows = self._exec(
                "SELECT * FROM grades WHERE lower(subject) = lower(?) ORDER BY date, id", (subject.strip(),)
            )
        else:
            rows = self._exec("SELECT * FROM grades ORDER BY subject, date, id")
        return [dict(r) for r in rows]

    def delete_grade(self, grade_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM grades WHERE id = ?", (grade_id,))
            self._conn.commit()
            return cur.rowcount == 1

    # --- Gedächtnis (Dinge, die sich der Assistent dauerhaft merkt) ---------
    def add_memory(self, text: str) -> int:
        text = " ".join(text.split())
        for m in self.memories():
            if m["text"].lower() == text.lower():
                return m["id"]
        return self._insert("INSERT INTO memories(text, created) VALUES(?, ?)", (text, _now()))

    def update_memory(self, memory_id: int, text: str) -> bool:
        with self._lock:
            cur = self._conn.execute("UPDATE memories SET text = ? WHERE id = ?", (" ".join(text.split()), memory_id))
            self._conn.commit()
            return cur.rowcount == 1

    def memories(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT id, text FROM memories ORDER BY id")]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount == 1
