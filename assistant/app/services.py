"""Bündelt alle Dienste, damit Tools, Zeitplan und Webserver dieselben Objekte nutzen."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime

from .config import Settings
from .db import Store
from .integrations.db_transport import Transit, Transitous
from .integrations.gmail import Gmail
from .integrations.govee import Govee
from .integrations.icloud_calendar import ICloudCalendar
from .integrations.stocks import Stocks
from .integrations.untis import Untis
from .integrations.weather import Weather
from .telegram import Telegram
from .whatsapp import WhatsApp


@dataclass
class Services:
    settings: Settings
    store: Store
    wa: WhatsApp | Telegram  # der Messenger (Name aus historischen Gründen)
    calendar: ICloudCalendar
    gmail: Gmail
    govee: Govee
    untis: Untis
    transit: Transit
    llm: object = None  # wird in main gesetzt (Gemini)
    weather: Weather = field(default_factory=lambda: Weather("", "Europe/Berlin"))
    stocks: Stocks = field(default_factory=Stocks)
    untis_error: str = ""  # letzter Untis-Fehler (z. B. falsches Passwort)
    guest: bool = False    # True = weiteres App-Konto (eigener Datentresor, keine Dienste des Besitzers)
    tenants: object = None  # Verwaltung der Nutzer-Tresore (nur am Besitzer-Services gesetzt)

    def now(self) -> datetime:
        return datetime.now(self.settings.tz)

    async def lessons(self, day: date, use_cache: bool = True) -> list[dict] | None:
        """Stundenplan eines Tages; None, wenn Untis nicht eingerichtet/erreichbar ist."""
        key = f"untis:{day.isoformat()}"
        if use_cache:
            cached = self.store.get(key)
            if cached is not None:
                return [_from_json(x) for x in cached]
        if not self.untis.configured:
            return None
        try:
            lessons = await self.untis.timetable(day)
            self.untis_error = ""
        except Exception as e:  # noqa: BLE001
            self.untis_error = str(e)[:200] or type(e).__name__
            cached = self.store.get(key)
            return [_from_json(x) for x in cached] if cached is not None else None
        self.store.set(key, [_to_json(x) for x in lessons])
        return lessons


def _to_json(lesson: dict) -> dict:
    d = dict(lesson)
    d["date"] = lesson["date"].isoformat()
    d["start"] = lesson["start"].isoformat()
    d["end"] = lesson["end"].isoformat()
    return d


def _from_json(d: dict) -> dict:
    x = dict(d)
    x["date"] = date.fromisoformat(d["date"])
    x["start"] = datetime.fromisoformat(d["start"])
    x["end"] = datetime.fromisoformat(d["end"])
    return x


def build_services(settings: Settings) -> Services:
    store = Store(os.path.join(settings.data_dir, "assistant.sqlite3"))
    return Services(
        settings=settings,
        store=store,
        wa=Telegram(settings, store) if settings.telegram_token else WhatsApp(settings, store),
        calendar=ICloudCalendar(settings.icloud_user, settings.icloud_app_password, settings.icloud_calendar, settings.tz),
        gmail=Gmail(settings.gmail_user, settings.gmail_app_password),
        govee=Govee(settings.govee_api_key),
        untis=Untis(settings.untis_server, settings.untis_school, settings.untis_user, settings.untis_password, settings.tz),
        transit=Transit(settings.db_api_base, fallback=Transitous(settings.tz)),
        weather=Weather(settings.home_city, settings.tz_name, store),
        stocks=Stocks(),
    )
