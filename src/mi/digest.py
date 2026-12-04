"""Regelmäßiger Marktüberblick (Standard: alle 15 Minuten während der US-Handelszeit).

Eine E-Mail mit allen Aktien und ETFs der Beobachtungsliste: Kurs, Veränderung seit dem letzten
Überblick, Trend je Zeitrahmen, technische Tendenz und die Marken, die über das nächste Szenario
entscheiden. Bewusst keine erfundenen Kursziele oder Wahrscheinlichkeiten.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from . import analysis, equities, state
from .emailer import Mail, fmt_time

NY = ZoneInfo("America/New_York")


def due(cfg: dict, st: dict, now: datetime) -> bool:
    d = cfg.get("digest", {})
    if not d.get("enabled"):
        return False
    if d.get("hours", "us_market") == "us_market":
        holidays = {str(h) for ev in cfg.get("briefings", {}).get("events", [])
                    if ev.get("market") == "New York" for h in ev.get("holidays", [])}
        local = now.astimezone(NY)
        if local.date().isoformat() in holidays or not equities.us_market_open(now):
            return False
        # erste Kerze abwarten; nach Handelsschluss nicht mehr
        mins = local.hour * 60 + local.minute
        if mins < 9 * 60 + 36 or mins >= 16 * 60 + 5:
            return False
    last = st.get("last_digest")
    return not last or now - state.parse(last) >= timedelta(minutes=d.get("interval_min", 15) - 2)


def _tendency(a: analysis.Assessment) -> tuple[str, int]:
    d = a.snaps.get("1d")
    w = a.snaps.get("1w")
    if a.direction > 0 and a.score >= 5:
        return "bullisch (mehrere Signale)", 2
    if a.direction < 0 and a.score >= 5:
        return "bärisch (mehrere Signale)", -2
    trends = [s.trend for s in (w, d) if s is not None]
    if trends and all(t == "aufwärts" for t in trends):
        return "leicht bullisch (Wochen- und Tagestrend aufwärts)", 1
    if trends and all(t == "abwärts" for t in trends):
        return "leicht bärisch (Wochen- und Tagestrend abwärts)", -1
    if a.direction > 0:
        return "leicht bullisch (einzelnes Signal)", 1
    if a.direction < 0:
        return "leicht bärisch (einzelnes Signal)", -1
    return "neutral (gemischte Signale)", 0


def _block(sym, name, q, a, last_px: dict, f) -> tuple[float, str]:
    if q is None or a is None:
        return 0.0, f"{name}: keine aktuellen Daten"
    tend, rank = _tendency(a)
    note = ""
    if "Näherung" in q.source:
        note = " (" + q.source.split("–")[-1].strip().replace(" als Näherung", "") + ")"
    daily_only = q.market_state == "Tageswert"
    prev = None if daily_only else last_px.get(sym)
    pct = lambda v: f"{v:+.2f} %".replace(".", ",")  # noqa: E731
    ch15 = f", seit letztem Überblick {pct((q.price / prev - 1) * 100)}" if prev else ""
    d = a.snaps.get("1d")
    day = ""
    if d is not None and not daily_only:
        df_close = d.close
        if np.isfinite(df_close) and df_close:
            day = f", ggü. letztem Tagesschluss {pct((q.price / df_close - 1) * 100)}"
    kind = "Echtzeit" if q.realtime else ("Tageswert" if q.delay_min == 0 and q.market_state != "geöffnet"
                                          else f"verzögert ~{q.delay_min} Min" if q.delay_min else "aktuell")
    trends = " | ".join(f"{analysis.TF_LABEL[tf]}: {a.snaps[tf].trend}"
                        for tf in ("1w", "1d", "4h", "1h", "15m") if tf in a.snaps and a.snaps[tf].fresh)
    rsi = f"RSI Tag {d.rsi:.0f}" if d is not None and np.isfinite(d.rsi) else ""
    if d is not None:
        px = q.price
        r = next((x for x in d.resistances if x > px), None)
        s = next((x for x in d.supports if x < px), None)
        marks = (f"Bullisch bestätigt über {f(r)}" if r else "kein Widerstand darüber im Zeitraum") + " · " + \
                (f"bärisch bestätigt unter {f(s)}" if s else "keine Unterstützung darunter im Zeitraum")
    else:
        marks = "keine Tagesdaten"
    sig = [x.text for x in a.signals][:2]
    lines = [f"{name}{note}: {f(q.price)} [{kind}, {fmt_time(q.ts)}]{day}{ch15}",
             f"   Tendenz: {tend}" + (f" – {rsi}" if rsi else ""),
             f"   Trend: {trends or 'keine frischen Daten'}",
             f"   Entscheidende Marken: {marks}"]
    if sig:
        lines.append("   Neue Signale: " + "; ".join(sig))
    return rank, "\n".join(lines)


def build(cfg: dict, st: dict, market: list, now: datetime) -> Mail:
    f = analysis.fmt
    last_px = st.get("digest_px", {})
    groups = [("Aktien", {s["symbol"] for s in cfg.get("stocks", [])}),
              ("ETFs (Indizes, Rohstoffe, Dollar) und Anleihen", {s["symbol"] for s in cfg.get("macro_assets", [])})]
    if cfg.get("digest", {}).get("include_crypto"):
        groups.append(("Krypto", {s["symbol"] for s in cfg.get("crypto", [])}))
    sections: list = []
    bull, bear, new_px = [], [], {}
    for title, syms in groups:
        rows = []
        for sym, name, ser, q, a in market:
            if sym not in syms:
                continue
            rank, txt = _block(sym, name, q, a, last_px, f)
            rows.append((-abs(rank), txt))
            if q is not None:
                new_px[sym] = q.price
            if rank == 2:
                bull.append(name)
            elif rank == -2:
                bear.append(name)
        if rows:
            sections.append((title, [t for _, t in sorted(rows, key=lambda r: r[0])]))
    summary = [f"Stand {fmt_time(now)}. Sortiert nach Stärke der technischen Tendenz.",
               f"Deutlich bullische Lage: {', '.join(bull) or 'keine'}",
               f"Deutlich bärische Lage: {', '.join(bear) or 'keine'}"]
    recent = [x for x in st.get("stories", []) if now - state.parse(x["ts"]) < timedelta(minutes=30)]
    if recent:
        summary.append("Neue Meldungen seit dem letzten Überblick: " +
                       "; ".join(f"[{x.get('level')}] {x['title']}" for x in recent[-5:]))
    sections.insert(0, ("Überblick", summary))
    sections.append(("So ist die Tendenz zu lesen", [
        "„Tendenz“ ist eine Zusammenfassung der technischen Indikatoren (Trend, RSI, MACD, Ausbrüche, Volumen) – "
        "KEINE Kursprognose. Kurse können sich jederzeit gegen die Tendenz bewegen, besonders bei Nachrichten.",
        "„Entscheidende Marken“: Erst ein Tagesschluss über dem Widerstand bzw. unter der Unterstützung bestätigt "
        "das jeweilige Szenario. Die Marken sind historische Wendepunkte, keine Kursziele.",
        "Indizes, Gold, Silber, Öl und Dollar werden über ETFs angenähert; die Kurse sind ETF-Preise, nicht "
        "Indexpunkte oder Preise pro Unze/Barrel. Die US-10J-Rendite ist ein Tageswert (FRED, 1 Tag verzögert).",
        "Kein Handelssignal, keine Anlageberatung. Häufigkeit und Umfang: Abschnitt „digest“ in config/watchlist.yaml.",
    ]))
    st["_digest_px_new"] = new_px
    berlin = now.astimezone(ZoneInfo("Europe/Berlin"))
    tag = f"{len(bull)}× bullisch, {len(bear)}× bärisch"
    return Mail(f"[MARKTÜBERBLICK] – {berlin:%H:%M} Uhr – {tag}", sections, kind="briefing")


def mark_sent(st: dict, now: datetime | None = None) -> None:
    st["last_digest"] = now.isoformat() if now else state.now_iso()
    st["digest_px"] = st.pop("_digest_px_new", {})
