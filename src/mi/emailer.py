"""E-Mail-Aufbau und -Versand (SMTP mit TLS, Wiederholungsversuche, Testmodus)."""
from __future__ import annotations

import html
import logging
import os
import smtplib
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)
BERLIN = ZoneInfo("Europe/Berlin")

DISCLAIMER = ("Automatisch erstellte Information, keine Anlageberatung. Es werden keine Handelsaufträge "
              "ausgeführt. Nachrichteninhalte und eigene Einordnung sind getrennt gekennzeichnet.")


@dataclass
class Mail:
    subject: str
    sections: list[tuple[str, str | list[str]]]  # (Überschrift, Text oder Liste)
    kind: str = "news"

    def text(self) -> str:
        out = []
        for h, body in self.sections:
            out.append(h.upper())
            if isinstance(body, list):
                out.extend(f"  • {b}" for b in body)
            else:
                out.append(body)
            out.append("")
        out.append("—")
        out.append(DISCLAIMER)
        return "\n".join(out)

    def html(self) -> str:
        color = {"news": "#1f4e79", "opportunity": "#2e6b30", "system": "#8a1c1c", "briefing": "#5b3c88"}.get(self.kind, "#333")
        parts = [
            "<html><body style='font-family:Segoe UI,Arial,sans-serif;font-size:15px;color:#222;"
            "max-width:720px;margin:auto;line-height:1.45'>",
            f"<div style='background:{color};color:#fff;padding:12px 16px;border-radius:6px 6px 0 0;"
            f"font-weight:600'>{html.escape(self.subject)}</div><div style='border:1px solid #ddd;"
            "border-top:none;padding:6px 16px 14px;border-radius:0 0 6px 6px'>",
        ]
        for h, body in self.sections:
            parts.append(f"<h3 style='margin:14px 0 4px;font-size:15px;color:{color}'>{html.escape(h)}</h3>")
            if isinstance(body, list):
                parts.append("<ul style='margin:4px 0 4px 18px;padding:0'>" +
                             "".join(f"<li>{_linkify(b)}</li>" for b in body) + "</ul>")
            else:
                parts.append(f"<div>{_linkify(body)}</div>")
        parts.append(f"<p style='color:#777;font-size:12px;margin-top:18px'>{html.escape(DISCLAIMER)}</p>")
        parts.append("</div></body></html>")
        return "".join(parts)


def _linkify(s: str) -> str:
    esc = html.escape(s).replace("\n", "<br>")
    import re
    return re.sub(r"(https?://[^\s<]+)", r"<a href='\1'>\1</a>", esc)


def fmt_time(dt: datetime | None) -> str:
    if dt is None:
        return "unbekannt"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BERLIN).strftime("%d.%m.%Y %H:%M Uhr (Berlin)")


class Sender:
    """Versendet über SMTP. Ohne SMTP-Konfiguration oder mit DRY_RUN=1 wird nur in outbox/ geschrieben."""

    def __init__(self) -> None:
        self.host = os.environ.get("SMTP_HOST", "").strip()
        self.port = int(os.environ.get("SMTP_PORT", "465") or 465)
        self.user = os.environ.get("SMTP_USER", "").strip()
        self.password = os.environ.get("SMTP_PASSWORD", "")
        self.to = os.environ.get("ALERT_TO", "").strip()
        self.sender = os.environ.get("ALERT_FROM", "").strip() or self.user
        self.dry = os.environ.get("DRY_RUN", "") == "1" or not (self.host and self.to and self.user)
        self.outbox = Path(os.environ.get("OUTBOX_DIR", "outbox"))
        self.sent = 0

    def send(self, mail: Mail) -> bool:
        msg = EmailMessage()
        msg["Subject"] = mail.subject
        msg["From"] = f"Market Intel <{self.sender or 'dry-run@localhost'}>"
        msg["To"] = self.to or "dry-run@localhost"
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain="market-intel.local")
        msg.set_content(mail.text())
        msg.add_alternative(mail.html(), subtype="html")
        if self.dry:
            self.outbox.mkdir(parents=True, exist_ok=True)
            fn = self.outbox / f"{int(time.time() * 1000)}_{mail.kind}.eml"
            fn.write_bytes(bytes(msg))
            log.info("[DRY-RUN] %s -> %s", mail.subject, fn)
            self.sent += 1
            return True
        last = None
        for attempt in range(1, 4):
            try:
                if self.port == 465:
                    with smtplib.SMTP_SSL(self.host, self.port, context=ssl.create_default_context(), timeout=30) as s:
                        s.login(self.user, self.password)
                        s.send_message(msg)
                else:
                    with smtplib.SMTP(self.host, self.port, timeout=30) as s:
                        s.starttls(context=ssl.create_default_context())
                        s.login(self.user, self.password)
                        s.send_message(msg)
                log.info("E-Mail gesendet: %s", mail.subject)
                self.sent += 1
                return True
            except smtplib.SMTPAuthenticationError as e:
                log.error("SMTP-Anmeldung fehlgeschlagen: %s", e)
                raise
            except Exception as e:  # noqa: BLE001
                last = e
                log.warning("SMTP-Versuch %d fehlgeschlagen: %s", attempt, e)
                time.sleep(3 * attempt)
        log.error("E-Mail endgültig fehlgeschlagen: %s (%s)", mail.subject, last)
        return False
