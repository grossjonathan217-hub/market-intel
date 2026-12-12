"""Regelmäßiger Marktüberblick (alle 15 Minuten im eingestellten Zeitfenster, nur die relevantesten Lagen).

Eine E-Mail mit allen Aktien und ETFs der Beobachtungsliste: Kurs, Veränderung seit dem letzten
Überblick, Trend je Zeitrahmen, technische Tendenz und die Marken, die über das nächste Szenario
entscheiden. Bewusst keine erfundenen Kursziele oder Wahrscheinlichkeiten.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from . import analysis, chance, state
from .emailer import Mail, fmt_time

NY = ZoneInfo("America/New_York")


BERLIN = ZoneInfo("Europe/Berlin")


def _window(spec: str) -> tuple[int, int]:
    a, b = spec.split("-")
    return tuple(int(x.split(":")[0]) * 60 + int(x.split(":")[1]) for x in (a, b))  # type: ignore[return-value]


def due(cfg: dict, st: dict, now: datetime) -> bool:
    """Fällig im eingestellten Zeitfenster (deutsche Zeit), Mo–Fr, nicht an US-Börsenfeiertagen."""
    d = cfg.get("digest", {})
    if not d.get("enabled"):
        return False
    local = now.astimezone(BERLIN)
    if local.weekday() >= 5:
        return False
    holidays = {str(h) for ev in cfg.get("briefings", {}).get("events", [])
                if ev.get("market") == "New York" for h in ev.get("holidays", [])}
    if now.astimezone(NY).date().isoformat() in holidays:
        return False
    lo, hi = _window(d.get("window", "15:00-21:00"))
    mins = local.hour * 60 + local.minute
    if not lo <= mins <= hi:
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


def relevance(a: analysis.Assessment | None, q, prev_px: float | None) -> tuple[float, list[str]]:
    """Wie wichtig ist die Lage gerade? Punkte aus Signalstärke, Tagesbewegung und Nähe zu einer Entscheidungsmarke."""
    if a is None or q is None:
        return 0.0, []
    why, pts = [], 0.0
    if a.direction != 0 and a.score > 0:
        pts += a.score
        why.append(f"{len(a.categories)} Signal-Kategorie(n), Stärke {a.score:.1f}".replace(".", ","))
    d = a.snaps.get("1d")
    if d is not None and q.market_state != "Tageswert" and np.isfinite(d.close) and d.close:
        day = (q.price / d.close - 1) * 100
        if abs(day) >= 3:
            pts += 3
            why.append(f"starke Tagesbewegung {day:+.1f} %".replace(".", ","))
        elif abs(day) >= 1.5:
            pts += 1.5
            why.append(f"deutliche Tagesbewegung {day:+.1f} %".replace(".", ","))
        if np.isfinite(d.atr) and d.atr > 0:
            near = [x for x in d.supports + d.resistances if abs(x - q.price) <= 0.3 * d.atr]
            if near:
                pts += 1
                why.append(f"Kurs direkt an Entscheidungsmarke {analysis.fmt(near[0])}")
    if prev_px and q.market_state != "Tageswert":
        mv = (q.price / prev_px - 1) * 100
        if abs(mv) >= 1:
            pts += 1.5
            why.append(f"{mv:+.1f} % seit letzter Prüfung".replace(".", ","))
    return pts, why


def build(cfg: dict, st: dict, market: list, now: datetime) -> Mail | None:
    """Nur die relevantesten Lagen; None, wenn nichts Neues und Wichtiges vorliegt."""
    f = analysis.fmt
    dcfg = cfg.get("digest", {})
    last_px = st.get("digest_px", {})
    seen = st.setdefault("digest_seen", {})
    syms = {s["symbol"] for s in cfg.get("stocks", [])} | {s["symbol"] for s in cfg.get("macro_assets", [])}
    if dcfg.get("include_crypto"):
        syms |= {s["symbol"] for s in cfg.get("crypto", [])}
    cands, new_px, missing = [], {}, []
    for sym, name, ser, q, a in market:
        if sym not in syms:
            continue
        if q is None or a is None:
            missing.append(name)
            continue
        new_px[sym] = q.price
        pts, why = relevance(a, q, last_px.get(sym))
        if pts < dcfg.get("min_relevance", 3):
            continue
        mc = dcfg.get("min_chance")
        if mc:
            cl = chance.load_closes(sym)
            cr = chance.compute(cl, q.price if q.market_state in ("geöffnet", "24/7") else None) if cl is not None else []
            p5 = next((r.p_up for r in cr if r.horizon == 5), None)
            if p5 is None or max(p5, 1 - p5) < mc or abs(_tendency(a)[1]) < 1 \
                    or (_tendency(a)[1] > 0) != (p5 > 0.5):
                continue  # keine klare, übereinstimmende Tendenz
        key = f"{a.direction}|" + "|".join(sorted(x.text for x in a.signals))
        old = seen.get(sym)
        if old and old["key"] == key and now - state.parse(old["ts"]) < timedelta(hours=dcfg.get("repeat_hours", 3)) \
                and abs(q.price / old["px"] - 1) < 0.01:
            continue  # unveränderte Lage – nicht wiederholen
        cands.append((pts, sym, name, q, a, why, key))
    cands.sort(key=lambda c: -c[0])
    cands = cands[:dcfg.get("max_items", 5)]
    st["_digest_px_new"] = new_px
    if not cands:
        return None
    items = []
    for pts, sym, name, q, a, why, key in cands:
        _, txt = _block(sym, name, q, a, last_px, f)
        cl = chance.load_closes(sym)
        live = q.price if q.market_state in ("geöffnet", "24/7") else None
        cr = chance.compute(cl, live) if cl is not None else []
        ctxt = ("\n   Chancenrate: " + " · ".join(
            f"{'morgen' if r.horizon == 1 else f'{r.horizon} Tage'} steigend {chance.pct(r.p_up)} ({chance.label(r.p_up)})"
            for r in cr) + f" – {cr[-1].n} vergleichbare Fälle, Normalwert {chance.pct(cr[-1].base)}") if cr else ""
        items.append(txt + ctxt + "\n   Warum relevant: " + "; ".join(why))
        seen[sym] = {"key": key, "ts": now.isoformat(), "px": q.price}
    local = now.astimezone(BERLIN)
    head = "Die relevanteste Lage" if len(items) == 1 else f"Die {len(items)} relevantesten Lagen, nach Wichtigkeit sortiert"
    summary = [f"Stand {fmt_time(now)}. {head}. Unveränderte Lagen werden nicht wiederholt."]
    if local.hour * 60 + local.minute < 15 * 60 + 30:
        summary.append("Vor US-Börseneröffnung (15:30 Uhr): Aktien- und ETF-Kurse sind Schlusskurse vom Vortag.")
    if missing:
        summary.append(f"Ohne aktuelle Daten: {', '.join(missing)}")
    recent = [x for x in st.get("stories", []) if now - state.parse(x["ts"]) < timedelta(minutes=30)]
    if recent:
        summary.append("Neue Meldungen der letzten 30 Min: " +
                       "; ".join(f"[{x.get('level')}] {x['title']}" for x in recent[-3:]))
    sections = [("Überblick", summary), ("Relevanteste Lagen", items), ("So ist die Tendenz zu lesen", [
        "„Tendenz“ fasst die technischen Indikatoren zusammen – KEINE Kursprognose. Kurse können sich jederzeit "
        "gegen die Tendenz bewegen, besonders bei Nachrichten.",
        "„Chancenrate“: wie oft der Kurs in der Vergangenheit bei vergleichbarer Lage danach höher stand – gemessene "
        "Häufigkeit, keine sichere Vorhersage; Nachrichten sind darin nicht enthalten.",
        "„Entscheidende Marken“ sind historische Wendepunkte, keine Kursziele: erst ein Tagesschluss darüber bzw. "
        "darunter bestätigt das Szenario.",
        "Indizes und Rohstoffe über ETFs angenähert (ETF-Preise, keine Indexpunkte/Unzenpreise). "
        "Kein Handelssignal, keine Anlageberatung. Einstellungen: Abschnitt „digest“ in config/watchlist.yaml.",
    ])]
    names = ", ".join(c[2] for c in cands)
    return Mail(f"[MARKTÜBERBLICK] – {local:%H:%M} Uhr – {names}", sections, kind="briefing")


def mark_sent(st: dict, now: datetime | None = None) -> None:
    st["last_digest"] = now.isoformat() if now else state.now_iso()
    st["digest_px"] = st.pop("_digest_px_new", {})
