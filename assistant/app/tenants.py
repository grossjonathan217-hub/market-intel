"""Mehrere Nutzer, strikt getrennt: jeder Nutzer bekommt einen eigenen „Tresor“.

Aufbau
- Konten (Name, E-Mail, Passwort-Hash, Geräte) liegen in der Datenbank des Besitzers (Tabellen app_users,
  app_sessions). Dort stehen KEINE Inhalte anderer Nutzer.
- Jeder weitere Nutzer hat einen eigenen Ordner data/users/<zufällige ID>/ mit eigener SQLite-Datenbank, eigenen
  Dateien und eigenem Profilbild. Chat, Erinnerungen, To-dos, Gedächtnis … liegen nur dort.
- Pro Anfrage wird anhand der Anmeldung genau EIN Tresor geöffnet. Es gibt keine Abfrage, die über mehrere
  Tresore geht – Daten können also technisch nicht zwischen Nutzern „durchrutschen“.
- Weitere Nutzer bekommen keinen Zugriff auf die Dienste des Besitzers (Telegram, Gmail, iCloud, Untis, Licht,
  Kurzbefehl-Links). Funktionen, die solche Dienste brauchen oder Code auf dem Server ausführen, sind für sie aus.
- Eigene Funktionen kann jeder Nutzer selbst freischalten (Einrichtung in der App): Wecker, Bildschirmzeit
  (mit eigenem, geheimen Kurzbefehl-Link), Wetter, eigener Kalender, eigene E-Mails, eigener Stundenplan.
  Zugangsdaten dazu liegen verschlüsselt NUR im eigenen Tresor.
- Konto löschen entfernt den ganzen Ordner (Recht auf Löschung), Export liefert alle eigenen Daten.
"""
from __future__ import annotations

import base64
import dataclasses
import logging
import os
import re
import secrets
import shutil
import time
from collections import OrderedDict

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .db import Store
from .integrations.gmail import Gmail
from .integrations.govee import Govee
from .integrations.icloud_calendar import ICloudCalendar
from .integrations.local_calendar import LocalCalendar
from .integrations.untis import Untis
from .integrations.weather import Weather
from .services import Services

log = logging.getLogger(__name__)

FOLDER_RE = re.compile(r"^[a-f0-9]{24}$")
MAX_LOADED = 60             # so viele Tresore bleiben gleichzeitig geöffnet
GUEST_DAILY_MESSAGES = 150  # Schutz vor Überlastung/Kosten: KI-Nachrichten pro Gastkonto und Tag
SOFT_DAILY_MESSAGES = 30    # kostenlose Stufe: so viele ausführliche Antworten am Tag, danach Kurzmodus
# Alltagsfunktionen zählen nicht zum Tageslimit (wenn eine Antwort nur diese Werkzeuge nutzt)
FREE_TOOLS = {"add_todo", "complete_todo", "snooze_todo", "list_todos", "add_reminder", "delete_reminder",
              "list_reminders", "set_alarm", "alarm_off", "list_alarms", "set_alarm_preferences", "add_list_item",
              "remove_list_item", "get_list", "lists_overview", "add_recipe_to_list", "add_note", "search_notes", "delete_note", "add_homework",
              "get_homework", "add_countdown", "list_countdowns", "delete_countdown", "add_habit", "log_habit",
              "add_calendar_event", "update_calendar_event", "delete_calendar_event", "get_calendar_events",
              "calendar_screenshot", "calendar_import"}

# Funktionen, die Dienste/Geheimnisse des Besitzers bräuchten oder auf dem Server Code ausführen
GUEST_DENY = {
    "get_calendar_events", "delete_calendar_event", "update_calendar_event", "add_calendar_event", "find_free_time",
    "calendar_screenshot", "calendar_import", "get_emails", "read_email", "draft_email", "find_connections", "plan_departure", "plan_wakeup",
    "list_lights", "control_lights", "light_scene", "set_wake_light", "start_focus_timer", "stop_focus_timer",
    "get_timetable", "add_homework", "get_homework", "kitchen_duty_answer", "kitchen_settings",
    "suggest_improvements", "decide_improvement", "list_improvements", "switch_off_improvement", "system_status",
    "run_python", "set_ai_model", "start_call", "add_ai_routine", "list_ai_routines", "delete_ai_routine",
    "start_background_task", "background_tasks_status", "watch_webpage", "list_watches", "delete_watch",
    "create_webpage", "list_webpages", "get_briefing", "set_screen_limit", "remove_screen_limit", "get_screen_time",
    "set_alarm", "alarm_off", "list_alarms", "set_alarm_preferences", "add_watch", "list_watchlist", "remove_watch",
    "get_market_report", "get_weather",
}

