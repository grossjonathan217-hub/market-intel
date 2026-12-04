"""WhatsApp Cloud API (offizielle Meta-Schnittstelle).

Wichtige Regel von WhatsApp: Freie Nachrichten darf der Bot nur senden, wenn du ihm in den
letzten 24 Stunden geschrieben hast. Sonst muss eine freigegebene Vorlage ("Template")
benutzt werden – das erledigt `send()` automatisch.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx

from .config import Settings
from .db import Store

log = logging.getLogger(__name__)

WINDOW = timedelta(hours=23, minutes=50)  # kleiner Puffer vor den 24 h
MAX_TEXT = 4000
MAX_TEMPLATE_PARAM = 900


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Prüft, ob die Webhook-Anfrage wirklich von Meta kommt."""
    if not app_secret:
        return True  # nicht konfiguriert -> nicht prüfbar (nur für lokale Tests)
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def parse_incoming(payload: dict) -> list[dict]:
    """Holt die Nachrichten aus dem Webhook. Ergebnis: [{'id','from','text'}]."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []) or []:
                mtype = msg.get("type")
                text = None
                if mtype == "text":
                    text = msg.get("text", {}).get("body")
                elif mtype == "button":
                    text = msg.get("button", {}).get("text")
                elif mtype == "interactive":
                    inter = msg.get("interactive", {})
                    reply = inter.get("button_reply") or inter.get("list_reply") or {}
                    text = reply.get("title")
                out.append({"id": msg.get("id", ""), "from": msg.get("from", ""), "type": mtype, "text": text})
    return out


def parse_statuses(payload: dict) -> list[dict]:
    """Zustellberichte (sent/delivered/read/failed) aus dem Webhook."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for st in change.get("value", {}).get("statuses", []) or []:
                errs = st.get("errors") or []
                out.append({
                    "status": st.get("status", ""),
                    "errors": [f"{e.get('code')} {e.get('title') or e.get('message') or ''}".strip() for e in errs],
                })
    return out


def _template_safe(text: str) -> str:
    """Vorlagen-Parameter dürfen keine Zeilenumbrüche/Tabs und keine langen Leerzeichenketten haben."""
    flat = re.sub(r"\s*\n\s*", " · ", text.strip())
    flat = re.sub(r"[\t ]{2,}", " ", flat)
    if len(flat) > MAX_TEMPLATE_PARAM:
        flat = flat[: MAX_TEMPLATE_PARAM - 1] + "…"
    return flat


def _chunks(text: str, size: int = MAX_TEXT) -> list[str]:
    parts, buf = [], ""
    for line in text.split("\n"):
        while len(line) > size:
            if buf:
                parts.append(buf)
                buf = ""
            parts.append(line[:size])
            line = line[size:]
        if len(buf) + len(line) + 1 > size:
            parts.append(buf)
            buf = line
        else:
            buf = f"{buf}\n{line}" if buf else line
    if buf:
        parts.append(buf)
    return parts or [""]


class WhatsApp:
    def __init__(self, settings: Settings, store: Store, client: httpx.AsyncClient | None = None):
        self.s = settings
        self.store = store
        self.client = client or httpx.AsyncClient(timeout=20)

    @property
    def _url(self) -> str:
        return f"https://graph.facebook.com/{self.s.wa_api_version}/{self.s.wa_phone_number_id}/messages"

    def mark_inbound(self, when: datetime | None = None) -> None:
        self.store.set("last_inbound_ts", (when or datetime.now(timezone.utc)).isoformat())

    def window_open(self, now: datetime | None = None) -> bool:
        last = self.store.get("last_inbound_ts")
        if not last:
            return False
        now = now or datetime.now(timezone.utc)
        return now - datetime.fromisoformat(last) < WINDOW

    async def _post(self, body: dict) -> tuple[bool, dict]:
        if not self.s.wa_token:
            log.warning("WHATSAPP_TOKEN fehlt – Nachricht nur geloggt: %s", body)
            return True, {}
        r = await self.client.post(self._url, json=body, headers={"Authorization": f"Bearer {self.s.wa_token}"})
        data = {}
        try:
            data = r.json()
        except ValueError:
            pass
        if r.status_code >= 400:
            log.error("WhatsApp-Fehler %s: %s", r.status_code, data or r.text)
            return False, data
        return True, data

    async def _send_text(self, text: str) -> bool:
        ok = True
        for part in _chunks(text):
            sent, _ = await self._post({
                "messaging_product": "whatsapp", "to": self.s.wa_owner_number,
                "type": "text", "text": {"body": part, "preview_url": False},
            })
            ok = ok and sent
            if not sent:
                break
        return ok

    async def _send_template(self, text: str) -> bool:
        sent, _ = await self._post({
            "messaging_product": "whatsapp", "to": self.s.wa_owner_number, "type": "template",
            "template": {
                "name": self.s.wa_template_name,
                "language": {"code": self.s.wa_template_lang},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": _template_safe(text)}]}],
            },
        })
        return sent

    async def send(self, text: str) -> bool:
        """Sendet an dich. Innerhalb von 24 h als normale Nachricht (gratis), sonst als Vorlage."""
        self.store.add_message("model", text)  # damit Gemini weiß, worauf du antwortest
        if self.window_open():
            if await self._send_text(text):
                log.info("Antwort an Meta übergeben (Text)")
                return True
            log.info("Freitext abgelehnt – versuche Vorlage")
        ok = await self._send_template(text)
        log.info("Antwort an Meta übergeben (Vorlage): %s", "ok" if ok else "fehlgeschlagen")
        return ok

    async def send_buttons(self, text: str, buttons: list[str]) -> bool:
        """Nachricht mit Antwort-Knöpfen (z. B. Ja/Nein). Außerhalb der 24 h -> Vorlage ohne Knöpfe."""
        self.store.add_message("model", text)
        if not self.window_open():
            return await self._send_template(text + " (Antworte mit " + " / ".join(buttons) + ")")
        sent, _ = await self._post({
            "messaging_product": "whatsapp", "to": self.s.wa_owner_number, "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": text[:1024]},
                "action": {"buttons": [
                    {"type": "reply", "reply": {"id": f"b{i}", "title": b[:20]}} for i, b in enumerate(buttons[:3])
                ]},
            },
        })
        return sent or await self._send_template(text)

    async def mark_read(self, message_id: str) -> None:
        if message_id:
            await self._post({"messaging_product": "whatsapp", "status": "read", "message_id": message_id})
