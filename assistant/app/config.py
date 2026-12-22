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
    gemini_pro_model: str = field(default_factory=lambda: _env("GEMINI_PRO_MODEL", "gemini-pro-latest"))
    gemini_mid_model: str = field(default_factory=lambda: _env("GEMINI_MID_MODEL", "gemini-flash-latest"))  # Chat bei Pro/Premium
    gemini_image_model: str = field(default_factory=lambda: _env("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image"))
    gemini_live_model: str = field(default_factory=lambda: _env("GEMINI_LIVE_MODEL"))  # leer = automatisch suchen
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    claude_model: str = field(default_factory=lambda: _env("CLAUDE_MODEL", "claude-opus-5-5"))
    gemini_tts_model: str = field(default_factory=lambda: _env("GEMINI_TTS_MODEL", "gemini-3.1-flash-tts-preview"))
    gemini_tts_voice: str = field(default_factory=lambda: _env("GEMINI_TTS_VOICE", "Kore"))

    # Fehler automatisch als GitHub-Issue an den Entwickler melden (optional)
    github_token: str = field(default_factory=lambda: _env("GITHUB_TOKEN"))
    github_repo: str = field(default_factory=lambda: _env("GITHUB_REPO", "grossjonathan217-hub/market-intel"))

    # Weitere App-Nutzer: neue Konten nur mit Einladungscode (Standard) oder für alle offen (APP_OPEN_SIGNUP=1)
    app_open_signup: bool = field(default_factory=lambda: _env("APP_OPEN_SIGNUP", "0") == "1")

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
    school_stop: str = field(default_factory=lambda: _env("SCHOOL_STOP"))
    bus_buffer_min: int = field(default_factory=lambda: int(_env("BUS_BUFFER_MIN", "10")))
    bus_delay_alert_min: int = field(default_factory=lambda: int(_env("BUS_DELAY_ALERT_MIN", "3")))
    leave_notice_min: int = field(default_factory=lambda: int(_env("LEAVE_NOTICE_MIN", "10")))

    # Wetter (Open-Meteo, kostenlos, ohne Schlüssel)
    home_city: str = field(default_factory=lambda: _env("HOME_CITY"))

    # Zeitplan
    morning_brief_time: str = field(default_factory=lambda: _env("MORNING_BRIEF_TIME", "06:45"))
    kitchen_days: list[int] = field(default_factory=lambda: _days(_env("KITCHEN_DAYS", "mon,tue")))
    kitchen_first_ask: str = field(default_factory=lambda: _env("KITCHEN_FIRST_ASK", "15:00"))
    kitchen_evening: str = field(default_factory=lambda: _env("KITCHEN_EVENING", "20:00"))
    kitchen_nag_minutes: int = field(default_factory=lambda: int(_env("KITCHEN_NAG_MINUTES", "45")))
    kitchen_stop: str = field(default_factory=lambda: _env("KITCHEN_STOP", "22:30"))
    event_reminder_minutes: int = field(default_factory=lambda: int(_env("EVENT_REMINDER_MINUTES", "60")))
    market_reminder_minutes_before: int = field(default_factory=lambda: int(_env("MARKET_REMINDER_MINUTES_BEFORE", "0")))
    market_report: bool = field(default_factory=lambda: _env("MARKET_REPORT", "true").lower() in ("1", "true", "ja"))
    evening_brief_time: str = field(default_factory=lambda: _env("EVENING_BRIEF_TIME", "21:00"))
    weekly_preview_time: str = field(default_factory=lambda: _env("WEEKLY_PREVIEW_TIME", "18:00"))
    health_check_time: str = field(default_factory=lambda: _env("HEALTH_CHECK_TIME", "06:15"))
    study_time: str = field(default_factory=lambda: _env("STUDY_TIME", "16:00"))

    # To-do-Erinnerungen: alle X Minuten nachhaken, bis du „erledigt“ sagst
    todo_nag_minutes: int = field(default_factory=lambda: int(_env("TODO_NAG_MINUTES", "30")))
    todo_snooze_minutes: int = field(default_factory=lambda: int(_env("TODO_SNOOZE_MINUTES", "60")))
    todo_nag_start: str = field(default_factory=lambda: _env("TODO_NAG_START", "07:00"))
    todo_nag_end: str = field(default_factory=lambda: _env("TODO_NAG_END", "22:00"))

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
