"""Gmail lesen über IMAP (braucht ein Google-App-Passwort, nur Lesezugriff wird genutzt)."""
from __future__ import annotations

import asyncio
import email
import imaplib
import re
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime

IMAP_HOST = "imap.gmail.com"


def _dec(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:  # noqa: BLE001
        return value


def _body_text(msg: email.message.Message, limit: int) -> str:
    parts = msg.walk() if msg.is_multipart() else [msg]
    html = None
    for part in parts:
        ctype = part.get_content_type()
        if part.get("Content-Disposition", "").startswith("attachment"):
            continue
        if ctype in ("text/plain", "text/html"):
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            if ctype == "text/plain":
                return re.sub(r"\n{3,}", "\n\n", text).strip()[:limit]
            html = html or text
    if html:
        text = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", text).strip()[:limit]
    return ""


def summarize_message(raw: bytes, uid: str, body_limit: int = 300) -> dict:
    msg = email.message_from_bytes(raw)
    try:
        date = parsedate_to_datetime(msg.get("Date")).isoformat()
    except Exception:  # noqa: BLE001
        date = msg.get("Date", "")
    return {
        "uid": uid,
        "from": _dec(msg.get("From")),
        "subject": _dec(msg.get("Subject")),
        "date": date,
        "text": _body_text(msg, body_limit),
    }


class Gmail:
    def __init__(self, user: str, app_password: str):
        self.user, self.password = user, app_password

    @property
    def configured(self) -> bool:
        return bool(self.user and self.password)

    def _fetch(self, criteria: list[str], gmail_query: str | None, limit: int, body_limit: int) -> list[dict]:
        with imaplib.IMAP4_SSL(IMAP_HOST) as imap:
            imap.login(self.user, self.password)
            imap.select("INBOX", readonly=True)  # readonly: nichts wird als gelesen markiert
            if gmail_query:
                typ, data = imap.uid("SEARCH", "X-GM-RAW", f'"{gmail_query}"')
            else:
                typ, data = imap.uid("SEARCH", *criteria)
            uids = data[0].split()[-limit:] if typ == "OK" and data and data[0] else []
            out = []
            for uid in reversed(uids):
                typ, msg_data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                if typ == "OK" and msg_data and isinstance(msg_data[0], tuple):
                    out.append(summarize_message(msg_data[0][1], uid.decode(), body_limit))
            return out

    def _headers(self, limit: int) -> list[dict]:
        """Nur Kopfzeilen (Absender, Betreff, Datum, gelesen?) der neuesten Mails – eine einzige, kleine Abfrage."""
        with imaplib.IMAP4_SSL(IMAP_HOST) as imap:
            imap.login(self.user, self.password)
            imap.select("INBOX", readonly=True)
            typ, data = imap.uid("SEARCH", "ALL")
            uids = data[0].split()[-limit:] if typ == "OK" and data and data[0] else []
            if not uids:
                return []
            typ, resp = imap.uid("FETCH", b",".join(uids), "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            out = []
            for item in resp or []:
                if not isinstance(item, tuple):
                    continue
                meta = item[0].decode(errors="replace")
                m = re.search(r"UID (\d+)", meta)
                if not m:
                    continue
                msg = email.message_from_bytes(item[1])
                try:
                    date = parsedate_to_datetime(msg.get("Date")).isoformat()
                except Exception:  # noqa: BLE001
                    date = ""
                out.append({"uid": m.group(1), "from": _dec(msg.get("From")), "subject": _dec(msg.get("Subject")),
                            "date": date, "seen": "\\Seen" in meta})
            out.sort(key=lambda x: int(x["uid"]), reverse=True)
            return out

    async def inbox(self, limit: int = 40) -> list[dict]:
        return await asyncio.to_thread(self._headers, limit)

    async def unread(self, limit: int = 10) -> list[dict]:
        return await asyncio.to_thread(self._fetch, ["UNSEEN"], None, limit, 300)

    async def search(self, query: str, limit: int = 10) -> list[dict]:
        """query im Gmail-Suchformat, z. B. 'from:schule newer_than:7d'."""
        return await asyncio.to_thread(self._fetch, [], query.replace('"', ""), limit, 300)

    async def read(self, uid: str) -> dict | None:
        res = await asyncio.to_thread(self._fetch, ["UID", uid], None, 1, 4000)
        return res[0] if res else None
