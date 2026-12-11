"""Persistenter Zustand (Duplikatkontrolle, Cooldowns, Quellen-Gesundheit) als JSON-Datei."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEEP_DAYS = 7


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def path() -> Path:
    return Path(os.environ.get("STATE_FILE", "state/state.json"))


def load() -> dict:
    p = path()
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if isinstance(st, dict) and st.get("version") == 1:
                return st
        except json.JSONDecodeError:
            pass
    return {"version": 1, "initialized": False, "created": now_iso(), "seen": {}, "seen_titles": {},
            "stories": [], "opp_cooldown": {}, "last_market_run": None, "health": {},
            "crypto_movers": {}, "llm_usage": {}, "runs": 0}


def prune(st: dict) -> None:
    cut = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    for k in ("seen", "seen_titles", "crypto_movers"):
        st[k] = {u: t for u, t in st[k].items() if parse(t) > cut}
    st["stories"] = [s for s in st["stories"] if parse(s["ts"]) > cut]
    st["opp_cooldown"] = {k: v for k, v in st["opp_cooldown"].items() if parse(v["ts"]) > cut}
    st["opp_log"] = [x for x in st.get("opp_log", []) if parse(x["ts"]) > cut]
    st["briefings_sent"] = {k: v for k, v in st.get("briefings_sent", {}).items() if parse(v) > cut}


def save(st: dict) -> None:
    prune(st)
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    tmp.replace(p)
