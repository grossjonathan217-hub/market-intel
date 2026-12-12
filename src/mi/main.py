"""Ablaufsteuerung: News-Scan, Marktanalyse, Ausfallüberwachung, E-Mail-Versand."""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import analysis, briefing, chance, digest, emailer, equities, llm, news, prices, scoring, state
from .emailer import Mail, fmt_time

log = logging.getLogger("mi")
ROOT = Path(__file__).resolve().parents[2]


def load_cfg() -> dict:
    p = Path(os.environ.get("MI_CONFIG", ROOT / "config" / "watchlist.yaml"))
    return yaml.safe_load(p.read_text())


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


GENERIC_CATS = {"Großvolumen", "Auftrag", "Analysten", "Produkt", "Kooperation"}


def same_topic(rs, other) -> bool:
    """Gleicher beobachteter Markt + gleiches inhaltliches Thema = vermutlich gleiche Story."""
    a = set(rs.assets)
    b = set(other.assets if hasattr(other, "assets") else other.get("assets", []))
    ca = set(rs.categories) - GENERIC_CATS
    cb = set(other.categories if hasattr(other, "categories") else other.get("categories", [])) - GENERIC_CATS
    return bool(a & b) and bool(ca & cb)


def numbers(t: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?%?", t))


# ======================================================================= Gesundheit
def health_update(st: dict, name: str, err: str | None) -> None:
    h = st["health"].setdefault(name, {"fail": 0, "last_ok": None, "alerted": False, "last_err": None})
    if err is None:
        h["fail"] = 0
        h["last_ok"] = state.now_iso()
    else:
        h["fail"] += 1
        h["last_err"] = err[:300]


def health_mails(st: dict, threshold: int) -> list[Mail]:
    down, recovered = [], []
    for name, h in st["health"].items():
        if h["fail"] >= threshold and not h["alerted"]:
            down.append(f"{name}: seit {h['fail']} Läufen fehlerhaft – letzter Erfolg: "
                        f"{fmt_time(state.parse(h['last_ok'])) if h['last_ok'] else 'nie'} – Fehler: {h['last_err']}")
            h["alerted"] = True
        elif h["fail"] == 0 and h["alerted"]:
            recovered.append(name)
            h["alerted"] = False
    mails = []
    if down:
        mails.append(Mail("[SYSTEM ALERT] – Datenquelle(n) ausgefallen", [
            ("Betroffene Quellen", down),
            ("Auswirkung", "Für diese Quellen werden aktuell keine Nachrichten bzw. Kurse ausgewertet. "
                           "Alle anderen Quellen laufen weiter. Das System versucht es bei jedem Lauf erneut."),
            ("Zeitpunkt", fmt_time(datetime.now(timezone.utc))),
        ], kind="system"))
    if recovered:
        mails.append(Mail("[SYSTEM] – Datenquelle(n) wieder verfügbar", [
            ("Wieder erreichbar", recovered), ("Zeitpunkt", fmt_time(datetime.now(timezone.utc)))], kind="system"))
    return mails


# ======================================================================= News
# Typische Wirkungsmuster je Thema (kostenloser Fallback ohne KI; allgemeine Erfahrungswerte,
# ausdrücklich keine Analyse der konkreten Meldung)
TYPICAL_EFFECTS = {
    "Gewinnwarnung": "Negativ für das betroffene Unternehmen; oft auch Druck auf Branchenwerte.",
    "Prognose": "Eine angehobene Prognose wirkt meist positiv auf das Unternehmen.",
    "Quartalszahlen": "Richtung hängt vom Vergleich mit den Erwartungen und vom Ausblick ab – noch unklar.",
    "Übernahme": "Für das Übernahmeziel meist positiv; für den Käufer gemischt (Preis, Finanzierung).",
    "Zinsentscheid": "Höhere/unerwartet straffe Zinsen belasten meist Technologieaktien und Krypto und stützen den "
                     "Dollar; Zinssenkungen wirken umgekehrt. Entscheidend ist die Abweichung von den Erwartungen.",
    "Notenbank": "Aussagen der Notenbank verschieben Zinserwartungen: straffer = Belastung für Tech/Krypto, "
                 "lockerer = Unterstützung.",
    "Inflation": "Höher als erwartet belastet meist Anleihen, Tech und Krypto und stützt den Dollar; niedriger umgekehrt.",
    "Arbeitsmarkt": "Sehr starke Daten senken Zinssenkungshoffnungen (Belastung für Tech/Anleihen); schwache Daten umgekehrt, "
                    "sofern keine Rezessionssorgen entstehen.",
    "Exportkontrolle": "Meist negativ für betroffene Chipkonzerne (z. B. NVIDIA, AMD, Broadcom).",
    "Handelskonflikt": "Meist Belastung für Aktien und Export-/Technologiewerte; Gold oft gesucht.",
    "Geopolitik": "Risikoscheu: Gold und Öl oft fester, Aktien und Krypto eher schwächer.",
    "Sicherheitsvorfall": "Negativ für die betroffene Kryptowährung/Plattform, teils für den Gesamtmarkt.",
    "ETF": "Zulassungen und Zuflüsse sind meist positiv für die betroffene Kryptowährung.",
    "Krypto-Regulierung": "Klare, freundliche Regeln wirken positiv; Verbote/Klagen negativ.",
    "Institutionelle Investition": "Käufe wirken meist stützend, Verkäufe belastend für die Kryptowährung.",
    "Entlassungen": "Gemischt: Kostensenkung kann positiv gesehen werden, kann aber auf Schwäche hinweisen.",
    "Management": "Richtung meist unklar; abrupte Abgänge werden eher negativ aufgenommen.",
    "Regulierung/Recht": "Tendenziell belastend für das betroffene Unternehmen; Ausmaß hängt vom Verfahren ab.",
    "Politik/Anhörung": "Tendenziell belastend (Regulierungsrisiko), Ausmaß meist unklar.",
    "Reputation": "Tendenziell belastend, häufig nur kurzfristig.",
    "Kritisches Ereignis": "Deutlich negativ für das betroffene Unternehmen.",
    "Andere Notenbank": "Für die beobachteten Märkte meist nur indirekt relevant.",
}


def typical_effects(rule: scoring.RuleScore) -> list[str]:
    out = []
    for c in rule.categories:
        base = c.split(":")[0] if not c.startswith("8-K") else None
        if base and base in TYPICAL_EFFECTS:
            out.append(f"{c}: {TYPICAL_EFFECTS[base]}")
    return out


def record_prices(st: dict, assets: list, now: datetime) -> None:
    """Merkt sich bei jedem Marktlauf den Kurs je Markt (48 h), um Reaktionen auf Nachrichten zu messen."""
    px = st.setdefault("px", {})
    cut = now - timedelta(hours=48)
    for sym, _name, _ser, q, *_ in assets:
        if q is None or not (q.realtime or q.market_state == "24/7"):
            continue
        hist = [x for x in px.get(sym, []) if state.parse(x[0]) > cut]
        ts = q.ts.isoformat(timespec="seconds")
        if not hist or hist[-1][0] != ts:
            hist.append([ts, round(q.price, 6)])
        px[sym] = hist


def measured_reaction(st: dict, symbols: list[str], published: datetime | None, names: dict) -> list[str]:
    """Kursveränderung seit Veröffentlichung, gemessen aus gespeicherten Kursen (keine Prognose)."""
    if not published:
        return []
    out = []
    for sym in symbols:
        hist = st.get("px", {}).get(sym, [])
        before = [x for x in hist if state.parse(x[0]) <= published]
        after = [x for x in hist if state.parse(x[0]) > published]
        label = names.get(sym, sym)
        if not before or not after:
            out.append(f"{label}: noch nicht messbar (Meldung zu frisch oder Markt seitdem geschlossen)")
            continue
        p0, p1 = before[-1][1], after[-1][1]
        mins = (state.parse(after[-1][0]) - published).total_seconds() / 60
        span = f"{mins / 60:.1f} Std".replace(".", ",") if mins >= 90 else f"{mins:.0f} Min"
        out.append(f"{label}: {(p1 / p0 - 1) * 100:+.2f} % in {span} seit Veröffentlichung".replace(".", ",", 1)
                   + f" ({analysis.fmt(p0)} → {analysis.fmt(p1)})")
    return out


def asset_names(cfg: dict) -> dict:
    return {a["symbol"]: a["name"] for g in ("stocks", "crypto", "macro_assets") for a in cfg.get(g, [])}


def effect_symbols(ai: dict | None, rule: scoring.RuleScore, cfg: dict) -> list[str]:
    syms = list(rule.assets)
    for e in (ai or {}).get("market_effects", []):
        for s_ in scoring.match_assets(e.get("market", ""), cfg):
            if s_ not in syms:
                syms.append(s_)
    if not syms:
        cats = " ".join(rule.categories)
        if re.search(r"Krypto|ETF|Sicherheitsvorfall|Institutionelle", cats):
            syms = ["BTC"]
        elif re.search(r"Zins|Notenbank|Inflation|Arbeitsmarkt|Konjunktur|Anleihen|Handel|Geopolitik|Markt", cats):
            syms = ["^GSPC", "^NDX"]
    return syms[:5]


def live_prices(st: dict) -> dict:
    """Letzter gespeicherter Echtzeit-Kurs je Markt (nur wenn jünger als 30 Min)."""
    out, now = {}, datetime.now(timezone.utc)
    for sym, hist in st.get("px", {}).items():
        if hist and now - state.parse(hist[-1][0]) < timedelta(minutes=30):
            out[sym] = hist[-1][1]
    return out


DIR_TXT = {1: "POSITIV", -1: "NEGATIV", 0: "UNKLAR"}


def news_mail(it: news.NewsItem, level: str, rule: scoring.RuleScore, ai: dict | None,
              update_of: str | None, reaction: list[str] | None = None,
              chances: list[str] | None = None) -> Mail:
    asset = (ai or {}).get("asset_label") or ", ".join(rule.assets) or (rule.categories[0] if rule.categories else "Markt")
    prefix = "[MARKET ALERT – UPDATE]" if update_of else "[MARKET ALERT]"
    subject = f"{prefix} – {asset} – {level}"
    pub = fmt_time(it.published)
    origin = it.publisher or it.source
    srcline = [f"Medium/Quelle: {origin} ({'offizielle Primärquelle' if it.source_type in ('primary', 'filing') else 'Medienbericht' if it.source_type == 'media' else 'über Nachrichten-Aggregator'})",
               f"Link: {it.link}", f"Veröffentlicht: {pub}", f"Erkannt: {fmt_time(datetime.now(timezone.utc))}"]
    if ai:
        rumor = " ⚠ Unbestätigt / Gerücht." if ai.get("is_rumor") else ""
        sections = [
            ("1. Nachricht", f"{ai['what_happened']}{rumor}\nOriginal-Schlagzeile: „{it.title}“"),
            ("2. Hintergrund (Einordnung, keine Quellenaussage)", ai["background"]),
            ("3. Mögliche Marktauswirkung (KI-Einschätzung, keine Prognose)",
             [f"Gesamt: {ai['impact']} – {ai['impact_explanation']}"] +
             [f"{e['market']}: {e['direction']} – {e['reason']}" for e in ai.get("market_effects", [])]),
            ("4. Relevanz", level),
            ("5. Zeithorizont", ai["horizon"]),
            ("6. Quelle", srcline),
            ("7. Faktenprüfung", [f"Bestätigt (laut Quelle): {c}" for c in ai.get("confirmed", [])] +
             [f"Unklar: {u}" for u in ai.get("unclear", [])] or ["Keine Angaben"]),
        ]
        if update_of:
            sections.insert(1, ("Update zu früherer Meldung", f"Bisher gemeldet: „{update_of}“\nNeu: {ai.get('update_note', '')}"))
    else:
        sections = [
            ("1. Nachricht", f"„{it.title}“" + (f"\n{it.summary[:500]}" if it.summary and
                                                news.norm_title(it.summary)[:40] not in news.norm_title(it.title) else "")),
            ("2. Hintergrund", "Automatisch erkannte Themen: " + (", ".join(rule.categories) or "–")
             + ". Betroffene beobachtete Märkte: " + (", ".join(rule.assets) or "keine direkt") + "."),
            ("3. Mögliche Marktauswirkung", [_headline_dir_line(it.title)] + typical_effects(rule)),
            ("4. Relevanz", f"{level} (regelbasiert, Punktzahl {rule.score})"),
            ("5. Zeithorizont", "Kurzfristig (Neuigkeit) – Einordnung bitte anhand der Quelle prüfen."),
            ("6. Quelle", srcline),
            ("7. Faktenprüfung", ["Bestätigt ist nur die oben zitierte Schlagzeile der genannten Quelle.",
                                  "Inhaltliche Details wurden nicht automatisch geprüft."]),
        ]
        if update_of:
            sections.insert(1, ("Update zu früherer Meldung", f"Bisher gemeldet: „{update_of}“"))
    if chances:
        sections.insert(3, ("Chancenrate der betroffenen Märkte (aus der Kursgeschichte gemessen)",
                            chances + [chance.NOTE]))
    if reaction:
        sections.insert(4, ("Bisherige Kursreaktion (gemessen)", reaction))
    return Mail(subject, sections, kind="news")


def _headline_dir_line(title: str) -> str:
    d, words = scoring.headline_direction(title)
    if d == 0:
        return ("Richtung: UNKLAR – die Schlagzeile enthält keine eindeutig positiven oder negativen Signalwörter"
                + (f" (gemischt: {', '.join(words)})" if words else "") + ". Orientierung bietet die Chancenrate unten.")
    return (f"Richtung: {DIR_TXT[d]} – laut Schlagzeile (Signalwörter: {', '.join(words[:3])}). "
            "Automatische Wortauswertung, keine inhaltliche Analyse.")


def run_news(cfg: dict, st: dict, sender: emailer.Sender, budget: int, first_run: bool) -> int:
    s = cfg["settings"]
    items, status = news.collect(cfg)
    for name, err in status.items():
        health_update(st, name, err)
    now = datetime.now(timezone.utc)
    max_age = timedelta(hours=s.get("news_max_age_hours", 6))
    fresh: list[tuple[news.NewsItem, scoring.RuleScore]] = []
    for it in items:
        if it.uid in st["seen"] or it.title_uid in st["seen_titles"]:
            continue
        if first_run or (it.published and now - it.published > max_age) or (it.published and it.published > now + timedelta(hours=1)):
            st["seen"][it.uid] = state.now_iso()
            st["seen_titles"][it.title_uid] = state.now_iso()
            continue
        fresh.append((it, scoring.score_item(it, cfg)))
    log.info("News: %d Meldungen gesamt, %d neu", len(items), len(fresh))

    # Gleiches Ereignis aus mehreren Quellen im selben Lauf: beste Quelle behalten
    pref = {"primary": 3, "filing": 3, "media": 2, "aggregator": 1}
    fresh.sort(key=lambda x: (x[1].score, pref.get(x[0].source_type, 0)), reverse=True)
    clusters: list[tuple[news.NewsItem, scoring.RuleScore, set]] = []
    for it, rs in fresh:
        tok = news.title_tokens(it.title)
        if any(jaccard(tok, c[2]) >= 0.5 or same_topic(rs, c[1]) for c in clusters):
            st["seen"][it.uid] = state.now_iso()
            st["seen_titles"][it.title_uid] = state.now_iso()
            continue
        clusters.append((it, rs, tok))

    min_rank = scoring.level_rank(s.get("min_news_relevance", "MITTEL"))
    use_llm = llm.enabled()
    sent = 0
    for it, rs, tok in clusters:
        recent = [x for x in st["stories"] if now - state.parse(x["ts"]) < timedelta(hours=72)]
        ranked = sorted(((jaccard(tok, set(x["tokens"])), x) for x in recent), key=lambda p: p[0], reverse=True)
        similar = [x for sc, x in ranked if sc >= 0.35 or (
            now - state.parse(x["ts"]) < timedelta(hours=24) and same_topic(rs, x))][:5]
        ai = None
        if use_llm and (rs.score >= s.get("llm_prefilter_score", 2) or it.source_type in ("primary", "filing")) and not rs.noise:
            try:
                today = st["llm_usage"].get(now.strftime("%Y-%m-%d"), {})
                if today.get("calls", 0) >= s.get("llm_max_per_day", 800):
                    ai = None  # Tageslimit des kostenlosen Plans schonen
                else:
                    ai = llm.analyze(it, rs, [x["title"] for x in similar], s.get("llm_model", "claude-opus-5-5"), s)
            except Exception as e:  # noqa: BLE001 – z. B. ungültiger Schlüssel
                health_update(st, "KI-Bewertung", f"{type(e).__name__}: {e}")
                use_llm = False
            else:
                health_update(st, "KI-Bewertung", None)
            if ai:
                u = st["llm_usage"].setdefault(now.strftime("%Y-%m-%d"), {"in": 0, "out": 0, "calls": 0})
                u["in"] += ai["_usage"]["in"]; u["out"] += ai["_usage"]["out"]; u["calls"] += 1
        update_of = None
        if ai:
            level = ai["relevance"]
            if ai["same_story_as_previous"] and similar:
                if not ai["material_update"]:
                    level = "NIEDRIG"
                else:
                    update_of = similar[0]["title"]
        else:
            level = rs.level
            if similar:
                strong = [x for x in similar if jaccard(tok, set(x["tokens"])) >= 0.5]
                if strong and numbers(it.title) - numbers(strong[0]["title"]) and not rs.noise:
                    update_of = strong[0]["title"]
                elif it.source_type in ("primary", "filing") and not any(
                        x.get("primary") for x in similar):
                    update_of = similar[0]["title"]  # offizielle Bestätigung eines Medienberichts
                else:
                    level = "NIEDRIG"
        clear = True
        if s.get("require_clear_direction") and level != "KRITISCH":
            clear = ((ai or {}).get("impact") in ("Positiv", "Negativ")) if ai else \
                scoring.headline_direction(it.title)[0] != 0
        if scoring.level_rank(level) < min_rank or not clear:
            st["seen"][it.uid] = state.now_iso()
            st["seen_titles"][it.title_uid] = state.now_iso()
            continue
        if sent >= budget:
            log.info("E-Mail-Limit für diesen Lauf erreicht – Rest folgt im nächsten Lauf")
            break  # nicht als gesehen markieren -> nächster Lauf
        syms = effect_symbols(ai, rs, cfg)
        reaction = None
        if it.published and now - it.published > timedelta(minutes=20):
            reaction = measured_reaction(st, syms, it.published, asset_names(cfg))
        try:
            chances = chance.for_symbols(syms[:3], asset_names(cfg), live_prices(st))
        except Exception as e:  # noqa: BLE001
            log.warning("Chancenrate fehlgeschlagen: %s", e)
            chances = None
        if sender.send(news_mail(it, level, rs, ai, update_of, reaction, chances)):
            sent += 1
            st["seen"][it.uid] = state.now_iso()
            st["seen_titles"][it.title_uid] = state.now_iso()
            st["stories"].append({"title": it.title, "tokens": sorted(tok), "ts": state.now_iso(),
                                  "assets": rs.assets, "level": level, "categories": rs.categories,
                                  "primary": it.source_type in ("primary", "filing"),
                                  "impact": (ai or {}).get("impact", "Noch unklar"), "link": it.link,
                                  "effect_symbols": syms,
                                  "published": it.published.isoformat() if it.published else state.now_iso()})
    return sent


# ======================================================================= Markt
def opp_mail(a: analysis.Assessment, cfg: dict, st: dict) -> Mail:
    f = analysis.fmt
    dir_txt = "BULLISCH" if a.direction > 0 else "BÄRISCH"
    q = a.quote
    d = a.snaps.get("1d")
    if q:
        delay = ("Echtzeit" if q.realtime else
                 f"verzögert, ca. {q.delay_min} Min" if q.delay_min else "Schluss-/Tageswert")
        price_txt = (f"{f(q.price)} – Stand {fmt_time(q.ts)} ({delay}; Alter beim Abruf "
                     f"{q.age_min():.0f} Min; Markt: {q.market_state})")
    else:
        price_txt = f"{f(d.close)} (letzter Tagesschluss {d.ts:%d.%m.%Y}) – kein aktueller Kurs verfügbar" if d else "n/v"
    srcs = sorted({f"{v}" for v in a.sources.values()})
    rows = []
    for tf in ("1w", "1d", "4h", "1h", "15m"):
        s = a.snaps.get(tf)
        if not s:
            continue
        stale = "" if s.fresh else " [nicht aktuell]"
        rows.append(f"{analysis.TF_LABEL[tf]}{stale}: Trend {s.trend}, RSI {s.rsi:.0f}, MACD {f(s.macd)} / Signal "
                    f"{f(s.macd_signal)}, EMA20 {f(s.ema20)}, EMA50 {f(s.ema50)}"
                    + (f", SMA200 {f(s.sma200)}" if tf == "1d" else "")
                    + (f", VWAP {f(s.vwap)}" if tf in ("1h", "15m") else "")
                    + (f", ATR {f(s.atr)}" if tf == "1d" else "")
                    + (f", Rel. Volumen {s.relvol:.1f}×" if s.relvol == s.relvol else ""))
    sc = analysis.scenarios(a)
    lv = [f"Unterstützungen (historische Wendepunkte): {', '.join(f(x) for x in d.supports) or 'keine im Zeitraum'}",
          f"Widerstände (historische Wendepunkte): {', '.join(f(x) for x in d.resistances) or 'keine im Zeitraum'}",
          f"Bollinger-Bänder (Tag): {f(d.bb_lower)} – {f(d.bb_upper)}"] if d else ["Keine Tagesdaten"]
    now = datetime.now(timezone.utc)
    related = [x for x in st["stories"] if a.symbol in x.get("assets", [])
               and now - state.parse(x["ts"]) < timedelta(hours=24)]
    triggers = [f"Nachricht ({x['impact']}): {x['title']}" for x in related[-3:]] or [
        "Keine als relevant gemeldete Nachricht zu diesem Markt in den letzten 24 h – Bewegung primär technisch."]
    sections = [
        ("1. Markt", f"{a.name} ({a.symbol})"),
        ("2. Aktueller Kurs und Zeitstempel", price_txt),
        ("3. Datenquelle", srcs + [n for n in a.data_notes]),
        ("4. Technische Marktsituation", [s.text for s in a.signals if s.direction == a.direction] +
         [f"Gegensignal: {s.text}" for s in a.signals if s.direction == -a.direction] +
         ([f"Signalstärke {a.score:.1f} aus {len(a.categories)} unabhängigen Kategorien: {', '.join(a.categories)}"]
          if a.signals else ["Aktuell keine frischen technischen Signale (kein Ausbruch, keine Kreuzung, kein Extrem)."])),
        ("5. RSI, MACD und gleitende Durchschnitte", rows),
        ("6. Unterstützungen und Widerstände", lv),
        ("7. Bullisches Szenario", sc.get("bull", "n/v")),
        ("8. Bärisches Szenario", sc.get("bear", "n/v")),
        ("Neutrales Szenario", sc.get("neutral", "n/v")),
        ("9. Mögliche analytische Entry-Bereiche", sc.get("entry", "Kein klar abgrenzbarer Bereich.")),
        ("Chancenrate (aus der Kursgeschichte gemessen)", _chance_lines(a) + [chance.NOTE]),
        ("Mögliche Auslöser", triggers),
        ("10. Risiken und Unsicherheiten", sc.get("risks", "")),
        ("11. Ungültig, wenn …", sc.get("invalid", "n/v")),
    ]
    return Mail(f"[MARKET OPPORTUNITY] – {a.name} ({a.symbol}) – {dir_txt}", sections, kind="opportunity")


def _chance_lines(a: analysis.Assessment) -> list[str]:
    c = chance.load_closes(a.symbol)
    if c is None:
        return ["Noch keine gespeicherte Kurshistorie."]
    live = a.quote.price if a.quote and a.quote.market_state in ("geöffnet", "24/7") else None
    return chance.lines(a.name, chance.compute(c, live))


def run_market(cfg: dict, st: dict, sender: emailer.Sender, budget: int, first_run: bool,
               collect: list | None = None) -> int:
    s = cfg["settings"]
    now = datetime.now(timezone.utc)
    bench_df = None
    assets: list[tuple[str, str, dict, prices.Quote | None]] = []
    providers: dict[str, dict] = {}

    def track(name: str, ok: bool, errs: list[str]) -> None:
        p = providers.setdefault(name, {"ok": False, "errs": []})
        p["ok"] |= ok
        p["errs"] += errs

    use_td = equities.td_enabled()
    for grp in ("macro_assets", "stocks"):
        for a in cfg.get(grp, []):
            if a.get("fred"):
                ser, q, errs = equities.load_fred_asset(a["fred"])
                track("Kurse: FRED (Anleihen)", bool(ser), errs)
            elif use_td:
                ser, q, errs = equities.load_td_asset(a.get("td", a["symbol"]), a.get("td_note", ""), now)
                track("Kurse: Twelve Data (Aktien/ETFs)", "1d" in ser, errs)
            else:
                ser, q, errs = prices.load_yahoo_asset(a["symbol"])
                track("Kurse: Yahoo Finance", bool(ser), errs)
                time.sleep(0.4)
            assets.append((a["symbol"], a["name"], ser, q))
            if a["symbol"] == cfg.get("benchmark") and "1d" in ser:
                bench_df = ser["1d"].df
    for a in cfg.get("crypto", []):
        ser, q, errs = prices.load_crypto_asset(a["coinbase"], a.get("yahoo"))
        track("Kurse: Coinbase (Krypto)", "5m" in ser, [e for e in errs if "-USD 5m" in e or "-USD 1h" in e])
        assets.append((a["symbol"], a["name"], ser, q))
    for name, p in providers.items():
        health_update(st, name, None if p["ok"] else ("; ".join(p["errs"][:3]) or "keine Daten"))
    record_prices(st, assets, now)
    for sym, _n, ser, _q in assets:
        if "1d" in ser:
            chance.save_closes(sym, analysis.completed(ser["1d"].df, "1d", now))
    if use_td:
        st["health"].pop("Kurse: Yahoo Finance", None)  # nicht mehr verwendet
    if not use_td and "TWELVEDATA_API_KEY" not in os.environ:
        log.warning("Kein TWELVEDATA_API_KEY – Aktien/ETFs über Yahoo (wird von Cloud-Servern oft gesperrt)")
    # veraltete Kurse erkennen (Aktien während der Handelszeit)
    stale = [sym for sym, _, _, q in assets if q and q.market_state == "geöffnet"
             and q.age_min() > 30 + (q.delay_min if "Yahoo" in q.source else 0)]
    health_update(st, "Kurse: Aktualität", None if not stale else f"Veraltete Kurse trotz offenem Markt: {', '.join(stale)}")

    sent = 0
    cooldown = timedelta(hours=s.get("opportunity_cooldown_hours", 12))
    for sym, name, ser, q in assets:
        if not ser:
            if collect is not None:
                collect.append((sym, name, ser, q, None))
            continue
        try:
            a = analysis.assess(sym, name, ser, q, now, None if sym == cfg.get("benchmark") else bench_df)
        except Exception as e:  # noqa: BLE001
            log.exception("Analyse %s fehlgeschlagen: %s", sym, e)
            if collect is not None:
                collect.append((sym, name, ser, q, None))
            continue
        if collect is not None:
            collect.append((sym, name, ser, q, a))
        log.info("Analyse %-9s Richtung %+d Score %.1f Kategorien %s", sym, a.direction, a.score, a.categories)
        if not analysis.is_alert_worthy(a, s.get("opportunity_min_score", 5)):
            continue
        mc = s.get("opportunity_min_chance")
        if mc:
            cl = chance.load_closes(sym)
            live = q.price if q and q.market_state in ("geöffnet", "24/7") else None
            cr = chance.compute(cl, live) if cl is not None else []
            p5 = next((r.p_up for r in cr if r.horizon == 5), None)
            if p5 is None or (p5 if a.direction > 0 else 1 - p5) < mc:
                log.info("Konstellation %s ohne klare Chancenrate (%s) – keine E-Mail", sym, p5)
                continue
        key = a.summary_key()
        prev = st["opp_cooldown"].get(key)
        if prev and now - state.parse(prev["ts"]) < cooldown and a.score < prev["score"] + 3:
            continue
        if first_run:
            st["opp_cooldown"][key] = {"ts": state.now_iso(), "score": a.score}
            continue
        if sent >= budget:
            break
        m = opp_mail(a, cfg, st)
        if sender.send(m):
            sent += 1
            st.setdefault("opp_log", []).append({"title": m.subject, "ts": state.now_iso()})
            st["opp_cooldown"][key] = {"ts": state.now_iso(), "score": a.score}

    # Krypto-Marktbreite (außergewöhnliche Bewegungen außerhalb der Watchlist)
    cm = cfg.get("crypto_movers", {})
    if cm.get("enabled"):
        try:
            coins = prices.coingecko_top(cm.get("top_n", 50))
            health_update(st, "Kurse: CoinGecko", None)
            watched = {c["symbol"].upper() for c in cfg.get("crypto", [])}
            for c in coins:
                ch = c.get("price_change_percentage_24h") or 0
                sym = (c.get("symbol") or "").upper()
                if abs(ch) < cm.get("min_abs_change_24h_pct", 20) or sym in watched:
                    continue
                if c["id"] in st["crypto_movers"] or c.get("stablecoin"):
                    continue
                st["crypto_movers"][c["id"]] = state.now_iso()
                if first_run or sent >= budget:
                    continue
                d = "BULLISCH" if ch > 0 else "BÄRISCH"
                upd = c.get("last_updated", "")
                sender.send(Mail(f"[MARKET OPPORTUNITY] – {c['name']} ({sym}) – {d}", [
                    ("1. Markt", f"{c['name']} ({sym}), Rang {c.get('market_cap_rank')} nach Marktkapitalisierung"),
                    ("2. Aktueller Kurs und Zeitstempel", f"{analysis.fmt(c['current_price'])} USD – Stand {upd} (UTC)"),
                    ("3. Datenquelle", "CoinGecko (kostenlose öffentliche API, aggregierter Kurs, Aktualisierung ca. 1–5 Min)"),
                    ("4. Technische Marktsituation", f"Außergewöhnliche Bewegung: {ch:+.1f} % in 24 Stunden. "
                     f"24h-Spanne: {analysis.fmt(c.get('low_24h') or float('nan'))} – {analysis.fmt(c.get('high_24h') or float('nan'))}."),
                    ("Hinweis", "Dieser Coin ist nicht auf der Beobachtungsliste; es liegt nur eine Breitenmessung vor. "
                                "Für RSI/MACD/Szenarien den Coin bei Interesse in config/watchlist.yaml aufnehmen."),
                    ("Risiken", "Extreme Tagesbewegungen bei Kryptowährungen kehren sich oft schnell um; Ursache "
                                "(Listing, Hack, Nachricht) ist nicht automatisch geprüft."),
                ], kind="opportunity"))
                sent += 1
        except Exception as e:  # noqa: BLE001
            health_update(st, "Kurse: CoinGecko", f"{type(e).__name__}: {e}")
    return sent


# ======================================================================= Einstieg
def ping_healthcheck(suffix: str = "") -> None:
    url = os.environ.get("HEALTHCHECK_URL", "").strip()
    if not url:
        return
    try:
        import requests
        requests.get(url.rstrip("/") + suffix, timeout=10)
    except Exception:  # noqa: BLE001
        log.warning("Healthcheck-Ping fehlgeschlagen")


def mail_period(now: datetime, reset: str = "15:30") -> str:
    """Beginn des aktuellen Zählzeitraums: letzter Zeitpunkt `reset` (deutsche Zeit) vor `now`."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Berlin")
    loc = now.astimezone(tz)
    h, m = map(int, reset.split(":"))
    start = loc.replace(hour=h, minute=m, second=0, microsecond=0)
    if loc < start:
        start -= timedelta(days=1)
    return start.isoformat()


def daily_left(st: dict, s: dict, now: datetime) -> int | None:
    """Wie viele Mails im aktuellen Zeitraum noch erlaubt sind (None = kein Limit)."""
    cap = s.get("max_emails_per_day")
    if not cap:
        return None
    period = mail_period(now, s.get("daily_reset_time", "15:30"))
    mc = st.setdefault("mail_count", {})
    if mc.get("period") != period:
        mc.update(period=period, n=0)
    return max(0, cap - mc["n"])


def count_mails(st: dict, n: int) -> None:
    if n and "mail_count" in st:
        st["mail_count"]["n"] = st["mail_count"].get("n", 0) + n


def cmd_run(args) -> int:
    cfg = load_cfg()
    s = cfg["settings"]
    sender = emailer.Sender()
    if sender.dry and os.environ.get("DRY_RUN", "") != "1":
        # Noch keine Zugangsdaten hinterlegt: nichts tun, damit kein Zustand ohne Versand entsteht
        log.warning("E-Mail nicht konfiguriert (Secrets SMTP_HOST/SMTP_USER/ALERT_TO fehlen) – Lauf übersprungen")
        return 0
    st = state.load()
    first_run = not st.get("initialized")
    budget = s.get("max_emails_per_run", 12)
    st["runs"] = st.get("runs", 0) + 1
    if first_run:
        log.info("Erster Lauf: aktuelle Meldungen werden nur registriert (keine Flut alter Nachrichten)")

    left = daily_left(st, s, datetime.now(timezone.utc))
    if left is not None:
        budget = min(budget, left)
        if left == 0:
            log.info("Tageslimit von %s E-Mails erreicht – Pause bis %s Uhr (Meldungen werden nur registriert)",
                     s.get("max_emails_per_day"), s.get("daily_reset_time", "15:30"))
    paused = left == 0

    n_news = 0
    if not args.market_only:
        n_news = run_news(cfg, st, sender, budget, first_run or paused)
        count_mails(st, n_news)
        if left is not None:
            left -= n_news
            paused = left <= 0
    n_mkt = 0
    now = datetime.now(timezone.utc)
    briefs = [] if args.news_only else briefing.due(cfg, st, now)
    last = st.get("last_market_run")
    dig = not args.news_only and digest.due(cfg, st, now)
    due = args.market_only or args.force_market or bool(briefs) or dig or not last or \
        now - state.parse(last) >= timedelta(minutes=s.get("market_interval_min", 15) - 1)
    market: list = []
    if due and not args.news_only:
        mbudget = max(budget - n_news, 2) if left is None else max(0, min(budget - n_news, left))
        n_mkt = run_market(cfg, st, sender, mbudget, first_run or paused, market)
        count_mails(st, n_mkt)
        if left is not None:
            left -= n_mkt
            paused = left <= 0
        st["last_market_run"] = state.now_iso()
    for ev in briefs:
        if not first_run and not paused:
            if sender.send(briefing.build(ev, cfg, st, market, datetime.now(timezone.utc))):
                count_mails(st, 1)
                left = None if left is None else left - 1
                paused = left is not None and left <= 0
        briefing.mark_sent(st, ev)
    if dig and market and not briefs and not first_run and not paused:
        dm = digest.build(cfg, st, market, now)
        ok = dm is None or sender.send(dm)
        if dm is None:
            log.info("Marktüberblick: keine neue relevante Lage – keine E-Mail")
        elif ok:
            count_mails(st, 1)
        if ok:
            digest.mark_sent(st, now)
    st.pop("_digest_px_new", None)

    for m in health_mails(st, s.get("source_failure_threshold", 6)):
        sender.send(m)
    if first_run:
        ok = sorted(k for k, v in st["health"].items() if v["fail"] == 0)
        bad = sorted(f"{k}: {v['last_err']}" for k, v in st["health"].items() if v["fail"] > 0)
        sender.send(Mail("[SYSTEM] – Market Intelligence gestartet", [
            ("Status", "Erster Lauf abgeschlossen. Bereits vorhandene Meldungen wurden registriert, aber nicht "
                       "versendet. Ab jetzt erhältst du jede neue relevante Meldung als einzelne E-Mail."),
            ("KI-Analyse", llm.describe(s)),
            ("Funktionierende Quellen", ok or ["keine"]),
            ("Quellen mit Fehlern", bad or ["keine"]),
        ], kind="system"))
        st["initialized"] = True
    state.save(st)
    log.info("Fertig: %d News-, %d Markt-E-Mails, %d gesamt (Dry-Run: %s)", n_news, n_mkt, sender.sent, sender.dry)
    return 0


def cmd_test_email(args) -> int:
    sender = emailer.Sender()
    ok = sender.send(Mail("[SYSTEM] – Test-E-Mail Market Intelligence", [
        ("Test", "Wenn du diese E-Mail liest, funktioniert der E-Mail-Versand."),
        ("Zeitpunkt", fmt_time(datetime.now(timezone.utc)))], kind="system"))
    return 0 if ok else 1


def cmd_test_ai(args) -> int:
    """Bewertet eine Beispielmeldung mit der KI und schickt das Ergebnis per E-Mail."""
    cfg = load_cfg()
    s = cfg["settings"]
    sender = emailer.Sender()
    if not llm.enabled():
        sender.send(Mail("[SYSTEM] – KI-Test: kein Schlüssel", [
            ("Ergebnis", "Weder GROQ_API_KEY noch ANTHROPIC_API_KEY ist als Secret hinterlegt.")], kind="system"))
        return 1
    it = news.NewsItem(title="Nvidia shares fall after US tightens export controls on AI chips to China",
                       link="https://example.invalid/test", published=datetime.now(timezone.utc),
                       source="KI-Test", source_type="aggregator", publisher="Testmeldung (nicht echt)")
    rs = scoring.score_item(it, cfg)
    try:
        ai = llm.analyze(it, rs, [], s.get("llm_model", "claude-opus-5-5"), s)
    except Exception as e:  # noqa: BLE001
        sender.send(Mail("[SYSTEM] – KI-Test fehlgeschlagen", [("Fehler", f"{type(e).__name__}: {e}")], kind="system"))
        return 1
    if not ai:
        sender.send(Mail("[SYSTEM] – KI-Test ohne Ergebnis", [
            ("Ergebnis", "Die KI hat keine verwertbare Antwort geliefert (Limit, Störung oder Format). "
                         "Details im GitHub-Protokoll.")], kind="system"))
        return 1
    m = news_mail(it, ai["relevance"], rs, ai, None)
    m.subject = f"[SYSTEM] – KI-Test erfolgreich ({llm.describe(s)}) – Beispiel: " + m.subject
    m.sections.insert(0, ("Hinweis", "Dies ist eine erfundene Testmeldung, um die KI-Bewertung zu prüfen."))
    sender.send(m)
    return 0


def find_asset(cfg: dict, query: str) -> tuple[str, dict] | None:
    q = query.strip().lower()
    for grp in ("macro_assets", "stocks", "crypto"):
        for a in cfg.get(grp, []):
            keys = [a["symbol"], a["name"], a.get("td", ""), a.get("coinbase", "")] + list(a.get("aliases", []))
            if q in {k.lower() for k in keys if k}:
                return grp, a
    return None


def cmd_analyze(args) -> int:
    """Analysiert einen einzelnen Markt sofort und schickt das Ergebnis per E-Mail (unabhängig von Alert-Schwellen)."""
    cfg = load_cfg()
    sender = emailer.Sender()
    query = " ".join(args.asset) or "Gold"
    found = find_asset(cfg, query)
    if not found:
        names = [a["name"] for g in ("stocks", "crypto", "macro_assets") for a in cfg.get(g, [])]
        sender.send(Mail(f"[SYSTEM] – Analyse: Markt „{query}“ nicht gefunden", [
            ("Verfügbare Märkte", ", ".join(names))], kind="system"))
        return 1
    grp, cfg_a = found
    now = datetime.now(timezone.utc)
    if grp == "crypto":
        ser, q, errs = prices.load_crypto_asset(cfg_a["coinbase"], cfg_a.get("yahoo"))
    elif cfg_a.get("fred"):
        ser, q, errs = equities.load_fred_asset(cfg_a["fred"])
    elif equities.td_enabled():
        ser, q, errs = equities.load_td_asset(cfg_a.get("td", cfg_a["symbol"]), cfg_a.get("td_note", ""), now)
    else:
        ser, q, errs = prices.load_yahoo_asset(cfg_a["symbol"])
    bench = None
    if cfg_a["symbol"] != cfg.get("benchmark") and grp != "crypto" and equities.td_enabled():
        b = find_asset(cfg, cfg.get("benchmark", ""))
        if b:
            bser, _, _ = equities.load_td_asset(b[1].get("td", b[1]["symbol"]), "", now)
            bench = bser["1d"].df if "1d" in bser else None
    if not ser:
        sender.send(Mail(f"[SYSTEM] – Analyse {cfg_a['name']} fehlgeschlagen", [
            ("Fehler", errs[:5] or ["keine Daten"])], kind="system"))
        return 1
    a = analysis.assess(cfg_a["symbol"], cfg_a["name"], ser, q, now, bench)
    if "1d" in ser:
        chance.save_closes(cfg_a["symbol"], analysis.completed(ser["1d"].df, "1d", now))
    st = state.load()
    st.setdefault("stories", [])
    m = opp_mail(a, cfg, st)
    dir_txt = {1: "BULLISCH", -1: "BÄRISCH"}.get(a.direction, "NEUTRAL")
    m.subject = f"[MARKT-ANALYSE AUF ANFRAGE] – {a.name} – {dir_txt}"
    tfs = [(analysis.TF_LABEL[tf], s.trend) for tf, s in a.snaps.items() if s.fresh]
    up = [l for l, t in tfs if "aufwärts" in t]
    down = [l for l, t in tfs if "abwärts" in t]
    verdict = ("Die Signale überwiegen bullisch" if a.direction > 0 else
               "Die Signale überwiegen bärisch" if a.direction < 0 else
               "Kein eindeutiges Übergewicht – die Signale sind gemischt oder zu schwach")
    alert = ("Die Lage würde auch einen automatischen Alert auslösen."
             if analysis.is_alert_worthy(a, cfg["settings"].get("opportunity_min_score", 5))
             else "Die Lage ist NICHT stark genug für einen automatischen Alert (mind. 2 unabhängige "
                  "Signal-Kategorien und Punktzahl 5 nötig).")
    summary = [f"{verdict} (Signalstärke {a.score:.1f}). {alert}",
               f"Aufwärtstrend in: {', '.join(up) or 'keinem Zeitrahmen'}",
               f"Abwärtstrend in: {', '.join(down) or 'keinem Zeitrahmen'}",
               "Dies ist KEINE Kursprognose: Niemand kann den Goldpreis verlässlich vorhersagen. Die Szenarien "
               "unten beschreiben, was bei welchem Kursverhalten technisch passieren würde, und woran man "
               "erkennt, welches Szenario eintritt." if "Gold" in a.name else
               "Dies ist KEINE Kursprognose. Die Szenarien unten beschreiben, was bei welchem Kursverhalten "
               "technisch passieren würde, und woran man erkennt, welches Szenario eintritt."]
    if a.direction == 0:
        d = a.snaps.get("1d")
        if d:
            s_ = d.supports[0] if d.supports else None
            r_ = d.resistances[0] if d.resistances else None
            f = analysis.fmt
            m.sections = [(t, v) for t, v in m.sections if not t.startswith(("9.", "11."))]
            m.sections.append(("Entscheidende Marken", [
                f"Bullisch erst bei einem Tagesschluss über {f(r_)}" if r_ else "Kein Widerstand im Zeitraum",
                f"Bärisch erst bei einem Tagesschluss unter {f(s_)}" if s_ else "Keine Unterstützung im Zeitraum"]))
    m.sections.insert(0, ("Gesamtbild", summary))
    m.sections.insert(0, ("Hinweis", "Diese Analyse wurde manuell angefordert (Befehl „analyze“). Kein Handelssignal, "
                                     "keine Anlageberatung."))
    m.kind = "briefing"
    return 0 if sender.send(m) else 1


def _git(*a: str) -> str | None:
    import subprocess
    try:
        r = subprocess.run(["git", *a], capture_output=True, text=True, timeout=30)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def _git_head() -> str | None:
    return _git("rev-parse", "HEAD") if os.environ.get("GITHUB_ACTIONS") else None


def _git_remote_head() -> str | None:
    out = _git("ls-remote", "origin", "HEAD")
    return out.split()[0] if out else None


def cmd_loop(args) -> int:
    """Läuft args.minutes lang und startet alle args.every Minuten einen normalen Lauf.

    GitHub startet geplante Workflows oft nur sporadisch; ein länger laufender Job mit eigenem
    Takt ist deutlich zuverlässiger. Der Zustand wird nach jedem Durchgang gespeichert."""
    every = args.every * 60
    end = time.time() + args.minutes * 60
    head = _git_head()
    rc = 0
    while True:
        prices.reset_breakers()
        try:
            r = cmd_run(argparse.Namespace(news_only=False, market_only=False, force_market=False))
            ping_healthcheck("" if r == 0 else "/fail")
        except Exception:  # noqa: BLE001
            log.exception("Durchgang fehlgeschlagen – nächster Versuch im nächsten Takt")
            ping_healthcheck("/fail")
            rc = 1
        if head and _git_remote_head() not in (None, head):
            log.info("Neuer Programmstand auf GitHub – Abschnitt endet, der nächste lädt das Update")
            return rc
        nxt = (time.time() // every + 1) * every  # nächste volle 5 Minuten
        if nxt + 4 * 60 > end:  # ein Durchgang dauert bis ca. 4 Minuten
            log.info("Schleife beendet (Zeitfenster erreicht)")
            return rc
        time.sleep(nxt - time.time())


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="mi")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--news-only", action="store_true")
    r.add_argument("--market-only", action="store_true")
    r.add_argument("--force-market", action="store_true")
    lp = sub.add_parser("loop")
    lp.add_argument("--minutes", type=float, default=55)
    lp.add_argument("--every", type=float, default=5)
    sub.add_parser("test-email")
    sub.add_parser("test-ai")
    an = sub.add_parser("analyze")
    an.add_argument("asset", nargs="*")
    args = p.parse_args(argv)
    try:
        rc = {"run": cmd_run, "test-email": cmd_test_email, "test-ai": cmd_test_ai, "analyze": cmd_analyze,
              "loop": cmd_loop}[args.cmd](args)
        if args.cmd != "loop":
            ping_healthcheck("" if rc == 0 else "/fail")
        return rc
    except Exception:
        ping_healthcheck("/fail")
        raise


if __name__ == "__main__":
    sys.exit(main())
