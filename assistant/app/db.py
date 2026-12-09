"""Kleine SQLite-Ablage: Chatverlauf, Zustände, To-dos, Noten, Gedächtnis."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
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
        return int(self.get("chat_cur", 0) or 0)

    def add_message(self, role: str, text: str) -> None:
        self._insert("INSERT INTO messages(ts, role, text, chat) VALUES(?, ?, ?, ?)",
                     (_now(), role, text, self.current_chat()))

    def history(self, limit: int = 20) -> list[dict]:
        rows = self._exec("SELECT role, text FROM messages WHERE chat = ? ORDER BY id DESC LIMIT ?",
                          (self.current_chat(), limit))
        return [dict(r) for r in reversed(rows)]

    # --- Mehrere Chats: neu beginnen, wechseln, löschen -------------------------
    def new_chat(self) -> int:
        """Neuen, leeren Chat beginnen (ist der aktuelle noch leer, bleibt er es)."""
        cur = self.current_chat()
        if not self._exec("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (cur,)):
            return cur
        top = self._exec("SELECT MAX(chat) AS m FROM messages")[0]["m"] or 0
        nxt = max(int(top), int(self.get("chat_seq", 0) or 0)) + 1
        self.set("chat_seq", nxt)
        self.set("chat_cur", nxt)
        return nxt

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
        return [dict(r) for r in rows]

    def delete_chat(self, chat: int) -> int:
        """Chat endgültig löschen. War es der aktuelle, geht es mit einem neuen, leeren Chat weiter."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM messages WHERE chat = ?", (int(chat),))
            self._conn.commit()
            n = cur.rowcount
        if int(chat) == self.current_chat():
            top = self._exec("SELECT MAX(chat) AS m FROM messages")[0]["m"] or 0
            nxt = max(int(top), int(self.get("chat_seq", 0) or 0), int(chat)) + 1
            self.set("chat_seq", nxt)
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