# Funktionen, die ein Nutzer selbst freischalten kann (Einrichtung → „Funktionen freischalten“)
FEATURES: dict[str, dict] = {
    "wecker": {"name": "Wecker", "tools": {"set_alarm", "alarm_off", "list_alarms", "set_alarm_preferences",
                                           "plan_wakeup"}},
    "screen": {"name": "Bildschirmzeit", "tools": {"set_screen_limit", "remove_screen_limit", "get_screen_time"}},
    "wetter": {"name": "Wohnort (Wetter & Bahn)", "tools": {"get_weather"}},
    "kalender": {"name": "Kalender", "tools": {"get_calendar_events", "delete_calendar_event", "update_calendar_event",
                                               "add_calendar_event", "find_free_time", "calendar_screenshot",
                                               "calendar_import"}},
    "email": {"name": "E-Mails", "tools": {"get_emails", "read_email", "draft_email"}},
    "stundenplan": {"name": "Stundenplan", "tools": {"get_timetable", "add_homework", "get_homework"}},
}
# Nutzung des Assistenten: wird nach der Registrierung einmal gewählt und ist danach fest mit dem Konto verknüpft.
# "hide": Funktionen, die es in dieser Variante nicht gibt.
USAGES = {
    "schueler": {"name": "Schüler", "hide": set()},
    "beruf": {"name": "Berufstätig", "hide": {"stundenplan"}},
    "privat": {"name": "Privatperson", "hide": {"stundenplan"}},
    "premium": {"name": "Pro", "hide": set()},
}
USAGE_KEY = "usage"

# Premium: alle Funktionen, kein Tageslimit. Kostenpflichtig – der Admin schaltet nach der
# Zahlung frei (je Monat). Gespeichert im Speicher des Besitzers (nicht im Tresor), damit Nutzer es nicht
# selbst setzen können.
PREMIUM_KEY = "premium_accounts"
PREMIUM_PRICE = {"monthly": 20}
PRO_PRICE = {"monthly": 10}
# Pro-Erweiterungen der drei kostenlosen Module: kein Tageslimit, volle KI, Vorrang im Support (nach Premium)
# und je drei Extras, die zum Modul passen. Premium enthält alle Extras.
PRO_EXTRAS: dict[str, dict] = {
    "routinen": {"name": "Eigene KI-Routinen", "tools": {"add_ai_routine", "list_ai_routines", "delete_ai_routine"}},
    "hintergrund": {"name": "Gründliche Aufträge im Hintergrund", "tools": {"start_background_task",
                                                                           "background_tasks_status"}},
    "beobachten": {"name": "Webseiten & Preise beobachten", "tools": {"watch_webpage", "list_watches", "delete_watch"}},
    "morgenbrief": {"name": "Persönlicher Morgenbrief", "tools": {"get_briefing"}},
    # Seit v2.31: Premium-Funktionen, die ins Pro-Paket des passenden Moduls gehören (fast ohne KI-Kosten)
    "tagesplan": {"name": "Tagesplan", "tools": {"plan_my_day"}},
    "ziele": {"name": "Ziele rückwärts planen", "tools": {"plan_backwards"}},
    "schulweg": {"name": "Schulweg-Wächter", "tools": set()},
    "abos": {"name": "Abos & Fristen", "tools": {"add_contract", "add_deadline", "list_contracts", "close_contract"}},
    "listen": {"name": "Gemeinsame Listen", "tools": set()},
    "monatsbericht": {"name": "Monatsbericht", "tools": set()},
    "geraete": {"name": "Alle Geräte aus der Home-App", "tools": set()},
}
PRO_PLANS = {
    "schueler": {"name": "Pro", "extras": ["routinen", "hintergrund", "morgenbrief", "tagesplan", "ziele",
                                                  "schulweg", "listen", "monatsbericht", "geraete"]},
    "beruf": {"name": "Pro", "extras": ["morgenbrief", "hintergrund", "beobachten", "tagesplan", "abos",
                                                    "listen", "monatsbericht", "geraete"]},
    "privat": {"name": "Pro", "extras": ["routinen", "beobachten", "morgenbrief", "abos", "listen",
                                                "monatsbericht", "geraete"]},
}
# Familien-Abos: Premium für mehrere Konten. Das Hauptkonto bezahlt und verschickt Einladungslinks; jeder Link gilt
# genau für EINE Anmeldung. Mitglieder haben Premium, solange das Familien-Abo des Hauptkontos läuft.
FAMILY_PLANS = {"familie": {"name": "Familie", "slots": 4, "price": "40.00"},
                "familie_plus": {"name": "Familie Plus", "slots": 6, "price": "50.00"}}
