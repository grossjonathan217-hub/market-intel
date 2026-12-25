"""Warteliste: Interessierte tragen sich ohne Konto mit ihrer E-Mail ein (Link in der Bio).

Ablauf: eintragen → Bestätigungs-Mail (Double-Opt-in) → „Du bist dabei“ mit Platz-Nummer →
der Admin lädt die nächsten ein („Platz frei“-Mail mit Einladungscode). Austragen geht jederzeit per Link.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta

KEY = "app_waitlist"
MAX = 5000
CONFIRM_DAYS = 30  # unbestätigte und eingeladene Einträge werden danach gelöscht
USES = {"schule": "Schule", "beruf": "Beruf", "privat": "Privat"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _all(root) -> dict:
    d = root.store.get(KEY) or {}
    old = (root.now() - timedelta(days=CONFIRM_DAYS)).isoformat(timespec="seconds")
    keep = {t: e for t, e in d.items()
            if (e["confirmed"] or e["at"] >= old) and (not e["invited"] or e["invited"] >= old)}
    if len(keep) != len(d):
        root.store.set(KEY, keep)
    return keep


def _save(root, d: dict) -> None:
    root.store.set(KEY, d)


def find_email(root, email: str) -> str | None:
    email = email.strip().lower()
    return next((t for t, e in _all(root).items() if e["email"] == email), None)


def add(root, email: str, name: str = "", use: str = "") -> tuple[str | None, bool]:
    """Trägt ein. Gibt (Token, neu?) zurück; (None, False) bei ungültiger Adresse oder voller Liste.
    Steht die Adresse schon drauf, kommt ihr alter Token zurück (keine Doppelten)."""
    email = email.strip().lower()[:200]
    if not EMAIL_RE.match(email):
        return None, False
    old = find_email(root, email)
    if old:
        return old, False
    d = _all(root)
    if len(d) >= MAX:
        return None, False
    tok = secrets.token_urlsafe(18)
    d[tok] = {"email": email, "name": re.sub(r"\s+", " ", name).strip()[:40],
              "use": use if use in USES else "", "at": root.now().isoformat(timespec="seconds"),
              "confirmed": "", "invited": ""}
    _save(root, d)
    return tok, True


def link_account(root, uid: int, email: str, name: str = "", at: str = "") -> str | None:
    """Anmeldung wartet auf Freigabe → steht automatisch auf der Warteliste (gleiche Reihenfolge wie alle).
    Stand die Adresse schon drauf, bleibt der alte (frühere) Platz. Gibt den Token zurück."""
    d = _all(root)
    tok = next((t for t, e in d.items() if e.get("uid") == uid), None) or find_email(root, email or "")
    if not tok:
        if len(d) >= MAX:
            return None
        tok = secrets.token_urlsafe(18)
        d[tok] = {"email": (email or "").strip().lower()[:200], "name": re.sub(r"\s+", " ", name or "").strip()[:40],
                  "use": "", "at": at or root.now().isoformat(timespec="seconds"), "confirmed": "", "invited": ""}
    e = d[tok]
    e["uid"] = uid
    e["confirmed"] = e["confirmed"] or root.now().isoformat(timespec="seconds")
    e["invited"] = ""
    _save(root, d)
    return tok


def by_uid(root, uid: int) -> str | None:
    return next((t for t, e in _all(root).items() if e.get("uid") == uid), None)


def waiting(root) -> int:
    d = _all(root)
    return sum(1 for t in _queue(d) if d[t]["confirmed"])


def get(root, tok: str) -> dict | None:
    return _all(root).get(tok or "")


def confirm(root, tok: str) -> dict | None:
    d = _all(root)
    e = d.get(tok or "")
    if not e:
        return None
    if not e["confirmed"]:
        e["confirmed"] = root.now().isoformat(timespec="seconds")
        _save(root, d)
    return e


def remove(root, tok: str) -> bool:
    d = _all(root)
    if d.pop(tok or "", None) is None:
        return False
    _save(root, d)
    return True


def mark_invited(root, tok: str) -> None:
    d = _all(root)
    if tok in d:
        d[tok]["invited"] = root.now().isoformat(timespec="seconds")
        _save(root, d)


def _queue(d: dict) -> list[str]:
    """Reihenfolge: wer zuerst eingetragen ist, kommt zuerst dran (nur noch nicht Eingeladene)."""
    return [t for t, _ in sorted(((t, e) for t, e in d.items() if not e["invited"]), key=lambda x: x[1]["at"])]


def position(root, tok: str) -> int:
    q = _queue(_all(root))
    return q.index(tok) + 1 if tok in q else 0


def next_up(root, n: int) -> list[str]:
    """Die nächsten n Bestätigten, die noch keine Einladung haben."""
    d = _all(root)
    return [t for t in _queue(d) if d[t]["confirmed"]][:max(0, n)]


def admin_view(root) -> dict:
    d = _all(root)
    q = _queue(d)
    items = [{"id": t, "email": e["email"], "name": e["name"], "use": USES.get(e["use"], ""), "uid": e.get("uid"),
              "at": e["at"], "confirmed": bool(e["confirmed"]), "invited": e["invited"][:10],
              "pos": q.index(t) + 1 if t in q else 0}
             for t, e in sorted(d.items(), key=lambda x: x[1]["at"])]
    return {"items": items, "total": len(d), "waiting": sum(1 for t in q if d[t]["confirmed"]),
            "unconfirmed": sum(1 for e in d.values() if not e["confirmed"]),
            "invited": sum(1 for e in d.values() if e["invited"])}
