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
- Konto löschen entfernt den ganzen Ordner (Recht auf Löschung), Export liefert alle eigenen Daten.
"""
from __future__ import annotations

import dataclasses
import logging
import os
import re
import secrets
import shutil
from collections import OrderedDict

from .db import Store
from .integrations.gmail import Gmail
from .integrations.govee import Govee
from .integrations.icloud_calendar import ICloudCalendar
from .integrations.untis import Untis
from .integrations.weather import Weather
from .services import Services

log = logging.getLogger(__name__)

FOLDER_RE = re.compile(r"^[a-f0-9]{24}$")
MAX_LOADED = 50             # so viele Tresore bleiben gleichzeitig geöffnet
GUEST_DAILY_MESSAGES = 150  # Schutz vor Überlastung/Kosten: KI-Nachrichten pro Gastkonto und Tag

# Funktionen, die Dienste/Geheimnisse des Besitzers bräuchten oder auf dem Server Code ausführen
GUEST_DENY = {
    "get_calendar_events", "delete_calendar_event", "update_calendar_event", "add_calendar_event", "find_free_time",
    "get_emails", "read_email", "draft_email", "find_connections", "plan_departure", "plan_wakeup",
    "list_lights", "control_lights", "light_scene", "set_wake_light", "start_focus_timer", "stop_focus_timer",
    "get_timetable", "add_homework", "get_homework", "kitchen_duty_answer", "kitchen_settings",
    "suggest_improvements", "decide_improvement", "list_improvements", "switch_off_improvement", "system_status",
    "run_python", "set_ai_model", "start_call", "add_ai_routine", "list_ai_routines", "delete_ai_routine",
    "start_background_task", "background_tasks_status", "watch_webpage", "list_watches", "delete_watch",
    "create_webpage", "list_webpages", "get_briefing", "set_screen_limit", "remove_screen_limit", "get_screen_time",
    "set_alarm", "alarm_off", "list_alarms", "set_alarm_preferences", "add_watch", "list_watchlist", "remove_watch",
    "get_market_report", "get_weather",
}


class GuestMessenger:
    """Nachrichten an einen Gast landen nur in seinem eigenen Chat (und als Push auf seinen Geräten)."""

    owner_chat_id = None

    def __init__(self, store: Store):
        self.store = store

    async def send(self, text: str, *a, **kw) -> bool:
        self.store.add_message("model", text)
        return True

    async def send_buttons(self, text: str, buttons: list[str]) -> bool:
        self.store.add_message("model", text)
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
        root.tenants = self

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

    def guest_folders(self) -> list[str]:
        return [r["folder"] for r in self.root.store.query("SELECT folder FROM app_users WHERE folder IS NOT NULL")
                if FOLDER_RE.match(r["folder"] or "")]

    # --- Tresor öffnen ----------------------------------------------------------------------------------
    def get(self, uid: int) -> tuple[Services, object]:
        folder = self.folder_of(uid)
        if not folder:  # Besitzer
            return self.root, self.root_assistant
        return self.open(folder)

    def open(self, folder: str) -> tuple[Services, object]:
        if folder in self.loaded:
            self.loaded.move_to_end(folder)
            return self.loaded[folder]
        d = self.path(folder)
        os.makedirs(d, exist_ok=True)
        r = self.root
        settings = dataclasses.replace(r.settings, data_dir=d, focus_token="", telegram_token="",
                                       gmail_user="", gmail_app_password="", icloud_user="", icloud_app_password="",
                                       govee_api_key="", untis_user="", untis_password="", github_token="")
        store = Store(os.path.join(d, "assistant.sqlite3"))
        svc = Services(settings=settings, store=store, wa=GuestMessenger(store),
                       calendar=ICloudCalendar("", "", "", r.settings.tz), gmail=Gmail("", ""), govee=Govee(""),
                       untis=Untis("", "", "", "", r.settings.tz), transit=r.transit,
                       weather=Weather("", r.settings.tz_name, store), stocks=r.stocks, guest=True)
        from .webapp import TeeMessenger
        svc.wa = TeeMessenger(svc.wa, svc)
        svc.llm = self.make_llm(svc)
        pair = (svc, self.make_assistant(svc))
        self.loaded[folder] = pair
        while len(self.loaded) > MAX_LOADED:
            self.loaded.popitem(last=False)
        return pair

    def delete(self, folder: str) -> None:
        """Alle Daten eines Gastkontos endgültig löschen."""
        self.loaded.pop(folder, None)
        d = self.path(folder)
        if os.path.isdir(d):
            shutil.rmtree(d)

    def allow_message(self, svc: Services) -> bool:
        """Tageslimit für KI-Nachrichten eines Gastkontos."""
        if not svc.guest:
            return True
        today = svc.now().date().isoformat()
        c = svc.store.get("daily_msgs") or {}
        n = c.get(today, 0)
        if n >= GUEST_DAILY_MESSAGES:
            return False
        svc.store.set("daily_msgs", {today: n + 1})
        return True


def export_data(svc: Services) -> dict:
    """Alle eigenen Daten (DSGVO-Auskunft) – nur aus dem eigenen Tresor."""
    out = {}
    for table in ("messages", "todos", "memories", "reminders", "notes"):
        try:
            out[table] = svc.store.query(f"SELECT * FROM {table}")
        except Exception:  # noqa: BLE001 – Tabelle gibt es (noch) nicht
            pass
    return out