FAMILY_KEY = "family_members"       # {Ordner des Mitglieds: Ordner des Hauptkontos}
FAMILY_INV_KEY = "family_invites"   # {Code: {"head", "created", "note", "used_by", "used_name", "used_at"}}
TRIAL_DAYS = 7
TRIAL_USED_KEY = "premium_trials_used"  # E-Mail-Hashes: Test nur einmal pro E-Mail-Adresse
_ROOT = None  # Besitzer-Services (gesetzt von Tenants), für Premium-Abfragen aus einem Gast-Tresor


def usage(svc) -> str | None:
    u = svc.store.get(USAGE_KEY)
    return u if u in USAGES else None


def folder_of_svc(svc) -> str:
    return os.path.basename(os.path.normpath(svc.settings.data_dir)) if getattr(svc, "guest", False) else ""


def plan_of(e: dict) -> str:
    return "pro" if e.get("plan") == "pro" else "premium"


def sub_active(root, folder: str) -> bool:
    """Läuft ein bezahltes Paket (Premium oder Pro) oder der Premium-Test?"""
    until = (root.store.get(PREMIUM_KEY) or {}).get(folder or "", {}).get("until")
    return bool(until) and until >= root.now().date().isoformat()


def premium_info(root, folder: str) -> dict:
    """Premium (nicht Pro): {"active": bool, "until": "JJJJ-MM-TT"|None, "requested": ISO|None, …}.
    Mitglieder eines Familien-Abos bekommen Premium vom Hauptkonto (ohne dessen Abo-Daten)."""
    own = _own_premium_info(root, folder)
    if own["active"] or not folder:
        return own
    head = family_head(root, folder)
    if head:
        h = _own_premium_info(root, head)
        if h["active"] and h.get("family"):
            return {**own, "active": True, "until": h["until"], "since": None, "trial": False, "free": False,
                    "free_id": None, "requested": None, "family_member": True, "family": h["family"]}
    return own


def _own_premium_info(root, folder: str) -> dict:
    e = (root.store.get(PREMIUM_KEY) or {}).get(folder or "", {})
    pro = plan_of(e) == "pro"
    until = None if pro else e.get("until")
    active = bool(until) and until >= root.now().date().isoformat()
    return {"active": active, "until": until, "requested": e.get("requested"), "since": None if pro else e.get("since"),
            "trial": bool(e.get("trial")) and active, "trial_used": bool(e.get("trial_used")),
            "free": bool(e.get("free_upgrade")) and active and not pro,
            "free_id": e.get("free_id") if e.get("free_upgrade") and active and not pro else None,
            "family": e.get("plan") if e.get("plan") in FAMILY_PLANS and active else None}


# --- Familien-Abo ---------------------------------------------------------------------------------------------
def family_head(root, folder: str) -> str | None:
    return (root.store.get(FAMILY_KEY) or {}).get(folder or "")


def family_members(root, head: str) -> list[str]:
    return [m for m, h in (root.store.get(FAMILY_KEY) or {}).items() if h == head]


def family_plan(root, head: str) -> str | None:
    """Familien-Paket des Hauptkontos, wenn es gerade läuft."""
    return _own_premium_info(root, head).get("family")


def family_invites(root, head: str) -> list[dict]:
    return [{"code": c, **v} for c, v in (root.store.get(FAMILY_INV_KEY) or {}).items() if v.get("head") == head]


def family_free_slots(root, head: str) -> int:
    plan = family_plan(root, head)
    if not plan:
        return 0
    open_inv = [i for i in family_invites(root, head) if not i.get("used_by")]
    return FAMILY_PLANS[plan]["slots"] - 1 - len(family_members(root, head)) - len(open_inv)


def family_new_invite(root, head: str, note: str = "") -> dict:
    import secrets as _s
    if family_head(root, head):
        raise ValueError("Du bist selbst Mitglied einer Familie – einladen kann nur das Hauptkonto.")
    if not family_plan(root, head):
        raise ValueError("Einladen geht mit einem Familien-Abo.")
    if family_free_slots(root, head) <= 0:
        raise ValueError("Alle Plätze sind vergeben. Lösche einen offenen Link oder entferne ein Mitglied – "
                         "oder wechsle zu Familie Plus (bis zu 6 Konten).")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "F" + "".join(_s.choice(alphabet) for _ in range(3)) + "-" + "".join(_s.choice(alphabet) for _ in range(4))
    inv = root.store.get(FAMILY_INV_KEY) or {}
    inv[code] = {"head": head, "created": root.now().isoformat(timespec="minutes"), "note": (note or "").strip()[:40]}
    root.store.set(FAMILY_INV_KEY, inv)
    return {"code": code, **inv[code]}


