"""Feste Markt-Briefings zur Eröffnung und 30 Minuten vor Schluss (London, New York).

Ein Briefing fasst zusammen: Kursstand der Beobachtungsliste (mit Zeitstempel und Quelle),
technische Lage, alle seit dem letzten Briefing gemeldeten Nachrichten und Marktkonstellationen.
Es werden keine Termine oder Ereignisse erfunden, die nicht aus den Datenquellen stammen.
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np

from . import analysis, scoring, state
from .emailer import Mail, fmt_time


def _parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def due(cfg: dict, st: dict, now: datetime) -> list[dict]:
    """Briefings, deren Zeitpunkt erreicht ist und die heute noch nicht versendet wurden."""
    b = cfg.get("briefings", {})
    if not b.get("enabled"):
        return []
    out = []
    sent = st.setdefault("briefings_sent", {})
    for ev in b.get("events", []):
        tz = ZoneInfo(ev["tz"])
        local = now.astimezone(tz)
        day = local.date()
        if local.weekday() >= 5 or day.isoformat() in set(map(str, ev.get("holidays", []))):
            continue
        t = _parse_hhmm(ev["time"])
        early = {str(k): v for k, v in (ev.get("early_close") or {}).items()}
        if ev["kind"] == "preclose" and day.isoformat() in early:
            close = datetime.combine(day, _parse_hhmm(early[day.isoformat()]), tz)
            at = close - timedelta(minutes=30)
        else:
            at = datetime.combine(day, t, tz)
        at = at + timedelta(minutes=ev.get("wait_min", 0))
        key = f"{day.isoformat()}:{ev['id']}"
        if key in sent:
            continue
        if at <= now < at + timedelta(minutes=b.get("max_late_min", 40)):
            out.append({**ev, "key": key, "at": at})
    return out


def mark_sent(st: dict, ev: dict) -> None:
    st.setdefault("briefings_sent", {})[ev["key"]] = state.now_iso()
    st["last_briefing"] = state.now_iso()


# ---------------------------------------------------------------- Inhalt
def _change(ser: dict, q, now: datetime) -> tuple[float, str]:
    """Veränderung in % und Bezug. Läuft der Handel, gegen den Vortagesschluss; sonst letzter Handelstag."""
    d = ser.get("1d")
    if d is None or q is None:
        return math.nan, ""
    df = analysis.completed(d.df, "1d", now)
    if len(df) < 2:
        return math.nan, ""
    closes = df["close"]
    if q.market_state in ("geöffnet", "24/7") and q.realtime:
        ref = closes.iloc[-1]
        label = "seit 0 Uhr UTC" if q.market_state == "24/7" else "ggü. Vortagesschluss"
        return (q.price / ref - 1) * 100, label
    return (closes.iloc[-1] / closes.iloc[-2] - 1) * 100, "letzter Handelstag"


def _row(sym, name, ser, q, a, now) -> tuple[float, str]:
    f = analysis.fmt
    ch, lbl = _change(ser, q, now)
    if q is None:
        return 0.0, f"{name}: keine aktuellen Daten"
    d = a.snaps.get("1d") if a else None
    tech = ""
    if d is not None:
        tech = f" | Tagestrend {d.trend}, RSI {d.rsi:.0f}" if np.isfinite(d.rsi) else f" | Tagestrend {d.trend}"
        if d.resistances and abs(d.resistances[0] / q.price - 1) < 0.015:
            tech += f", nahe Widerstand {f(d.resistances[0])}"
        if d.supports and abs(d.supports[0] / q.price - 1) < 0.015:
            tech += f", nahe Unterstützung {f(d.supports[0])}"
    note = ""
    if "Näherung" in q.source:
        note = " (" + q.source.split("–")[-1].strip().replace(" als Näherung", "") + ")"
    state_txt = "Echtzeit" if q.realtime else ("Tageswert" if q.delay_min == 0 else f"verzögert ~{q.delay_min} Min")
    if not np.isfinite(ch):
        chg = ""
    elif "Rendite" in name:
        bp = q.price * ch / (100 + ch) * 100  # Veränderung in Basispunkten
        chg = f" {bp:+.0f} Basispunkte {lbl}"
    else:
        chg = f" {ch:+.2f} % ".replace(".", ",") + lbl
    return (abs(ch) if np.isfinite(ch) else 0.0,
            f"{name}{note}: {f(q.price)}{chg} [{state_txt}, {fmt_time(q.ts)}]{tech}")


def build(ev: dict, cfg: dict, st: dict, market: list, now: datetime) -> Mail:
    since = state.parse(st["last_briefing"]) if st.get("last_briefing") else now - timedelta(hours=12)
    since = max(since, now - timedelta(hours=24))
    rows = []
    for sym, name, ser, q, a in market:
        rows.append(_row(sym, name, ser, q, a, now))
    groups = {"Aktien": {s["symbol"] for s in cfg.get("stocks", [])},
              "Indizes, Rohstoffe, Dollar, Anleihen": {s["symbol"] for s in cfg.get("macro_assets", [])},
              "Krypto": {s["symbol"] for s in cfg.get("crypto", [])}}
    by_sym = {m[0]: r for m, r in zip(market, rows)}
    sections: list[tuple[str, str | list[str]]] = []
    kind_txt = "eröffnet" if ev["kind"] == "open" else "schließt in 30 Minuten"
    sections.append(("Anlass", f"{ev['name']} – {fmt_time(ev['at'])}. Erstellt {fmt_time(now)}."))

    if ev["kind"] == "preclose":
        movers = sorted((r for r in rows), key=lambda r: -r[0])[:5]
        sections.append(("Größte Bewegungen der Beobachtungsliste", [r[1] for r in movers if r[0] > 0] or
                         ["Keine Kursdaten verfügbar"]))
    for title, syms in groups.items():
        lines = [by_sym[s][1] for s in by_sym if s in syms]
        if lines:
            sections.append((title, lines))

    # Nachrichten und Konstellationen seit dem letzten Briefing
    news = [x for x in st.get("stories", []) if state.parse(x["ts"]) > since]
    news.sort(key=lambda x: (-scoring.level_rank(x.get("level", "NIEDRIG")), x["ts"]))
    from .main import asset_names, measured_reaction
    names = asset_names(cfg)
    news_lines = []
    for x in news[:15]:
        line = (f"[{x.get('level', '?')}] {x['title']} – Einschätzung: {x.get('impact', 'Noch unklar')} – "
                f"{fmt_time(state.parse(x['ts']))}")
        pub = state.parse(x["published"]) if x.get("published") else None
        react = measured_reaction(st, x.get("effect_symbols") or x.get("assets", []), pub, names)
        if react:
            line += "\n   Gemessene Reaktion: " + "; ".join(react)
        if x.get("link"):
            line += f"\n   {x['link']}"
        news_lines.append(line)
    sections.append((f"Gemeldete Nachrichten seit {fmt_time(since)}",
                     news_lines or ["Keine Meldung ab Relevanz MITTEL in diesem Zeitraum."]))
    if len(news) > 15:
        sections[-1][1].append(f"… und {len(news) - 15} weitere (siehe einzelne Alert-E-Mails).")
    opps = [x for x in st.get("opp_log", []) if state.parse(x["ts"]) > since]
    sections.append(("Gemeldete Marktkonstellationen", [f"{x['title']} – {fmt_time(state.parse(x['ts']))}"
                                                         for x in opps] or ["Keine."]))
    hints = []
    if ev["market"] == "London":
        hints.append("Für die Londoner und europäischen Börsen liegen keine eigenen kostenlosen Echtzeitkurse vor; "
                     "Europa wird über den US-ETF EWG angenähert, der erst ab 15:30 Uhr deutscher Zeit handelt.")
    hints.append("Termine (Notenbank, Konjunkturdaten, Quartalszahlen) werden nur gemeldet, wenn eine Quelle sie "
                 "veröffentlicht – es gibt keinen automatischen Wirtschaftskalender.")
    hints.append("Feiertage und verkürzte Handelstage sind in config/watchlist.yaml hinterlegt (jährlich prüfen).")
    sections.append(("Hinweise", hints))
    return Mail(f"[MARKT-BRIEFING] – {ev['market']} {kind_txt} – {now.astimezone(ZoneInfo('Europe/Berlin')):%a %d.%m.%Y}"
                .replace("Mon", "Mo").replace("Tue", "Di").replace("Wed", "Mi").replace("Thu", "Do").replace("Fri", "Fr"),
                sections, kind="briefing")
