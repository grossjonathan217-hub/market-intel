"""Fähigkeiten, die den Assistenten „schlauer“ machen:
- calc: exakt rechnen (Sprachmodelle verrechnen sich sonst gern)
- read_url: Links/Webseiten lesen, die du schickst
- search_history: im kompletten alten Chatverlauf nachschlagen
- job_learn: lernt nachts von selbst neue dauerhafte Fakten über dich aus den Gesprächen des Tages
"""
from __future__ import annotations

import ast
import html
import json
import logging
import math
import operator as op
import re
from datetime import datetime, timedelta, timezone

import httpx

from .services import Services

log = logging.getLogger(__name__)

# --- Rechnen ------------------------------------------------------------------
_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod, ast.Pow: op.pow, ast.USub: op.neg, ast.UAdd: op.pos}
_FUNCS = {n: getattr(math, n) for n in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "log", "log10",
                                         "log2", "exp", "floor", "ceil", "factorial", "radians", "degrees")}
_FUNCS.update({"abs": abs, "round": round, "min": min, "max": max, "wurzel": math.sqrt, "ln": math.log})
_CONST = {"pi": math.pi, "e": math.e}


def calc(expr: str) -> float | int:
    e = expr.replace("^", "**").replace("×", "*").replace("÷", "/").replace(":", "/")
    e = re.sub(r"(\d),(\d)", r"\1.\2", e)  # deutsches Komma
    e = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", e)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 1000:
                raise ValueError("Exponent zu groß")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and n.id.lower() in _CONST:
            return _CONST[n.id.lower()]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.lower() in _FUNCS:
            return _FUNCS[n.func.id.lower()](*[ev(a) for a in n.args])
        raise ValueError("Nicht erlaubter Ausdruck")

    res = ev(ast.parse(e, mode="eval"))
    if isinstance(res, float) and res.is_integer() and abs(res) < 1e15:
        return int(res)
    return round(res, 10) if isinstance(res, float) else res


# --- Webseiten lesen -------------------------------------------------------------
def html_to_text(page: str) -> tuple[str, str]:
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    page = re.sub(r"<(script|style|nav|footer|header|noscript|svg)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<br\s*/?>|</p>|</h\d>|</li>|</div>", "\n", page, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return (html.unescape(title.group(1).strip()) if title else ""), text


class BlockedURL(ValueError):
    pass


def _ip_blocked(addr: str) -> bool:
    import ipaddress
    ip = ipaddress.ip_address(addr.split("%")[0])
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


async def check_public_url(url: str) -> None:
    """Nur öffentliche Webseiten: keine Adressen im Server-Netz (localhost, 10.x, 192.168.x, Cloud-Metadaten …)."""
    import asyncio
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedURL("Nur normale Webseiten (http/https) können gelesen werden.")
    host = parts.hostname
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))
    except OSError:
        raise BlockedURL(f"Die Adresse {host} gibt es nicht.") from None
    if any(_ip_blocked(info[4][0]) for info in infos):
        raise BlockedURL(BLOCKED_MSG)


BLOCKED_MSG = "Diese Adresse ist nicht öffentlich erreichbar und wird aus Sicherheitsgründen nicht abgerufen."
MAX_PAGE_BYTES = 5_000_000  # mehr liest der Bot von einer Seite nicht (normale Seiten haben 0,1–2 MB)


class _PublicOnly:
    """Netzwerk-Schicht für httpx: verbindet sich NUR mit der gerade geprüften öffentlichen IP.
    So kann eine Adresse nicht zwischen Prüfung und Abruf auf ein internes Ziel umgebogen werden (DNS-Rebinding)."""

    def __init__(self):
        import httpcore
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        import asyncio
        import httpcore
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=1)  # SOCK_STREAM
        except OSError as e:
            raise httpcore.ConnectError(str(e)) from None
        addrs = [i[4][0] for i in infos]
        if not addrs or any(_ip_blocked(a) for a in addrs):
            raise BlockedURL(BLOCKED_MSG)
        last = None
        for a in addrs:  # genau die geprüfte Adresse verwenden (TLS prüft weiter den Namen)
            try:
                return await self._inner.connect_tcp(a, port, timeout, local_address, socket_options)
            except httpcore.ConnectError as e:
                last = e
        raise last

    async def connect_unix_socket(self, *a, **kw):
        raise BlockedURL(BLOCKED_MSG)

    async def sleep(self, seconds):
        await self._inner.sleep(seconds)


def safe_client(timeout: float = 20, **kw) -> httpx.AsyncClient:
    """httpx-Client, der nur öffentliche Adressen erreicht (für Links, die Nutzer schicken)."""
    t = httpx.AsyncHTTPTransport()
    t._pool._network_backend = _PublicOnly()
    return httpx.AsyncClient(timeout=timeout, transport=t, trust_env=False, follow_redirects=False, **kw)