def family_norm(code: str) -> str:
    import re as _re
    c = _re.sub(r"[^A-Z0-9]", "", (code or "").upper())
    return f"{c[:4]}-{c[4:8]}" if len(c) == 8 else c


def family_invite_valid(root, code: str) -> dict | None:
    """Ein Familien-Link gilt, bis er für EINE Anmeldung benutzt wurde (und solange das Familien-Abo läuft)."""
    e = (root.store.get(FAMILY_INV_KEY) or {}).get(family_norm(code))
    if not e or e.get("used_by") or not family_plan(root, e["head"]):
        return None
    return e


def family_join(root, code: str, folder: str, uid: int, name: str) -> dict | None:
    """Link einlösen: Konto wird Mitglied, der Link ist danach verbraucht."""
    code = family_norm(code)
    inv = root.store.get(FAMILY_INV_KEY) or {}
    e = inv.get(code)
    if not e or e.get("used_by") or not family_plan(root, e["head"]) or e["head"] == folder:
        return None
    e.update({"used_by": uid, "used_name": (name or "").split(" ")[0][:30], "member": folder,
              "used_at": root.now().isoformat(timespec="minutes")})
    root.store.set(FAMILY_INV_KEY, inv)
    fam = root.store.get(FAMILY_KEY) or {}
    fam[folder] = e["head"]
    root.store.set(FAMILY_KEY, fam)
    return e


def family_leave(root, folder: str) -> str | None:
    """Mitglied verlässt die Familie (oder wird entfernt). Gibt den Ordner des Hauptkontos zurück."""
    fam = root.store.get(FAMILY_KEY) or {}
    head = fam.pop(folder, None)
    root.store.set(FAMILY_KEY, fam)
    if head:  # im Verlauf des Hauptkontos als „ausgetreten“ markieren (zählt nicht mehr als Platz)
        inv = root.store.get(FAMILY_INV_KEY) or {}
        for v in inv.values():
            if v.get("head") == head and v.get("member") == folder:
                v["left_at"] = root.now().isoformat(timespec="minutes")
        root.store.set(FAMILY_INV_KEY, inv)
    return head


def family_revoke(root, head: str, code: str) -> bool:
    inv = root.store.get(FAMILY_INV_KEY) or {}
    e = inv.get(family_norm(code))
    if not e or e.get("head") != head or e.get("used_by"):
        return False
    inv.pop(family_norm(code))
    root.store.set(FAMILY_INV_KEY, inv)
    return True


def pro_info(root, folder: str) -> dict:
    e = (root.store.get(PREMIUM_KEY) or {}).get(folder or "", {})
    until = e.get("until") if plan_of(e) == "pro" else None
    active = bool(until) and until >= root.now().date().isoformat()
    return {"active": active, "until": until, "cancelled": e.get("cancelled") if active else None,
            "since": e.get("since") if active else None,
            "free": bool(e.get("free_upgrade")) and active,
            "free_id": e.get("free_id") if e.get("free_upgrade") and active else None}


def is_premium(root, svc) -> bool:
    return bool(getattr(svc, "guest", False)) and premium_info(root, folder_of_svc(svc))["active"]


def is_pro(root, svc) -> bool:
    return bool(getattr(svc, "guest", False)) and pro_info(root, folder_of_svc(svc))["active"]


def tier(root, svc) -> str:
    """"premium", "pro" oder "free" – für Limit, KI-Qualität und Support-Reihenfolge."""
    if root is None or not getattr(svc, "guest", False):
        return "free"
    return "premium" if is_premium(root, svc) else "pro" if is_pro(root, svc) else "free"


def pro_extras(root, svc) -> set[str]:
    t = tier(root, svc)
    if t == "premium":
        return set(PRO_EXTRAS)
    if t == "pro":
        st = getattr(svc, "store", None)
        keep = {k for k in ((st.get(PRO_KEEP_KEY) if st else None) or []) if k in PRO_EXTRAS}  # aus altem Privat-Modul
        return set(PRO_PLANS.get(usage(svc) or "", {}).get("extras", [])) | keep
    return set()


PRO_KEEP_KEY = "pro_keep"


def migrate_privat(store) -> bool:
    """Das Modul „Privat“ gibt es nicht mehr: alte Privat-Konten werden zu „Berufstätig“.
    Pro-Extras, die es nur bei Privat-Pro gab, bleiben erhalten (niemand verliert Bezahltes)."""
    if store.get(USAGE_KEY) != "privat":
        return False
    old = set(PRO_PLANS["privat"]["extras"]) - set(PRO_PLANS["beruf"]["extras"])
    store.set(PRO_KEEP_KEY, sorted(old | set(store.get(PRO_KEEP_KEY) or [])))
    store.set(USAGE_KEY, "beruf")
    return True


