"""Telegram-Bot (offizielle Bot-API, kostenlos, ohne Verifizierung).

Hat dieselben Methoden wie die WhatsApp-Klasse (send, send_buttons, mark_read, mark_inbound),
damit der restliche Code nicht wissen muss, über welchen Messenger er schreibt.
Telegram kennt keine 24-Stunden-Regel: Der Bot darf dir jederzeit schreiben.

Kopplung: Beim ersten Mal öffnest du den Link t.me/<bot>?start=<Kopplungscode>.
Der Bot merkt sich danach deine Chat-ID und antwortet nur noch dir.
"""
from __future__ import annotations

import re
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
        if (self.store.get("app_settings") or {}).get("notify_via") == "app":  # Benachrichtigung kommt per App
            base["disable_notification"] = True
        # *fett* und _kursiv_ wie bei WhatsApp; wenn Telegram das Format ablehnt -> ohne Format
        ok, _ = await self.call("sendMessage", {**base, "parse_mode": "Markdown"})
        if not ok:  # Format abgelehnt -> ohne Format, Links als „Text: Adresse“ statt [Text](Adresse)
            plain = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1: \2", text)
            ok, _ = await self.call("sendMessage", {**base, "text": plain})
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
        from .buttons import stored
        self.store.add_message("model", stored(text, buttons))  # App zeigt die Knöpfe auch
        keyboard = {
            "keyboard": [[{"text": b} for b in buttons[:3]]],
            "resize_keyboard": True,
            "one_time_keyboard": True,
        }
        return await self._send_one(chat, text[:MAX_TEXT], {"reply_markup": keyboard})

    async def download(self, file_id: str, max_bytes: int = 19_000_000) -> bytes:
        """Lädt eine Datei (Sprachnachricht, Foto, PDF) von Telegram herunter."""
        ok, data = await self.call("getFile", {"file_id": file_id})
        path = (data.get("result") or {}).get("file_path") if ok else None
        if not path:
            raise RuntimeError("Telegram hat die Datei nicht herausgegeben (zu groß?)")
        if (data["result"].get("file_size") or 0) > max_bytes:
            raise RuntimeError("Die Datei ist zu groß (max. ca. 19 MB)")
        r = await self.client.get(f"https://api.telegram.org/file/bot{self.s.telegram_token}/{path}")
        r.raise_for_status()
        return r.content

    async def send_voice(self, audio: bytes, filename: str = "antwort.ogg", mime: str = "audio/ogg") -> bool:
        chat = self.owner_chat_id
        if chat is None or not self.s.telegram_token:
            return False
        method, field = ("sendVoice", "voice") if mime == "audio/ogg" else ("sendDocument", "document")
        r = await self.client.post(f"{self._api}/{method}", data={"chat_id": str(chat)},
                                   files={field: (filename, audio, mime)}, timeout=60)
        if r.status_code >= 400:
            log.error("Telegram-Fehler bei %s (%s): %s", method, r.status_code, r.text[:300])
            return False
        return True

    async def send_photo(self, url: str, caption: str = "") -> bool:
        chat = self.owner_chat_id
        if chat is None:
            return False
        ok, _ = await self.call("sendPhoto", {"chat_id": chat, "photo": url, "caption": caption[:1000]})
        return ok

    async def send_document(self, data: bytes, filename: str, mime: str, caption: str = "") -> bool:
        chat = self.owner_chat_id
        if chat is None or not self.s.telegram_token:
            return False
        r = await self.client.post(f"{self._api}/sendDocument", data={"chat_id": str(chat), "caption": caption[:1000]},
                                   files={"document": (filename, data, mime)}, timeout=120)
        if r.status_code >= 400:
            log.error("Telegram-Fehler bei sendDocument (%s): %s", r.status_code, r.text[:300])
            return False
        return True

    async def send_photo_bytes(self, data: bytes, caption: str = "", filename: str = "bild.png") -> bool:
        chat = self.owner_chat_id
        if chat is None or not self.s.telegram_token:
            return False
        r = await self.client.post(f"{self._api}/sendPhoto", data={"chat_id": str(chat), "caption": caption[:1000]},
                                   files={"photo": (filename, data, "image/png")}, timeout=60)
        if r.status_code >= 400:
            log.error("Telegram-Fehler bei sendPhoto (%s): %s", r.status_code, r.text[:300])
            return False
        return True

    async def chat_action(self, action: str) -> None:
        chat = self.owner_chat_id
        if chat is not None:
            await self.call("sendChatAction", {"chat_id": chat, "action": action})

    async def set_webhook(self, url: str, secret: str) -> bool:
        ok, data = await self.call("setWebhook", {
            "url": url, "secret_token": secret, "allowed_updates": ["message"], "drop_pending_updates": False,
        })
        if ok:
            log.info("Telegram-Webhook gesetzt")
        return ok


def parse_update(update: dict) -> dict | None:
    """Holt aus einem Telegram-Update {'id','chat_id','from_id','type','text', ggf. 'file_id','mime'}.

    type: text | voice (Sprachnachricht/Audio) | photo | document (Bild/PDF/Office/Text/Video) | other
    """
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return None
    text = msg.get("text")
    out = {
        "id": f"tg-{update.get('update_id', '')}",
        "chat_id": msg.get("chat", {}).get("id"),
        "chat_type": msg.get("chat", {}).get("type", ""),
        "from_id": msg.get("from", {}).get("id"),
        "type": "text" if text is not None else "other",
        "text": text,
    }
    if text is None:
        voice = msg.get("voice") or msg.get("audio")
        doc = msg.get("document") or {}
        if voice:
            out.update(type="voice", file_id=voice["file_id"], mime=voice.get("mime_type") or "audio/ogg")
        elif msg.get("photo"):
            out.update(type="photo", file_id=msg["photo"][-1]["file_id"], mime="image/jpeg")
        elif msg.get("video") or msg.get("video_note"):
            v = msg.get("video") or msg.get("video_note")
            out.update(type="document", file_id=v["file_id"], mime=v.get("mime_type") or "video/mp4",
                       file_name="video.mp4", size=v.get("file_size") or 0)
        elif doc:
            out.update(type="document", file_id=doc["file_id"], mime=doc.get("mime_type") or "",
                       file_name=doc.get("file_name") or "", size=doc.get("file_size") or 0)
        out["text"] = msg.get("caption")
    return out
