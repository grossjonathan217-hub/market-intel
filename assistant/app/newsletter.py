"""YPA-Newsletter: Anmeldung (mit Nachweis), Entwürfe aus app/newsletter/*.md, Versand langsam im Hintergrund.

Regeln (DSGVO/UWG): nur mit ausdrücklicher Zustimmung (Häkchen nie vorausgefüllt), E-Mail-Adresse bestätigt
(Code bei der Registrierung oder Bestätigungs-Link), Abmelden mit einem Klick in jeder Mail.
Verschickt wird nur, wenn der Admin selbst auf „Senden“ tippt.
"""
from __future__ import annotations

import html
import os
import re
import secrets

SUBS_KEY = "nl_subs"        # {uid: {"st": "on"|"pending"|"off", "tok", "at", "ok_at", "via", "off_at"}}
SENT_KEY = "nl_sent"        # {Entwurf: {"at", "n", "fail", "subject"}}
QUEUE_KEY = "nl_queue"      # {"draft", "todo": [uid…], "n", "fail", "started"}
ASKED_KEY = "nl_asked"      # {uid: Zeitpunkt} – einmaliger Hinweis in der App
CFG_KEY = "nl_cfg"          # {"from": "newsletter@…"}
ASK_AFTER_DAYS = 7
PER_HOUR = 60               # so viele Mails pro Stunde (Postfächer dürfen nicht beliebig viele senden)
DRAFT_DIR = os.path.join(os.path.dirname(__file__), "newsletter")
DRAFT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")


# --- Abonnenten ---------------------------------------------------------------------------------------
def subs(store) -> dict:
    return store.get(SUBS_KEY) or {}


def status(store, uid: int) -> str:
    return (subs(store).get(str(uid)) or {}).get("st", "")


def subscribe(store, uid: int, now, via: str, confirmed: bool) -> dict:
    """Zustimmung speichern. confirmed=False: erst nach Klick auf den Bestätigungs-Link aktiv."""
    allv = subs(store)
    e = allv.get(str(uid)) or {}
    if e.get("st") == "on":
        return e
    e.update({"st": "on" if confirmed else "pending", "tok": e.get("tok") or secrets.token_urlsafe(18),
              "at": now.isoformat(), "via": via})
    if confirmed:
        e["ok_at"] = now.isoformat()
    e.pop("off_at", None)
    allv[str(uid)] = e
    store.set(SUBS_KEY, allv)
    return e


def unsubscribe(store, uid: int, now) -> None:
    allv = subs(store)
    e = allv.get(str(uid))
    if e and e.get("st") != "off":
        e.update({"st": "off", "off_at": now.isoformat()})
        store.set(SUBS_KEY, allv)


def by_token(store, tok: str) -> int | None:
    if not tok or len(tok) > 64:
        return None
    for uid, e in subs(store).items():
        if e.get("tok") and secrets.compare_digest(e["tok"], tok):
            return int(uid)
    return None


def confirm(store, tok: str, now) -> int | None:
    uid = by_token(store, tok)
    if uid is None:
        return None
    allv = subs(store)
    e = allv[str(uid)]
    if e.get("st") == "pending":
        e.update({"st": "on", "ok_at": now.isoformat()})
        store.set(SUBS_KEY, allv)
    return uid if e.get("st") == "on" else None


def active(store) -> list[int]:
    return [int(u) for u, e in subs(store).items() if e.get("st") == "on"]


def forget(store, uid: int) -> None:
    """Konto gelöscht: auch die Newsletter-Daten weg."""
    for key in (SUBS_KEY, ASKED_KEY):
        d = store.get(key) or {}
        if d.pop(str(uid), None) is not None:
            store.set(key, d)


def should_ask(store, uid: int, created_iso: str, now) -> bool:
    """Einmaliger Hinweis „Tipps per Mail?“: für alle, die (noch) nicht angemeldet sind – neue Konten nach 7 Tagen."""
    from datetime import datetime
    if status(store, uid) in ("on", "pending", "off") or str(uid) in (store.get(ASKED_KEY) or {}):
        return False
    try:
        age = (now - datetime.fromisoformat(created_iso)).days
    except (TypeError, ValueError):
        age = ASK_AFTER_DAYS
    return age >= ASK_AFTER_DAYS


def mark_asked(store, uid: int, now) -> None:
    d = store.get(ASKED_KEY) or {}
    d[str(uid)] = now.isoformat()
    store.set(ASKED_KEY, d)