LOCK_MSG = "⏳ Warte auf Zahlungsbestätigung zum Freischalten."


def premium_locked(root, svc) -> bool:
    """Premium gewählt, aber (nach dem Test) nicht bezahlt: das Konto ist gesperrt, bis der Admin freischaltet."""
    return (root is not None and bool(getattr(svc, "guest", False)) and usage(svc) == "premium"
            and not is_premium(root, svc))


def hidden_features(root, svc) -> set:
    if is_premium(root, svc):
        return set()
    return USAGES.get(usage(svc) or "", {}).get("hide", set())


ALWAYS_FOR_GUESTS = {"find_connections", "plan_departure"}  # Bahn-Verbindungen brauchen keine Zugangsdaten
# Nur mit Premium (Admin hat sie immer): Abo- und Fristen-Wächter, Tagesplan, Rückwärts planen
PREMIUM_TOOLS = {"add_contract", "add_deadline", "list_contracts", "close_contract", "plan_my_day", "plan_backwards", "fin_buchen", "fin_regel"}
SECRET_FIELDS = {"password"}
SHORTCUT_FEATURES = {"wecker": "wecker", "screen": "screen", "fokus": "fokus"}  # Kurzbefehl-Schlüssel -> Funktion


def features(svc: Services) -> dict:
    return svc.store.get("features") or {}


DEFAULT_ON = {"wecker", "screen"}  # brauchen keine Zugangsdaten → von Anfang an bereit (abschaltbar)


def enabled(svc: Services) -> set[str]:
    f = features(svc)
    return {k for k in FEATURES if f.get(k) or (k in DEFAULT_ON and k not in f)}


def guest_denied(svc: Services) -> set[str]:
    """Gesperrte Werkzeuge für dieses Gastkonto (alles des Besitzers, außer selbst freigeschalteten Funktionen)."""
    allowed = set(ALWAYS_FOR_GUESTS)
    hide = hidden_features(_ROOT, svc) if _ROOT is not None else USAGES.get(usage(svc) or "", {}).get("hide", set())
    for k in enabled(svc) - hide:
        allowed |= FEATURES[k]["tools"]
    for k in pro_extras(_ROOT, svc):
        allowed |= PRO_EXTRAS[k]["tools"]
    premium = _ROOT is not None and is_premium(_ROOT, svc)
    return (GUEST_DENY - allowed) | (set() if premium else PREMIUM_TOOLS - allowed)


# --- Verschlüsselung der Zugangsdaten --------------------------------------------------------------------
# Ein Hauptschlüssel (vault.key) liegt nur auf dem Server – wenn möglich in einem eigenen Ordner (/keys),
# getrennt von den Daten und ihren Sicherungen. Aus ihm wird für JEDES Konto ein eigener Schlüssel abgeleitet
# (HKDF): ein entschlüsseltes Passwort eines Kontos hilft nicht bei einem anderen. Neues Format: "v2:…".
# Alte Einträge (direkt mit dem Hauptschlüssel) bleiben lesbar und werden beim Öffnen umgestellt.
_master: dict[str, bytes] = {}
_fernet: dict[str, Fernet] = {}
_sub: "OrderedDict[tuple[str, str], Fernet]" = OrderedDict()
ROOT_CTX = "root"
V2 = "v2:"


def key_path(root_dir: str) -> str:
    """Wo der Hauptschlüssel liegt. /keys nur, wenn es wirklich ein eigener (dauerhafter) Mount ist –
    sonst wäre der Schlüssel nach dem nächsten Container-Neubau weg."""
    d = os.environ.get("VAULT_KEY_DIR") or ("/keys" if os.path.ismount("/keys") else "")
    old = os.path.join(root_dir, "vault.key")
    if not d:
        return old
    os.makedirs(d, exist_ok=True)
    new = os.path.join(d, "vault.key")
    if not os.path.exists(new) and os.path.exists(old):  # einmalig umziehen: erst sicher schreiben, dann löschen
        with open(old, "rb") as f:
            raw = f.read()
        tmp = new + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, new)
        with open(new, "rb") as f:
            if f.read() == raw:
                os.remove(old)
                log.info("Hauptschlüssel in %s verschoben (getrennt von den Daten)", d)
    return new


def _master_key(root_dir: str) -> bytes:
    if root_dir not in _master:
        path = key_path(root_dir)
        if not os.path.exists(path):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        with open(path, "rb") as f:
            _master[root_dir] = f.read().strip()
    return _master[root_dir]


