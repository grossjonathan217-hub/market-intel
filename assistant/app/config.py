"""Alle Einstellungen kommen aus Umgebungsvariablen (Datei .env, siehe .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _time(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def _days(value: str) -> list[int]:
    """'mon,tue' -> [0, 1] (Montag = 0)."""
    names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    return [names.index(d.strip().lower()[:3]) for d in value.split(",") if d.strip()]


@dataclass
class Settings:
    tz_name: str = field(default_factory=lambda: _env("TZ_NAME", "Europe/Berlin"))
    data_dir: str = field(default_factory=lambda: _env("DATA_DIR", "./data"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL"))

    domain: str = field(default_factory=lambda: _env("DOMAIN"))

    # Telegram (wenn TELEGRAM_BOT_TOKEN gesetzt ist, wird Telegram statt WhatsApp benutzt)
    telegram_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    telegram_webhook_secret: str = field(default_factory=lambda: _env("TELEGRAM_WEBHOOK_SECRET"))
    telegram_pair_code: str = field(default_factory=lambda: _env("TELEGRAM_PAIR_CODE"))
    telegram_owner_id: str = field(default_factory=lambda: _env("TELEGRAM_OWNER_ID"))

    # WhatsApp Cloud API (Meta)
    wa_token: str = field(default_factory=lambda: _env("WHATSAPP_TOKEN"))
    wa_phone_number_id: str = field(default_factory=lambda: _env("WHATSAPP_PHONE_NUMBER_ID"))
    wa_verify_token: str = field(default_factory=lambda: _env("WHATSAPP_VERIFY_TOKEN"))
    wa_app_secret: str = field(default_factory=lambda: _env("WHATSAPP_APP_SECRET"))
    wa_owner_number: str = field(default_factory=lambda: _env("OWNER_WHATSAPP_NUMBER").lstrip("+"))
    wa_template_name: str = field(default_factory=lambda: _env("WHATSAPP_TEMPLATE_NAME", "erinnerung"))
    wa_template_lang: str = field(default_factory=lambda: _env("WHATSAPP_TEMPLATE_LANG", "de"))
    wa_api_version: str = field(default_factory=lambda: _env("WHATSAPP_API_VERSION", "v21.0"))

    # Gemini
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash-lite"))

    # iCloud-Kalender (CalDAV, app-spezifisches Passwort)
    icloud_user: str = field(default_factory=lambda: _env("ICLOUD_USER"))
    icloud_app_password: str = field(default_factory=lambda: _env("ICLOUD_APP_PASSWORD"))
    icloud_calendar: str = field(default_factory=lambda: _env("ICLOUD_CALENDAR"))  # leer = erster Kalender

    # Gmail (IMAP, App-Passwort)
    gmail_user: str = field(default_factory=lambda: _env("GMAIL_USER"))
    gmail_app_password: str = field(default_factory=lambda: _env("GMAIL_APP_PASSWORD"))

    # Govee
    govee_api_key: str = field(default_factory=lambda: _env("GOVEE_API_KEY"))
    lights_off_time: str = field(default_factory=lambda: _env("LIGHTS_OFF_TIME", "08:00"))

    # WebUntis
    untis_server: str = field(default_factory=lambda: _env("UNTIS_SERVER"))  # z. B. nessa.webuntis.com
    untis_school: str = field(default_factory=lambda: _env("UNTIS_SCHOOL"))
    untis_user: str = field(default_factory=lambda: _env("UNTIS_USER"))
    untis_password: str = field(default_factory=lambda: _env("UNTIS_PASSWORD"))
    gw_subjects: list[str] = field(
        default_factory=lambda: [s.strip().lower() for s in _env("GW_SUBJECTS", "GW").split(",") if s.strip()]
    )

    # Fokus-/Nicht-stören-Schnittstelle für den iPhone-Kurzbefehl
    focus_token: str = field(default_factory=lambda: _env("FOCUS_TOKEN"))
    focus_buffer_min: int = field(default_factory=lambda: int(_env("FOCUS_BUFFER_MIN", "5")))

    # DB / Busverbindungen
    db_api_base: str = field(default_factory=lambda: _env("DB_API_BASE", "https://v6.db.transport.rest"))
    home_stop: str = field(default_factory=lambda: _env("HOME_STOP"))

    # Zeitplan
    morning_brief_time: str = field(default_factory=lambda: _env("MORNING_BRIEF_TIME", "06:45"))
    kitchen_days: list[int] = field(default_factory=lambda: _days(_env("KITCHEN_DAYS", "mon,tue")))
    kitchen_first_ask: str = field(default_factory=lambda: _env("KITCHEN_FIRST_ASK", "15:00"))
    kitchen_evening: str = field(default_factory=lambda: _env("KITCHEN_EVENING", "20:00"))
    kitchen_nag_minutes: int = field(default_factory=lambda: int(_env("KITCHEN_NAG_MINUTES", "45")))
    kitchen_stop: str = field(default_factory=lambda: _env("KITCHEN_STOP", "22:30"))
    event_reminder_minutes: int = field(default_factory=lambda: int(_env("EVENT_REMINDER_MINUTES", "60")))
    market_reminder_minutes_before: int = field(default_factory=lambda: int(_env("MARKET_REMINDER_MINUTES_BEFORE", "0")))

    @property
    def base_url(self) -> str:
        if self.public_base_url:
            return self.public_base_url.rstrip("/")
        return f"https://{self.domain}" if self.domain else ""

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)

    def t(self, value: str) -> time:
        return _time(value)


settings = Settings()
