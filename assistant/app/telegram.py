"""Telegram-Bot (offizielle Bot-API, kostenlos, ohne Verifizierung).

Hat dieselben Methoden wie die WhatsApp-Klasse (send, send_buttons, mark_read, mark_inbound),
damit der restliche Code nicht wissen muss, über welchen Messenger er schreibt.
Telegram kennt keine 24-Stunden-Regel: Der Bot darf dir jederzeit schreiben.

Kopplung: Beim ersten Mal öffnest du den Link t.me/<bot>?start=<Kopplungscode>.
Der Bot merkt sich danach deine Chat-ID und antwortet nur noch dir.
"""
from __future__ import annotations

import hmac
import logging

import httpx

from .config import Settings
from .db import Store
from .whatsapp import _chunks

log = logging.getLogger(__name__)

OWNER_KEY = "telegram_owner_chat_id"
MAX_TEXT = 4000


class Telegram:
    name = "telegram"

    def __init__(self, settings: Settings, store: Store, client: httpx.AsyncClient | None = None):
        self.s = settings
        self.store = store
        self.client = client or httpx.AsyncClient(timeout=20)

    # --- Grundlagen ---------------------------------------------------------
    @property
    def _api(self) -> str:
        return f"https://api.telegram.org/bot{self.s.telegram_token}"

    @property
    def owner_chat_id(self) -> int | None:
        if self.s.telegram_owner_id:
            return int(self.s.telegram_owner_id)
        v = self.store.get(OWNER_KEY)
        return int(v) if v is not None else None

    def pair(self, chat_id: int, code: str) -> bool:
        """Koppelt den Chat, wenn der Code stimmt und noch niemand gekoppelt ist."""
        if self.owner_chat_id is not None or not self.s.telegram_pair_code:
            return False
        if not hmac.compare_digest(code.strip(), self.s.telegram_pair_code):
            return False
        self.store.set(OWNER_KEY, int(chat_id))
        return True

    async def call(self, method: str, payload: dict) -> tuple[bool, dict]:
        if not self.s.telegram_token:
            log.warning("TELEGRAM_BOT_TOKEN fehlt – %s nur geloggt", method)
            return True, {}
        r = await self.client.post(f"{self._api}/{method}", json=payload)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400 or not data.get("ok", False):
            log.error("Telegram-Fehler bei %s (%s): %s", method, r.status_code, data.get("description") or r.text)
            return False, data
        return True, data

    # --- gleiche Schnittstelle wie WhatsApp -----------------------------------
    def mark_inbound(self, *_args) -> None:  # Telegram hat kein 24-h-Fenster
        return None

    def window_open(self, *_args) -> bool:
        return True

    async def mark_read(self, _message_id: str) -> None:
        chat = self.owner_chat_id
        if chat is not None:
            await self.call("sendChatAction", {"chat_id": chat, "action": "typing"})

    async def _send_one(self, chat: int, text: str, extra: dict | None = None) -> bool:
        base = {"chat_id": chat, "text": text, "disable_web_page_preview": True, **(extra or {})}
        # *fett* und _kursiv_ wie bei WhatsApp; wenn Telegram das Format ablehnt -> ohne Format
        ok, _ = await self.call("sendMessage", {**base, "parse_mode": "Markdown"})
        if not ok:
            ok, _ = await self.call("sendMessage", base)
        return ok

    async def send(self, text: str, chat_id: int | None = None) -> bool:
        chat = chat_id if chat_id is not None else self.owner_chat_id
        if chat is None:
            log.warning("Noch kein Telegram-Chat gekoppelt – Nachricht verworfen")
            return False
        self.store.add_message("model", text)
        ok = True
        for part in _chunks(text, MAX_TEXT):
            ok = await self._send_one(chat, part) and ok
        if ok:
            log.info("Antwort an Telegram übergeben")
        return ok

    async def send_buttons(self, text: str, buttons: list[str]) -> bool:
        chat = self.owner_chat_id
        if chat is None:
            log.warning("Noch kein Telegram-Chat gekoppelt – Nachricht verworfen")
            return False
        self.store.add_message("model", text)
        keyboard = {
            "keyboard": [[{"text": b} for b in buttons[:3]]],
            "resize_keyboard": True,
            "one_time_keyboard": True,
        }
        return await self._send_one(chat, text[:MAX_TEXT], {"reply_markup": keyboard})

    async def set_webhook(self, url: str, secret: str) -> bool:
        ok, data = await self.call("setWebhook", {
            "url": url, "secret_token": secret, "allowed_updates": ["message"], "drop_pending_updates": False,
        })
        if ok:
            log.info("Telegram-Webhook gesetzt")
        return ok


def parse_update(update: dict) -> dict | None:
    """Holt aus einem Telegram-Update {'id','chat_id','from_id','type','text'}."""
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return None
    text = msg.get("text")
    return {
        "id": f"tg-{update.get('update_id', '')}",
        "chat_id": msg.get("chat", {}).get("id"),
        "chat_type": msg.get("chat", {}).get("type", ""),
        "from_id": msg.get("from", {}).get("id"),
        "type": "text" if text is not None else "other",
        "text": text,
    }