def _cipher(root_dir: str) -> Fernet:
    """Altes Format: direkt der Hauptschlüssel (nur noch zum Lesen)."""
    if root_dir not in _fernet:
        _fernet[root_dir] = Fernet(_master_key(root_dir))
    return _fernet[root_dir]


def _ctx_cipher(root_dir: str, ctx: str) -> Fernet:
    """Eigener Schlüssel pro Konto, abgeleitet aus dem Hauptschlüssel (kostet Mikrosekunden, wird gemerkt)."""
    k = (root_dir, ctx)
    f = _sub.get(k)
    if f is None:
        raw = base64.urlsafe_b64decode(_master_key(root_dir))
        derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"ypa-vault-v2",
                       info=f"konto:{ctx}".encode()).derive(raw)
        f = _sub[k] = Fernet(base64.urlsafe_b64encode(derived))
        while len(_sub) > 1000:  # Speicher klein halten
            _sub.popitem(last=False)
    else:
        _sub.move_to_end(k)
    return f


def seal(root_dir: str, value: str, ctx: str = ROOT_CTX) -> str:
    return V2 + _ctx_cipher(root_dir, ctx).encrypt(value.encode()).decode()


def unseal(root_dir: str, value: str, ctx: str = ROOT_CTX) -> str:
    try:
        if value.startswith(V2):
            return _ctx_cipher(root_dir, ctx).decrypt(value[len(V2):].encode()).decode()
        return _cipher(root_dir).decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def reseal(root_dir: str, value: str, ctx: str = ROOT_CTX) -> str | None:
    """Altes Format → Konto-Schlüssel. None, wenn nichts zu tun ist (oder nicht lesbar)."""
    if not value or value.startswith(V2):
        return None
    plain = unseal(root_dir, value, ctx)
    return seal(root_dir, plain, ctx) if plain else None


def migrate_features(root_dir: str, store, ctx: str) -> int:
    """Gespeicherte Passwörter eines Kontos einmalig auf den eigenen Schlüssel umstellen."""
    f = store.get("features") or {}
    n = 0
    for entry in f.values():
        if isinstance(entry, dict):
            for field in SECRET_FIELDS:
                new = reseal(root_dir, entry.get(field) or "", ctx)
                if new:
                    entry[field] = new
                    n += 1
    if n:
        store.set("features", f)
    return n


class GuestMessenger:
    """Nachrichten an einen Gast landen nur in seinem eigenen Chat (und als Push auf seinen Geräten)."""

    owner_chat_id = None

    def __init__(self, store: Store):
        self.store = store

    async def send(self, text: str, *a, **kw) -> bool:
        self.store.add_message("model", text)
        return True

    async def send_buttons(self, text: str, buttons: list[str]) -> bool:
        from .buttons import stored
        self.store.add_message("model", stored(text, buttons))
        return True

    def mark_inbound(self, *_a) -> None:
        pass

    async def _noop(self, *a, **kw) -> bool:  # Dateien legt der TeeMessenger schon im Chat ab
        return True

    send_document = send_photo_bytes = send_voice = _noop

    async def send_photo(self, url: str, caption: str = "") -> bool:
        return True


def new_folder() -> str:
    return secrets.token_hex(12)


