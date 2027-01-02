"""Unterstützung für den Entwickler: Kasten auf „Heute“ und Unterstützer-Seite.

Wer unterstützen möchte, bestätigt vorher, dass die Zahlung freiwillig und ohne Gegenleistung ist
(kein Vertrag, keine Anteile oder Rechte an YPA). Ob jemand auf der Unterstützer-Seite erscheint,
entscheidet die Person selbst – Standard ist „privat“. Beträge werden nie einzeln gezeigt.
Sichtbar wird ein Eintrag erst, wenn der Admin den Eingang bestätigt hat.
"""
from __future__ import annotations

import hashlib
import secrets

CFG_KEY = "donate_config"
LIST_KEY = "donate_supporters"
CONSENT_VERSION = "2026-12-12.1"
CONSENT_TEXT = ("Meine Unterstützung ist freiwillig und ohne Gegenleistung. Ich schließe damit keinen Vertrag ab "
                "und bekomme keine Anteile oder Rechte an YPA.")
DEFAULTS = {
    "enabled": True,
    "url": "",
    "about": "Hinter YPA steckt kein Konzern, sondern ich – 17 Jahre alt, mit einer großen Idee und ganz viel Leidenschaft.",
    "goal": "Gemeinsam zum größeren Server: mehr Tempo und mehr Möglichkeiten für alle.",
    "story": ("Hi! 👋 Ich bin 17 und entwickle YPA ganz allein – in meiner Freizeit, ohne Firma und ohne Investoren dahinter.\n\n"
              "Meine Idee: ein Assistent, der den Alltag wirklich leichter macht – für Schule, Beruf und Familie.\n\n"
              "Bald erzähle ich hier ausführlicher, wie alles angefangen hat. Danke, dass du dabei bist! 💙"),
    "goal_eur": 0,
    "raised_eur": 0,
}
STATUS = {"offen": "wartet auf Eingang", "ok": "eingegangen", "nein": "nicht eingegangen"}


def acct_of(svc) -> str:
    return hashlib.sha256(str(svc.settings.data_dir).encode()).hexdigest()[:10]


def config(root) -> dict:
    return {**DEFAULTS, **(root.store.get(CFG_KEY) or {})}


def _money(v) -> float:
    try:
        return max(0.0, round(float(str(v).replace(",", ".")), 2))
    except (TypeError, ValueError):
        return 0.0


def set_config(root, data: dict) -> dict:
    cfg = config(root)
    if "enabled" in data:
        cfg["enabled"] = bool(data["enabled"])
    url = data.get("url")
    if url is not None:
        url = str(url).strip()[:300]
        if url and not url.startswith("https://"):
            return {"error": "Der Link muss mit https:// anfangen."}
        cfg["url"] = url
    for k, n in (("about", 220), ("goal", 160), ("story", 4000)):
        if data.get(k) is not None:
            cfg[k] = str(data[k]).strip()[:n] or DEFAULTS[k]
    for k in ("goal_eur", "raised_eur"):
        if data.get(k) is not None:
            cfg[k] = _money(data[k])
    root.store.set(CFG_KEY, cfg)
    return {"ok": True, "config": cfg}


def _items(root) -> list[dict]:
    return list(root.store.get(LIST_KEY) or [])


def percent(cfg: dict) -> int | None:
    if not cfg.get("goal_eur"):
        return None
    return max(0, min(100, round(cfg.get("raised_eur", 0) / cfg["goal_eur"] * 100)))


def public_view(root) -> dict:
    """Was alle sehen: nur bestätigte Unterstützer, Name nur wenn gewünscht, nie Beträge."""
    cfg = config(root)
    ok = [x for x in _items(root) if x.get("status") == "ok"]
    ok.sort(key=lambda x: x.get("confirmed") or x.get("created") or "", reverse=True)
    sup = [{"name": x["name"] if x.get("public") and x.get("name") else None,
            "greet": x.get("greet") if x.get("public") else "",
            "date": (x.get("confirmed") or x.get("created") or "")[:10]} for x in ok]
    return {"enabled": cfg["enabled"], "ready": bool(cfg["url"]), "url": cfg["url"] if cfg["enabled"] else "",
            "about": cfg["about"], "goal": cfg["goal"],
            "story": cfg["story"], "percent": percent(cfg), "count": len(sup), "supporters": sup[:200], "consent": CONSENT_TEXT}


def start(root, svc, consent: bool, public: bool, name: str = "", greet: str = "", acct: str | None = None) -> dict:
    """Bestätigung vor dem Weiterleiten. Ohne Zustimmung geht es nicht weiter."""
    cfg = config(root)
    if not cfg["enabled"]:
        return {"error": "Die Unterstützung ist gerade ausgeschaltet."}
    if not consent:
        return {"error": "Bitte bestätige zuerst den Hinweis."}
    if not cfg["url"]:
        return {"ok": True, "url": None,
                "message": "Danke, dass du helfen möchtest! 💙 Der Weg zum Unterstützen wird gerade eingerichtet – schau bald nochmal vorbei."}
    name = (name or "").strip()[:30] if public else ""
    if public and not name:
        return {"error": "Welcher Name soll auf der Unterstützer-Seite stehen?"}
    items = _items(root)
    acct = acct or acct_of(svc)
    # Offene Einträge desselben Kontos ersetzen statt sammeln
    items = [x for x in items if not (x.get("acct") == acct and x.get("status") == "offen")]
    items.append({"id": secrets.token_hex(4), "acct": acct, "public": bool(public), "name": name,
                  "greet": (greet or "").strip()[:80] if public else "", "status": "offen",
                  "created": root.now().isoformat(), "consent": CONSENT_VERSION})
    root.store.set(LIST_KEY, items[-1000:])
    return {"ok": True, "url": cfg["url"]}


def admin_view(root) -> dict:
    items = sorted(_items(root), key=lambda x: x.get("created") or "", reverse=True)
    return {"config": config(root), "percent": percent(config(root)), "status": STATUS,
            "items": [{k: v for k, v in x.items() if k != "acct"} for x in items],
            "open": sum(1 for x in items if x.get("status") == "offen")}


def admin_add(root, name: str, greet: str, public: bool) -> dict:
    """Unterstützung, die auf anderem Weg kam, von Hand eintragen."""
    name = (name or "").strip()[:30]
    if public and not name:
        return {"error": "Bitte einen Namen eintragen oder „privat“ wählen."}
    items = _items(root)
    now = root.now().isoformat()
    items.append({"id": secrets.token_hex(4), "acct": "", "public": bool(public), "name": name if public else "",
                  "greet": (greet or "").strip()[:80] if public else "", "status": "ok",
                  "created": now, "confirmed": now, "consent": "admin"})
    root.store.set(LIST_KEY, items[-1000:])
    return {"ok": True}


def admin_set(root, item_id: str, status: str | None = None, delete: bool = False,
              public: bool | None = None) -> dict:
    items = _items(root)
    it = next((x for x in items if x.get("id") == item_id), None)
    if not it:
        return {"error": "Eintrag nicht gefunden."}
    if delete:
        items.remove(it)
    else:
        if status:
            if status not in STATUS:
                return {"error": "Unbekannter Status."}
            it["status"] = status
            if status == "ok":
                it["confirmed"] = root.now().isoformat()
        if public is False:  # Admin darf nur auf privat stellen, nie gegen den Wunsch öffentlich machen
            it["public"], it["name"], it["greet"] = False, "", ""
    root.store.set(LIST_KEY, items)
    return {"ok": True}
