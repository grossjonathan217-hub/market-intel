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
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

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
    def add_message(self, role: str, text: str) -> None:
        self._insert("INSERT INTO messages(ts, role, text) VALUES(?, ?, ?)", (_now(), role, text))

    def history(self, limit: int = 20) -> list[dict]:
        rows = self._exec("SELECT role, text FROM messages ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in reversed(rows)]

    # --- To-dos -----------------------------------------------------------
    def add_todo(self, text: str, due: str | None = None) -> int:
        return self._insert("INSERT INTO todos(text, due, created) VALUES(?, ?, ?)", (text, due, _now()))

    def open_todos(self) -> list[dict]:
        rows = self._exec(
            "SELECT id, text, due FROM todos WHERE done = 0 ORDER BY due IS NULL, due, id"
        )
        return [dict(r) for r in rows]

    def complete_todo(self, todo_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("UPDATE todos SET done = 1 WHERE id = ? AND done = 0", (todo_id,))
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

    def memories(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT id, text FROM memories ORDER BY id")]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount == 1