async def read_url(url: str, client: httpx.AsyncClient | None = None, limit: int = 12000) -> dict:
    if not re.match(r"https?://", url):
        url = "https://" + url
    own = client is None
    client = client or safe_client(20, headers={"User-Agent": "Mozilla/5.0 (persoenlicher-assistent)"})
    try:
        for _ in range(6):  # Weiterleitungen selbst verfolgen und jedes Ziel prüfen
            if own:
                await check_public_url(url)
            async with client.stream("GET", url) as r:
                if own and r.is_redirect and r.headers.get("location"):
                    url = str(r.url.join(r.headers["location"]))
                    continue
                r.raise_for_status()
                ctype = r.headers.get("content-type", "")
                if "html" not in ctype and "text" not in ctype:
                    return {"error": f"Das ist keine Webseite ({ctype or 'unbekannt'}) – schick mir die Datei direkt."}
                body, cut = b"", False
                async for chunk in r.aiter_bytes():  # nie mehr als MAX_PAGE_BYTES in den Speicher
                    body += chunk
                    if len(body) >= MAX_PAGE_BYTES:
                        body, cut = body[:MAX_PAGE_BYTES], True
                        break
                raw = body.decode(r.encoding or "utf-8", errors="replace")
                final = str(r.url)
            break
        else:
            return {"error": "Zu viele Weiterleitungen – die Seite lässt sich nicht lesen."}
    finally:
        if own:
            await client.aclose()
    title, text = html_to_text(raw) if "html" in ctype else ("", raw)
    return {"url": final, "title": title, "text": text[:limit], "gekürzt": cut or len(text) > limit}


# --- Chatverlauf durchsuchen --------------------------------------------------------
def search_history(svc: Services, query: str, limit: int = 12) -> list[dict]:
    words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
    if not words:
        return []
    where = " AND ".join("LOWER(text) LIKE ?" for _ in words)
    rows = svc.store.query(f"SELECT ts, role, text FROM messages WHERE {where} ORDER BY id DESC LIMIT ?",
                           tuple(f"%{w}%" for w in words) + (limit,))
    out = []
    for r in rows:
        try:
            ts = datetime.fromisoformat(r["ts"]).astimezone(svc.settings.tz).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            ts = r["ts"]
        out.append({"wann": ts, "wer": "ich" if r["role"] == "user" else "du (Bot)", "text": r["text"][:400]})
    return out


# --- Von selbst lernen ------------------------------------------------------------
LEARN_TASK = (
    "Du bist das Gedächtnis eines persönlichen Assistenten. Unten stehen die Chatnachrichten des Nutzers von heute "
    "und alles, was schon gespeichert ist. Finde NEUE, DAUERHAFTE Fakten über den Nutzer (Vorlieben, Personen in "
    "seinem Leben, Hobbys, Ziele, Schule, Gewohnheiten, Abneigungen). KEINE einmaligen Termine/Aufgaben, nichts, was "
    "schon gespeichert ist, nichts Vermutetes, keine Passwörter oder Geheimnisse. Jeder Fakt kurz, in der 3. Person "
    "('Mag …', 'Seine Schwester heißt …'). Antworte als JSON-Liste von Strings, höchstens 5, sonst []. "
    "Ist ein gespeicherter Eintrag laut den heutigen Nachrichten eindeutig VERALTET oder falsch, gib statt eines "
    "Strings ein Objekt {\"id\": <ID>, \"text\": \"korrigierter Fakt\"} in derselben Liste aus."
)


def _today_user_messages(svc: Services, now: datetime) -> list[str]:
    since = (now - timedelta(hours=24)).astimezone(timezone.utc).isoformat()
    rows = svc.store.query("SELECT text FROM messages WHERE role = 'user' AND ts >= ? ORDER BY id", (since,))
    return [r["text"] for r in rows if len(r["text"]) > 3]


def parse_facts(text: str) -> list[str]:
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\[.*\]", text, re.S)
        data = json.loads(m.group(0)) if m else []
    return [str(x).strip() for x in data if isinstance(x, str) and 5 < len(x.strip()) < 200][:5]


def parse_updates(text: str) -> list[dict]:
    """Korrekturen alter Einträge: [{"id": 3, "text": "…"}] (aus derselben JSON-Liste)."""
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\[.*\]", text, re.S)
        try:
            data = json.loads(m.group(0)) if m else []
        except ValueError:
            data = []
    out = []
    for x in data if isinstance(data, list) else []:
        if isinstance(x, dict) and str(x.get("id", "")).isdigit() and 5 < len(str(x.get("text", "")).strip()) < 200:
            out.append({"id": int(x["id"]), "text": str(x["text"]).strip()})
    return out[:5]


async def learn(svc: Services, now: datetime) -> list[str]:
    msgs = _today_user_messages(svc, now)
    if not msgs:
        return []
    known = "\n".join(f"- [{m['id']}] {m['text']}" for m in svc.store.memories())
    material = "Schon gespeichert:\n" + (known or "(nichts)") + "\n\nHeutige Nachrichten:\n" + \
        "\n".join(f"- {m[:500]}" for m in msgs[-80:])
    raw = await svc.llm.json_task(LEARN_TASK, material)
    facts = parse_facts(raw)
    for f in facts:
        svc.store.add_memory(f)
    ids = {m["id"] for m in svc.store.memories()}
    for u in parse_updates(raw):
        if u["id"] in ids and svc.store.update_memory(u["id"], u["text"]):
            facts.append(f"(aktualisiert) {u['text']}")
    if facts:
        svc.store.set("learned_last", {"date": now.date().isoformat(), "facts": facts})
    return facts


async def job_learn(svc: Services) -> None:
    if not svc.store.get("auto_learn", True):
        return
    try:
        facts = await learn(svc, svc.now())
        log.info("Neu gelernt: %s", facts)
    except Exception:  # noqa: BLE001
        log.exception("Lernen fehlgeschlagen")