# --- Entwürfe -----------------------------------------------------------------------------------------
def drafts(folder: str = DRAFT_DIR) -> list[dict]:
    """Entwürfe (neueste zuerst). Datei: erste Zeile „Betreff: …“, dann der Text (Markdown light)."""
    out = []
    if not os.path.isdir(folder):
        return out
    for f in sorted(os.listdir(folder), reverse=True):
        if not f.endswith(".md") or not DRAFT_RE.match(f[:-3]):
            continue
        d = parse(open(os.path.join(folder, f), encoding="utf-8").read())
        d["id"] = f[:-3]
        out.append(d)
    return out


def draft(did: str, folder: str = DRAFT_DIR) -> dict | None:
    return next((d for d in drafts(folder) if d["id"] == did), None) if DRAFT_RE.match(did or "") else None


def parse(text: str) -> dict:
    lines = text.replace("\r", "").split("\n")
    subject, pre = "YPA Newsletter", ""
    while lines and re.match(r"^(Betreff|Vorschau):", lines[0]):
        k, v = lines.pop(0).split(":", 1)
        if k == "Betreff":
            subject = v.strip()
        else:
            pre = v.strip()
    return {"subject": subject[:150], "preheader": pre[:200], "body": "\n".join(lines).strip()}


def _inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<i>\1</i>", s)


def render(d: dict, name: str, app_url: str, unsub_url: str, imprint_url: str, privacy_url: str,
           provider: str) -> tuple[str, str, str]:
    """→ (Betreff, Text, HTML). {name} = Vorname, {adresse} = Adresse der App. Zeile „[Knopf: Text]“ = Knopf zur App."""
    first = (name or "").split(" ")[0] or "du"
    host = re.sub(r"^https?://|/.*$", "", app_url)
    body = d["body"].replace("{name}", first).replace("{adresse}", host)
    subject = d["subject"].replace("{name}", first)
    parts, plain = [], []
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if not block:
            continue
        m = re.fullmatch(r"\[Knopf:\s*(.+?)\]", block)
        if m:
            parts.append(f'<p style="margin:22px 0"><a href="{html.escape(app_url)}" style="display:inline-block;'
                         'background:#007aff;color:#fff;text-decoration:none;font-weight:600;padding:13px 26px;'
                         f'border-radius:12px">{html.escape(m.group(1))}</a></p>')
            plain.append(f"{m.group(1)}: {app_url}")
            continue
        if block.startswith("# "):
            parts.append(f'<h2 style="font-size:21px;margin:0 0 12px">{_inline(block[2:])}</h2>')
        else:
            parts.append(f'<p style="margin:0 0 14px">{"<br>".join(_inline(x) for x in block.split(chr(10)))}</p>')
        plain.append(re.sub(r"\*\*?(.+?)\*\*?", r"\1", block.removeprefix("# ")))
    foot_t = (f"Du bekommst diese Mail, weil du den YPA-Newsletter bestellt hast.\nAbbestellen: {unsub_url}\n"
              f"Impressum: {imprint_url} · Datenschutz: {privacy_url}\n{provider}")
    text = "\n\n".join(plain) + "\n\n—\n" + foot_t
    pre = html.escape(d.get("preheader") or "")
    page = (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{html.escape(subject)}</title></head>'
            f'<body style="margin:0;background:#f2f2f7;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
            f'color:#111;line-height:1.5"><div style="display:none;max-height:0;overflow:hidden">{pre}</div>'
            '<div style="max-width:560px;margin:0 auto;padding:22px 14px">'
            '<div style="background:#fff;border-radius:16px;padding:24px 22px;font-size:16px">'
            + "".join(parts) +
            '</div><p style="font-size:12px;color:#8e8e93;margin:16px 6px;line-height:1.5">'
            'Du bekommst diese Mail, weil du den YPA-Newsletter bestellt hast.<br>'
            f'<a href="{html.escape(unsub_url)}" style="color:#007aff">Newsletter abbestellen</a> · '
            f'<a href="{html.escape(imprint_url)}" style="color:#007aff">Impressum</a> · '
            f'<a href="{html.escape(privacy_url)}" style="color:#007aff">Datenschutz</a><br>{html.escape(provider)}'
            '</p></div></body></html>')
    return subject, text, page


# --- kleine Seiten für Bestätigen / Abmelden ------------------------------------------------------------
def page(title: str, text: str, app_url: str, form: str = "") -> str:
    return (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title></head>'
            '<body style="margin:0;background:#f2f2f7;font-family:-apple-system,Helvetica,Arial,sans-serif;color:#111">'
            '<div style="max-width:440px;margin:60px auto;padding:0 16px;text-align:center">'
            f'<div style="background:#fff;border-radius:16px;padding:28px 22px"><h1 style="font-size:22px">{html.escape(title)}</h1>'
            f'<p style="color:#555;line-height:1.5">{text}</p>{form}'
            f'<p style="margin-top:22px"><a href="{html.escape(app_url)}" style="color:#007aff;font-weight:600">'
            'Zu YPA</a></p></div></div></body></html>')
