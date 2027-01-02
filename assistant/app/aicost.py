"""Echte KI-Kosten: zählt die von Google gemeldeten Tokens je Stufe und Monat (für die Admin-Ansicht).

Die Preise sind Google-Listenpreise in US-Dollar pro 1 Mio. Tokens (geschätzt, Stand Dez. 2026). Mit dem
kostenlosen Gemini-Schlüssel zahlst du tatsächlich nichts – dann zeigt die Ansicht, was es bezahlt kosten würde.
"""
from __future__ import annotations

import hashlib
import os

# (Eingabe, Ausgabe) in USD pro 1 Mio. Tokens – die erste passende Teilzeichenkette gewinnt
PRICES = [("gpt-5-mini", 0.25, 2.00), ("gpt-5", 1.25, 10.00), ("tts", 0.50, 10.0), ("image", 0.30, 30.0), ("flash-lite", 0.10, 0.40), ("pro", 2.00, 12.00),
          ("flash", 0.30, 2.50)]
USD_EUR = 0.92
CACHE_FACTOR = 0.10  # zwischengespeicherte Eingabe kostet bei OpenAI (GPT-5 mini) und Gemini rund 10 %
KEY = "ai_cost:"
TIERS = {"free": "Kostenlos", "pro": "Altes Pro-Paket", "premium": "Pro", "admin": "Admin (du)"}


def price(model: str) -> tuple[float, float]:
    m = (model or "").lower()
    for part, pin, pout in PRICES:
        if part in m:
            return pin, pout
    return PRICES[-1][1], PRICES[-1][2]


def record(store, month: str, tier: str, user: str, model: str, usage: dict | None) -> None:
    """Eine Gemini-Antwort verbuchen (usageMetadata aus der Antwort)."""
    if not usage:
        return
    tin = int(usage.get("promptTokenCount") or 0)
    cached = min(tin, int(usage.get("cachedContentTokenCount") or 0))  # zwischengespeichert: nur 10 % des Preises
    tout = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
    pin, pout = price(model)
    usd = (tin - cached) / 1e6 * pin + cached / 1e6 * pin * CACHE_FACTOR + tout / 1e6 * pout
    data = store.get(KEY + month) or {}
    row = data.setdefault(tier, {"calls": 0, "in": 0, "out": 0, "usd": 0.0, "users": []})
    row["cached"] = row.get("cached", 0) + cached
    row["calls"] += 1
    row["in"] += tin
    row["out"] += tout
    row["usd"] = round(row["usd"] + usd, 6)
    uid = hashlib.sha256(user.encode()).hexdigest()[:10]
    if uid not in row["users"]:
        row["users"].append(uid)
    per = data.setdefault("_per", {}).setdefault(os.path.basename(user.rstrip("/")) or user, {"calls": 0, "usd": 0.0})
    per["calls"] += 1
    per["usd"] = round(per["usd"] + usd, 6)
    store.set(KEY + month, data)


def per_user(store, month: str) -> dict:
    """Verbrauch je Konto-Ordner in diesem Monat: {Ordner: {"calls", "eur"}} (nur Zahlen, keine Inhalte)."""
    return {k: {"calls": v["calls"], "eur": round(v["usd"] * USD_EUR, 2)}
            for k, v in ((store.get(KEY + month) or {}).get("_per") or {}).items()}


def report(store, month: str) -> list[dict]:
    data = store.get(KEY + month) or {}
    out = []
    for tier, name in TIERS.items():
        row = data.get(tier)
        if not row:
            continue
        eur = row["usd"] * USD_EUR
        users = max(1, len(row["users"]))
        out.append({"tier": tier, "name": name, "users": len(row["users"]), "calls": row["calls"],
                    "eur": round(eur, 2), "per_user": round(eur / users, 2),
                    "per_call_ct": round(eur * 100 / row["calls"], 3) if row["calls"] else 0})
    return out