class Tenants:
    def __init__(self, root: Services, root_assistant, make_llm, make_assistant):
        self.root, self.root_assistant = root, root_assistant
        self.make_llm, self.make_assistant = make_llm, make_assistant
        self.loaded: OrderedDict[str, tuple[Services, object]] = OrderedDict()
        self.deleted: set[str] = set()  # gelöschte Konten: eine gerade laufende Sicherung darf sie nicht zurückbringen
        self.quiet: dict[str, object] = {}  # Konto -> bis dann ist im Minutentakt nichts fällig
        root.tenants = self
        global _ROOT
        _ROOT = root

    # --- Konten -----------------------------------------------------------------------------------------
    def folder_of(self, uid: int) -> str | None:
        rows = self.root.store.query("SELECT folder FROM app_users WHERE id = ?", (uid,))
        return rows[0]["folder"] if rows else None

    def base_dir(self) -> str:
        return os.path.join(self.root.settings.data_dir, "users")

    def path(self, folder: str) -> str:
        if not FOLDER_RE.match(folder or ""):
            raise ValueError("ungültiger Ordner")
        return os.path.join(self.base_dir(), folder)

    def guest_accounts(self) -> list[tuple[int, str]]:
        return [(r["id"], r["folder"]) for r in
                self.root.store.query("SELECT id, folder FROM app_users WHERE folder IS NOT NULL "
                                      "AND status IS NULL")
                if FOLDER_RE.match(r["folder"] or "")]

    def guest_folders(self) -> list[str]:
        return [r["folder"] for r in self.root.store.query("SELECT folder FROM app_users WHERE folder IS NOT NULL "
                                                                    "AND status IS NULL")
                if FOLDER_RE.match(r["folder"] or "")]

    # --- Tresor öffnen ----------------------------------------------------------------------------------
    def get(self, uid: int) -> tuple[Services, object]:
        folder = self.folder_of(uid)
        if not folder:  # Besitzer
            return self.root, self.root_assistant
        return self.open(folder)

    def open(self, folder: str, tick: bool = False) -> tuple[Services, object]:
        if not tick:  # der Nutzer (oder der Admin) macht etwas in diesem Konto -> Minutentakt sofort wieder prüfen
            self.quiet.pop(folder, None)
        if folder in self.loaded:
            self.loaded.move_to_end(folder)
            return self.loaded[folder]
        d = self.path(folder)
        os.makedirs(d, exist_ok=True)
        r = self.root
        store = Store(os.path.join(d, "assistant.sqlite3"))
        migrate_features(r.settings.data_dir, store, folder)  # alte Passwörter auf den Konto-Schlüssel umstellen
        migrate_privat(store)
        try:
            store.sort_old_into_topics()  # einmalig: alte Bot-Nachrichten in Themen-Chats
        except Exception:  # noqa: BLE001 – nie das Öffnen des Kontos verhindern
            log.exception("Umsortieren der alten Nachrichten fehlgeschlagen")
        f = store.get("features") or {}
        sec = lambda k, field="password": unseal(r.settings.data_dir, (f.get(k) or {}).get(field, ""), folder)  # noqa: E731
        cal, mail, un = f.get("kalender") or {}, f.get("email") or {}, f.get("stundenplan") or {}
        city = (f.get("wetter") or {}).get("city", "")
        settings = dataclasses.replace(r.settings, data_dir=d, focus_token="", telegram_token="",
                                       gmail_user=mail.get("user", ""), gmail_app_password=sec("email"),
                                       icloud_user=cal.get("user", ""), icloud_app_password=sec("kalender"),
                                       govee_api_key="", untis_user=un.get("user", ""), untis_password=sec("stundenplan"),
                                       github_token="", home_city=city, icloud_calendar=cal.get("calendar", ""),
                                       untis_server=un.get("server", ""), untis_school=un.get("school", ""),
                                       home_stop=((store.get("about") or {}).get("home1") or {}).get("stop")
                                       or (f.get("wetter") or {}).get("stop", ""),
                                       school_stop=((store.get("about") or {}).get("school") or {}).get("stop", ""),
                                       telegram_owner_id="", telegram_pair_code="", telegram_webhook_secret="",
                                       wa_token="", wa_phone_number_id="", wa_verify_token="", wa_app_secret="",
                                       wa_owner_number="", anthropic_api_key="")
        svc = Services(settings=settings, store=store, wa=GuestMessenger(store),
                       calendar=(ICloudCalendar(cal.get("user", ""), sec("kalender"), cal.get("calendar", ""),
                                                r.settings.tz) if cal.get("user") and cal.get("password")
                                 else LocalCalendar(store, r.settings.tz)),  # eigener App-Kalender (ohne Apple)
                       gmail=Gmail(mail.get("user", ""), sec("email")), govee=Govee(""),
                       untis=Untis(un.get("server", ""), un.get("school", ""), un.get("user", ""), sec("stundenplan"),
                                   r.settings.tz),
                       transit=r.transit, weather=Weather(city, r.settings.tz_name, store), stocks=r.stocks, guest=True)
        from .webapp import TeeMessenger
        svc.wa = TeeMessenger(svc.wa, svc)
        svc.llm = self.make_llm(svc)
        pair = (svc, self.make_assistant(svc))
        self.loaded[folder] = pair
        while len(self.loaded) > MAX_LOADED:
            self.loaded.popitem(last=False)
        return pair

    def reload(self, folder: str) -> None:
        """Nach dem Freischalten/Ändern einer Funktion: Tresor beim nächsten Zugriff neu aufbauen."""
        self.loaded.pop(folder, None)

    def delete(self, folder: str) -> None:
        """Alle Daten eines Gastkontos endgültig löschen."""
        self.deleted.add(folder)
        self.loaded.pop(folder, None)
        d = self.path(folder)
        for _ in range(20):  # schreibt gerade noch ein Hintergrund-Dienst hinein, sonst „Ordner nicht leer“
            shutil.rmtree(d, ignore_errors=True)
            if not os.path.isdir(d):
                break
            time.sleep(0.02)
        else:
            shutil.rmtree(d)  # geht wirklich nicht: Fehler melden statt so zu tun, als wäre alles gelöscht
        b = os.path.join(self.root.settings.data_dir, "backups", "users", folder)
        for _ in range(3):  # auch die Sicherungen dieses Kontos (Datenschutz) – nochmal, falls gerade eine Sicherung lief
            if not os.path.isdir(b):
                break
            shutil.rmtree(b, ignore_errors=True)

    def daily_limit(self) -> int:
        """Vom Admin einstellbar (Profil → Administrator)."""
        return int(self.root.store.get("guest_daily_limit") or GUEST_DAILY_MESSAGES)

    def soft_limit(self) -> int:
        """Ausführliche Antworten pro Tag in der kostenlosen Stufe (danach Kurzmodus)."""
        return int(self.root.store.get("guest_soft_limit") or SOFT_DAILY_MESSAGES)

    def usage(self, svc: Services) -> dict:
        today = svc.now().date().isoformat()
        used = (svc.store.get("daily_msgs") or {}).get(today, 0)
        if tier(self.root, svc) != "free":
            return {"used": used, "limit": 0, "left": 10**6, "unlimited": True}
        limit = self.daily_limit()
        soft = min(self.soft_limit(), limit)
        free = (svc.store.get("daily_free") or {}).get(today, 0)  # Alltagsnachrichten: zählen nur zur Obergrenze
        full = max(0, used - free)
        return {"used": used, "limit": limit, "left": max(0, limit - used), "soft": soft, "soft_used": full,
                "light": full >= soft}

    def light_mode(self, svc: Services) -> bool:
        """Kurzmodus für die aktuelle Nachricht (sie ist schon mitgezählt)."""
        if not svc.guest:
            return False
        u = self.usage(svc)
        return not u.get("unlimited") and u["soft_used"] > u["soft"]

    def refund(self, svc: Services, tools: list[str]) -> bool:
        """Antwort hat nur Alltagsfunktionen genutzt -> zählt nicht zu den ausführlichen Antworten
        (aber weiter zur Obergrenze, damit niemand unbegrenzt KI-Anfragen auslösen kann)."""
        if not svc.guest or not tools or not set(tools) <= FREE_TOOLS:
            return False
        today = svc.now().date().isoformat()
        free = (svc.store.get("daily_free") or {}).get(today, 0)
        svc.store.set("daily_free", {today: free + 1})
        return True

    def allow_message(self, svc: Services) -> bool:
        """Tageslimit für KI-Nachrichten eines Gastkontos (der Besitzer und Premium haben keins)."""
        if not svc.guest:
            return True
        if premium_locked(self.root, svc):
            return False
        u = self.usage(svc)
        if u.get("unlimited"):
            svc.store.set("daily_msgs", {svc.now().date().isoformat(): u["used"] + 1})
            return True
        if u["left"] <= 0:
            return False
        svc.store.set("daily_msgs", {svc.now().date().isoformat(): u["used"] + 1})
        return True

    def limit_notice(self, svc: Services) -> str:
        """Hinweis, wenn das Kontingent knapp wird (je Stufe einmal am Tag)."""
        if not svc.guest:
            return ""
        u = self.usage(svc)
        if u.get("unlimited"):
            return ""
        if u["soft_used"] == u["soft"] and u["left"] > 0:
            key = f"{svc.now().date().isoformat()}:soft"
            if svc.store.get("limit_noted") != key:
                svc.store.set("limit_noted", key)
                return (f"\n\nℹ️ _Das war deine {u['soft']}. ausführliche Antwort heute. Ab jetzt antworte ich kürzer "
                        "und ohne Recherche oder Bilder – To-dos, Erinnerungen und Wecker gehen ganz normal weiter "
                        "und zählen nicht mit. Ab Mitternacht wieder ausführlich._")
        for step in (0, 5, 20):
            if u["left"] <= step:
                key = f"{svc.now().date().isoformat()}:{step}"
                if svc.store.get("limit_noted") == key:
                    return ""
                svc.store.set("limit_noted", key)
                if step == 0:
                    return (f"\n\n⏳ _Das war deine letzte Nachricht für heute ({u['limit']} pro Tag). "
                            "Ab Mitternacht geht's weiter._")
                return f"\n\nℹ️ _Noch {u['left']} von {u['limit']} Nachrichten für heute._"
        return ""


def export_data(svc: Services) -> dict:
    """Alle eigenen Daten (DSGVO-Auskunft) – nur aus dem eigenen Tresor."""
    out = {}
    for table in ("messages", "todos", "memories", "reminders", "notes"):
        try:
            out[table] = svc.store.query(f"SELECT * FROM {table}")
        except Exception:  # noqa: BLE001 – Tabelle gibt es (noch) nicht
            pass
    return out
