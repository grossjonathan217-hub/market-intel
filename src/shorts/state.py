"""Zustand: bereits erstellte Themen (keine Wiederholungen), Tageszähler, Upload-Protokoll."""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = {"history": [], "days": {}, "uploads": [], "tokens": {}}


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    return {**json.loads(json.dumps(DEFAULT)), **data}


def save(path: Path, st: dict) -> None:
    st["history"] = st["history"][-300:]
    st["uploads"] = st["uploads"][-500:]
    st["days"] = dict(sorted(st["days"].items())[-14:])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)
