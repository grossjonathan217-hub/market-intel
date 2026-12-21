"""Eigene Verknüpfungen.

Stufe 1 – Apple Home: Der Nutzer legt in der Kurzbefehle-App je Aktion einen Kurzbefehl an (z. B. „YPA Lernmodus“
mit „Zuhause steuern“). YPA zeigt im Chat einen Knopf, der genau diesen Kurzbefehl startet. Auf dem Server läuft
dafür kein neuer Code – so geht jedes Gerät, das in der Home-App ist (Philips Hue, IKEA, Nanoleaf …).

Stufe 3 – Wünsche: Fragt jemand nach einem Dienst, den YPA noch nicht kann, landet der Wunsch beim Admin
(„Neue Verknüpfungen“). Der Admin lässt die Verknüpfung richtig bauen und gibt sie danach pro Modul frei.
Die KI schreibt oder startet dabei NIE selbst Code.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from urllib.parse import quote

log = logging.getLogger(__name__)

KEY = "integrations"          # im Speicher des Besitzers: {key: {...}}
HOME_KEY = "home_actions"     # im Tresor des Kontos: [{"name", "shortcut"}]
WISH_KEY = "my_integration_wishes"  # im Tresor des Kontos: [key, ...]
MODULES = {"schueler": "Schüler", "beruf": "Berufstätig", "privat": "Privat", "premium": "Premium"}
STATUS = {"neu": "Neu", "in_arbeit": "Wird gebaut", "fertig": "Fertig", "abgelehnt": "Nicht möglich"}
BUILTIN = {"apple_home": {"name": "Apple Home (Kurzbefehle)", "icon": "🏠", "status": "fertig",
                          "modules": ["premium"], "can": ["Szenen und Geräte aus der Home-App starten",
                                                          "Philips Hue, IKEA, Nanoleaf, Eve …"]}}
MAX_ACTIONS = 20
# Ehrliche Zeitangaben für die Nutzer (an einer Stelle, damit Chat und App dasselbe sagen)
HOME_TIME = "sofort – du richtest es in 2–5 Minuten selbst ein"
WISH_TIME = "meist 1–3 Wochen, ohne Garantie (manches ist auch gar nicht möglich)"
HOME_RE = re.compile(r"hue|philips|ikea|tr[aå]dfri|dirigera|nanoleaf|eve\b|homekit|apple home|home-app|matter|"
                     r"licht|lampe|leuchte|steckdose|rollladen|rolladen|jalousie|thermostat|heizung|tado|"
                     r"aqara|meross|wiz\b|lifx|elgato|ventilator|klima", re.IGNORECASE)


def advice(name: str, purpose: str = "") -> dict:
    """Welcher Weg ist für dieses Gerät/diesen Dienst einfacher – und wie lange dauert er?"""
    if HOME_RE.search(f"{name} {purpose}"):
        return {"einfacher": "Apple Home", "dauer_apple_home": HOME_TIME, "dauer_wunsch": WISH_TIME,
                "sag": ("Empfiehl klar Apple Home als einfacheren und schnelleren Weg (sofort, 2–5 Minuten "
                        "Einrichtung, wenn das Gerät in der Home-App ist). Der Wunsch ans Team dauert meist "
                        "1–3 Wochen ohne Garantie.")}
    return {"einfacher": "Wunsch ans Team", "dauer_wunsch": WISH_TIME,
            "sag": ("Sag ehrlich: Das geht nur über den Wunsch ans YPA-Team und dauert meist 1–3 Wochen, ohne "
                    "Garantie. Sobald es fertig ist, erscheint es in der Einrichtung und YPA schickt eine Nachricht im Chat.")}
MARK_RE = re.compile(r"\[\[home:([^\]|]{1,60})\|([^\]]{1,60})\]\]")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9äöüß]+", "_", (name or "").lower()).strip("_")
    return s[:40] or "unbenannt"


def _acct(svc) -> str:
    return hashlib.sha256(str(svc.settings.data_dir).encode()).hexdigest()[:10]


def all_items(root) -> dict:
    data = dict(root.store.get(KEY) or {})
    for k, b in BUILTIN.items():
        item = {"builtin": True, "accounts": [], "purpose": [], "seen": True, **b}
        item.update({x: v for x, v in data.get(k, {}).items() if x in ("modules", "accounts", "last", "first")})
        data[k] = item
    return data


def module_of(root, svc) -> str | None:
    """Modul des Kontos für die Freigabe: Premium (aktiv) geht vor, sonst die gewählte Nutzung."""
    from .tenants import is_premium, usage
    if not getattr(svc, "guest", False):
        return "admin"
    if root is not None and is_premium(root, svc):
        return "premium"
    return usage(svc)


def allowed(root, svc, key: str) -> bool:
    """Darf dieses Konto die Verknüpfung nutzen? Admin immer; sonst nur in freigegebenen Modulen."""
    mod = module_of(root, svc)
    if mod == "admin":
        return True
    item = all_items(root).get(key) if root is not None else BUILTIN.get(key)
    return bool(item) and item.get("status") == "fertig" and mod in (item.get("modules") or [])


LIGHT_RE = re.compile(r"licht|lampe|leucht|light|hell|dimm|dunkel|gute nacht|nachtlicht|\bled|hue|nanoleaf|stimmung",
                      re.I)
SCHEDULE_PREMIUM = "Zeitpläne für Apple Home (z. B. jeden Abend Licht an) gibt es mit Premium."
LIGHT_ONLY = ("Kostenlos geht Apple Home nur für Licht (z. B. „Licht aus“, „Lampe an“, „Gute Nacht“). Alle anderen "
              "Geräte aus der Home-App gibt es mit Pro, Zeitpläne mit Premium.")


def home_level(root, svc) -> str | None:
    """Apple Home: "licht" (kostenlos: nur Licht an/aus), "geraete" (Pro: alle Geräte, ohne Zeitplan),
    "voll" (Premium und Admin: alles, auch Zeitpläne) oder None."""
    from .tenants import is_premium, tier
    if not getattr(svc, "guest", False) or root is None:
        return "voll" if allowed(root, svc, "apple_home") else None
    item = all_items(root).get("apple_home") or {}
    if item.get("status") != "fertig" or not item.get("modules"):  # im Admin ganz ausgeschaltet
        return None
    if is_premium(root, svc):
        return "voll"
    return "geraete" if tier(root, svc) == "pro" else "licht"


def is_light(name: str, shortcut: str | None = None) -> bool:
    return bool(LIGHT_RE.search(f"{name or ''} {shortcut or ''}"))


def can_wish(root, svc) -> bool:
    return module_of(root, svc) in ("admin", "premium")


def wish(root, svc, name: str, purpose: str = "") -> dict:
    """Wunsch für eine neue Verknüpfung (Premium und Admin). Neue Wünsche melden sich beim Admin."""
    name = (name or "").strip()[:60]
    if not name:
        return {"error": "Welchen Dienst oder welches Gerät möchtest du verknüpfen?"}
    if not can_wish(root, svc):
        return {"error": "Eigene Verknüpfungen gibt es mit Premium. Sag das freundlich und nenne Premium als Weg."}
    key = slug(name)
    data = root.store.get(KEY) or {}
    now = root.now().isoformat()
    new = key not in data and key not in BUILTIN
    item = data.setdefault(key, {"name": name, "icon": "🔗", "status": "neu", "modules": [], "accounts": [],
                                 "purpose": [], "first": now, "seen": False})
    acct = _acct(svc)
    if acct not in item["accounts"]:
        item["accounts"].append(acct)
        item["seen"] = False if item.get("status") == "neu" else item.get("seen", True)
    p = (purpose or "").strip()[:140]
    if p and p not in item["purpose"]:
        item["purpose"] = (item["purpose"] + [p])[-5:]
    item["last"] = now
    root.store.set(KEY, data)
    mine = svc.store.get(WISH_KEY) or []
    if key not in mine:
        svc.store.set(WISH_KEY, mine + [key])
    if new:
        _tell_admin(root, f"🔗 Neue Verknüpfung gewünscht: *{name}* – in der App unter Administrator → "
                          "Neue Verknüpfungen.")
    status = item.get("status", "neu")
    return {"ok": True, "verknuepfung": item["name"], "status": STATUS.get(status, status),
            **advice(name, p),
            "hinweis": ("Sag: Der Wunsch ist beim YPA-Team angekommen; sobald die Verknüpfung fertig ist, "
                        "bekommst du eine Nachricht im Chat und findest sie in der Einrichtung.")}


def _tell_admin(root, text: str) -> None:
    try:
        from .webapp import push_all
        inner = getattr(root.wa, "_inner", root.wa)
        loop = asyncio.get_running_loop()
        loop.create_task(inner.send(text))
        loop.create_task(push_all(root, text.replace("*", ""), "Neue Verknüpfung", "/app/#admin"))
    except Exception:  # Meldung ist nett, aber nicht wichtig
        log.exception("Admin-Hinweis zu neuer Verknüpfung")


def my_wishes(root, svc) -> list[dict]:
    data = all_items(root)
    out = []
    for k in svc.store.get(WISH_KEY) or []:
        it = data.get(k)
        if it:
            ready = it.get("status") == "fertig" and allowed(root, svc, k)
            out.append({"key": k, "name": it["name"], "icon": it.get("icon", "🔗"),
                        "status": "bereit" if ready else it.get("status", "neu")})
    return out


NOTIFIED_KEY = "integrations_notified"  # im Tresor des Kontos: schon gemeldete fertige Wünsche
READY_TEXT = ("🔗 Gute Nachricht: Deine gewünschte Verknüpfung *{name}* ist fertig! "
              "Du findest sie unter Einrichtung → Meine Verknüpfungen.")


async def notify_ready(root, tenants, key: str) -> int:
    """Sagt jedem Konto, das sich diese Verknüpfung gewünscht hat, einmal Bescheid, sobald sie fertig UND für
    sein Modul freigegeben ist (Chat-Nachricht mit Push). Gibt die Zahl der benachrichtigten Konten zurück."""
    item = all_items(root).get(key)
    if not item or item.get("status") != "fertig" or not tenants:
        return 0
    n = 0
    for folder in tenants.guest_folders():
        try:
            gsvc, _ = tenants.open(folder)
            if key not in (gsvc.store.get(WISH_KEY) or []):
                continue
            done = gsvc.store.get(NOTIFIED_KEY) or []
            if key in done or not allowed(root, gsvc, key):
                continue
            gsvc.store.set(NOTIFIED_KEY, done + [key])
            await gsvc.wa.send(READY_TEXT.format(name=item["name"]))
            n += 1
        except Exception:  # Ein kaputtes Konto soll die anderen nicht aufhalten
            log.exception("Fertig-Meldung für eine Verknüpfung fehlgeschlagen")
    return n


def admin_list(root) -> dict:
    data = all_items(root)
    items = []
    for k, it in data.items():
        items.append({"key": k, "name": it["name"], "icon": it.get("icon", "🔗"), "status": it.get("status", "neu"),
                      "accounts": len(it.get("accounts") or []), "purpose": it.get("purpose") or [],
                      "modules": it.get("modules") or [], "builtin": bool(it.get("builtin")),
                      "first": it.get("first"), "last": it.get("last"), "new": not it.get("seen", True),
                      "can": it.get("can") or []})
    items.sort(key=lambda x: (not x["new"], x["status"] != "neu", -x["accounts"], x["name"].lower()))
    return {"items": items, "new": sum(1 for i in items if i["new"]), "modules": MODULES, "status": STATUS}


def admin_update(root, key: str, status: str | None = None, modules: list[str] | None = None,
                 seen: bool | None = None) -> dict:
    data = root.store.get(KEY) or {}
    if key not in data and key not in BUILTIN:
        return {"error": "Unbekannte Verknüpfung"}
    item = data.setdefault(key, {})
    if status is not None:
        if key in BUILTIN:
            return {"error": "Eingebaute Verknüpfung – nur die Freigabe ist änderbar."}
        if status not in STATUS:
            return {"error": "Unbekannter Status"}
        item["status"] = status
    if modules is not None:
        item["modules"] = [m for m in modules if m in MODULES]
    if seen is not None:
        item["seen"] = bool(seen)
    root.store.set(KEY, data)
    return {"ok": True}


# --- Stufe 1: Apple Home über Kurzbefehle -----------------------------------------------------------------------
def home_actions(svc) -> list[dict]:
    return list(svc.store.get(HOME_KEY) or [])


def add_home_action(svc, name: str, shortcut: str | None = None) -> dict:
    name = (name or "").strip()[:40]
    if not name:
        return {"error": "Wie soll die Aktion heißen? (z. B. Lernmodus, Licht aus)"}
    shortcut = (shortcut or f"YPA {name}").strip()[:60]
    old = next((a for a in home_actions(svc) if a["name"].lower() == name.lower()), {})
    acts = [a for a in home_actions(svc) if a["name"].lower() != name.lower()]
    if len(acts) >= MAX_ACTIONS:
        return {"error": f"Höchstens {MAX_ACTIONS} Apple-Home-Aktionen."}
    acts.append({"name": name, "shortcut": shortcut, **({"plan": old["plan"]} if old.get("plan") else {})})
    svc.store.set(HOME_KEY, acts)
    return {"ok": True, "aktion": name, "kurzbefehl": shortcut,
            "anleitung": ["Kurzbefehle-App → + → Aktion „Zuhause steuern“ → Szene/Gerät wählen.",
                          f"Den Kurzbefehl genau „{shortcut}“ nennen.",
                          "In YPA einmal auf ▶ tippen und testen."]}


def remove_home_action(svc, name: str) -> dict:
    acts = home_actions(svc)
    rest = [a for a in acts if a["name"].lower() != (name or "").strip().lower()]
    if len(rest) == len(acts):
        return {"error": f"Die Aktion „{name}“ gibt es nicht."}
    svc.store.set(HOME_KEY, rest)
    return {"ok": True}


DAYS = {"taeglich": "Täglich", "werktags": "Mo–Fr", "wochenende": "Sa + So"}


def schedule_steps(a: dict, at: str, days: str) -> list[str]:
    when = {"taeglich": "Täglich", "werktags": "Wöchentlich → Mo, Di, Mi, Do, Fr",
            "wochenende": "Wöchentlich → Sa, So"}.get(days, "Täglich")
    return ["Kurzbefehle-App öffnen → unten „Automation“ → „+“ (bzw. „Neue Automation“).",
            f"„Tageszeit“ wählen → {at} Uhr → Wiederholen: {when}.",
            "„Sofort ausführen“ wählen (sonst fragt das iPhone jedes Mal nach) → Weiter.",
            f"Aktion „Kurzbefehl ausführen“ → „{a['shortcut']}“ auswählen → Fertig.",
            "Ab jetzt startet dein iPhone die Szene von selbst – YPA muss dafür nicht offen sein."]


def schedule_home_action(svc, name: str, at: str, days: str = "taeglich") -> dict:
    """Zeitplan für eine Apple-Home-Aktion merken und die Anleitung für die iPhone-Automation liefern."""
    a = find_action(svc, name)
    if not a:
        return {"error": f"Die Apple-Home-Aktion „{name}“ gibt es noch nicht.",
                "hinweis": "Erst mit add_home_action anlegen."}
    try:
        h, m = (int(x) for x in str(at).replace(".", ":").split(":")[:2])
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError
    except ValueError:
        return {"error": "Um wie viel Uhr? (z. B. 16:00)"}
    at = f"{h:02d}:{m:02d}"
    days = days if days in DAYS else "taeglich"
    acts = home_actions(svc)
    for x in acts:
        if x["name"] == a["name"]:
            x["plan"] = {"at": at, "days": days}
    svc.store.set(HOME_KEY, acts)
    return {"ok": True, "aktion": a["name"], "zeit": at, "tage": DAYS[days], "anleitung": schedule_steps(a, at, days),
            "hinweis": ("Erkläre die Schritte kurz. Ehrlich sagen: Den Zeitplan führt das iPhone selbst aus "
                        "(Automation in der Kurzbefehle-App) – einmal 1–2 Minuten einrichten, danach läuft es von "
                        "allein. Er ist auch unter Einrichtung → Meine Verknüpfungen → ⏰ zu finden.")}


def unschedule_home_action(svc, name: str) -> dict:
    acts = home_actions(svc)
    for x in acts:
        if x["name"].lower() == (name or "").strip().lower():
            x.pop("plan", None)
    svc.store.set(HOME_KEY, acts)
    return {"ok": True, "hinweis": "Die Automation in der Kurzbefehle-App muss man dort selbst löschen."}


def find_action(svc, name: str) -> dict | None:
    n = (name or "").strip().lower()
    acts = home_actions(svc)
    for a in acts:
        if a["name"].lower() == n:
            return a
    for a in acts:  # „lern“ findet „Lernmodus“
        if n and (n in a["name"].lower() or a["name"].lower() in n):
            return a
    return None


def shortcut_url(shortcut: str) -> str:
    return "shortcuts://run-shortcut?name=" + quote(shortcut, safe="")
