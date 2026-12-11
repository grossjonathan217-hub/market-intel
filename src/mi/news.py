"""Nachrichtenerfassung: RSS/Atom-Feeds, SEC EDGAR, Google-News-Suchen."""
from __future__ import annotations

import calendar
import hashlib
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote_plus, urlsplit, urlunsplit

import feedparser

from . import net

log = logging.getLogger(__name__)


@dataclass
class NewsItem:
    title: str
    link: str
    published: datetime | None
    source: str  # Feed-/Medienname
    source_type: str  # primary | media | aggregator | filing
    summary: str = ""
    publisher: str = ""  # bei Google News: ursprüngliches Medium
    tags: list[str] = field(default_factory=list)

    @property
    def uid(self) -> str:
        return hashlib.sha1(norm_url(self.link).encode()).hexdigest()[:16]

    @property
    def title_uid(self) -> str:
        return hashlib.sha1(norm_title(self.title).encode()).hexdigest()[:16]


def norm_url(u: str) -> str:
    p = urlsplit(u.strip())
    q = "&".join(x for x in p.query.split("&") if x and not x.startswith(("utm_", "oc=", "ref=")))
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), q, ""))


_STOP = set("""a an the of to in on for and or with by at from as is are be after over amid its it this that
new says said will may could would vs der die das und mit für von im ein eine zu auf""".split())


def norm_title(t: str) -> str:
    t = re.sub(r"\s+-\s+[^-]{2,60}$", "", t)  # " - Reuters" am Ende entfernen
    t = re.sub(r"[^\w\s%.$€]", " ", t.lower())
    return " ".join(w for w in t.split() if w not in _STOP)


def title_tokens(t: str) -> set[str]:
    return set(norm_title(t).split())


def _clean(text: str) -> str:
    text = html.unescape(text or "")  # manche Feeds (EDGAR) sind doppelt maskiert
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _when(entry) -> datetime | None:
    for k in ("published_parsed", "updated_parsed"):
        v = entry.get(k)
        if v:
            return datetime.fromtimestamp(calendar.timegm(v), tz=timezone.utc)
    return None


def parse_feed(content: bytes, name: str, kind: str) -> list[NewsItem]:
    fp = feedparser.parse(content)
    items = []
    for e in fp.entries:
        title = _clean(e.get("title", ""))
        link = e.get("link", "")
        if not title or not link:
            continue
        publisher = ""
        src = e.get("source")
        if isinstance(src, dict):
            publisher = src.get("title", "")
        if kind == "aggregator" and not publisher:
            m = re.search(r"\s-\s([^-]{2,60})$", title)
            publisher = m.group(1).strip() if m else ""
        items.append(NewsItem(title=title, link=link, published=_when(e), source=name,
                              source_type=kind, summary=_clean(e.get("summary", ""))[:800],
                              publisher=publisher))
    return items


def fetch_feed(url: str, name: str, kind: str) -> list[NewsItem]:
    r = net.get(url)
    return parse_feed(r.content, name, kind)


def google_news_url(query: str) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"


def edgar_url(cik: str) -> str:
    return ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
            f"&CIK={cik}&type=8-K&dateb=&owner=include&count=10&output=atom")


def edgar_title(symbol: str, it: NewsItem) -> str:
    """Macht aus '8-K - Current report' einen aussagekräftigen Titel."""
    items = re.findall(r"Item (\d\.\d\d): ([^:]+?)(?=\s+Item \d|:|$)", it.summary)
    desc = "; ".join(f"{c} {d.strip()}" for c, d in items if c != "9.01") or it.title
    when = it.published.strftime("%Y-%m-%d %H:%M UTC") if it.published else ""
    return f"{symbol}: SEC-Pflichtmitteilung 8-K – {desc} (eingereicht {when})"


def collect(cfg: dict) -> tuple[list[NewsItem], dict[str, str | None]]:
    """Holt alle Quellen parallel. Rückgabe: Meldungen + Status je Quelle (None = ok, sonst Fehler)."""
    jobs: list[tuple[str, str, str, list[str]]] = []
    for f in cfg.get("feeds", []):
        jobs.append((f["url"], f["name"], f.get("type", "media"), []))
    for q in cfg.get("google_news_queries", []):
        jobs.append((google_news_url(q), f"Google News: {q}", "aggregator", []))
    for s in cfg.get("stocks", []):
        if s.get("cik"):
            jobs.append((edgar_url(s["cik"]), f"SEC EDGAR 8-K {s['symbol']}", "filing", [s["symbol"]]))

    status: dict[str, str | None] = {}
    items: list[NewsItem] = []

    def run(job):
        url, name, kind, tags = job
        try:
            got = fetch_feed(url, name, kind)
            for it in got:
                it.tags.extend(tags)
                if kind == "filing":
                    it.publisher = "SEC EDGAR"
                    it.title = edgar_title(name.split()[-1], it)
            return name, got, None
        except Exception as e:  # noqa: BLE001
            return name, [], f"{type(e).__name__}: {str(e)[:200]}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        for name, got, err in ex.map(run, jobs):
            status[name] = err
            items.extend(got)
    return items, status
