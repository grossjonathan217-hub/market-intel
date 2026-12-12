"""Offline-Tests mit synthetischen Daten (kein Netz nötig)."""
from __future__ import annotations

import email
import email.policy
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mi import analysis, emailer, indicators as ind, main, news, prices, scoring, state

CFG = main.load_cfg()
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ Hilfen
def make_daily(closes, vol=None, end=NOW - timedelta(days=1)) -> pd.DataFrame:
    n = len(closes)
    idx = pd.date_range(end=pd.Timestamp(end).floor("D"), periods=n, freq="D", tz="UTC")
    c = pd.Series(closes, index=idx, dtype=float)
    o = c.shift(1).fillna(c.iloc[0])
    df = pd.DataFrame({"open": o, "close": c})
    df["high"] = df[["open", "close"]].max(axis=1) * 1.005
    df["low"] = df[["open", "close"]].min(axis=1) * 0.995
    df["volume"] = vol if vol is not None else 1_000_000.0
    return df[["open", "high", "low", "close", "volume"]]


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield tmp_path


def outbox(tmp: Path) -> list[email.message.Message]:
    d = tmp / "outbox"
    if not d.exists():
        return []
    return [email.message_from_bytes(p.read_bytes(), policy=email.policy.default) for p in sorted(d.iterdir())]


# ------------------------------------------------------------------ Indikatoren
def test_rsi_bounds_and_trend():
    up = pd.Series(np.linspace(100, 200, 100))
    dn = pd.Series(np.linspace(200, 100, 100))
    assert ind.rsi(up).iloc[-1] > 95
    assert ind.rsi(dn).iloc[-1] < 5
    rnd = pd.Series(100 + np.random.default_rng(1).normal(0, 1, 300).cumsum())
    r = ind.rsi(rnd).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_macd_atr_bollinger_vwap():
    df = make_daily(100 + np.random.default_rng(2).normal(0, 1, 200).cumsum())
    m = ind.macd(df["close"])
    assert math.isclose(m["hist"].iloc[-1], m["macd"].iloc[-1] - m["signal"].iloc[-1])
    assert (ind.atr(df).dropna() > 0).all()
    bb = ind.bollinger(df["close"]).dropna()
    assert (bb["upper"] >= bb["lower"]).all()
    v = ind.vwap_session(df)
    assert v.notna().all()


def test_support_resistance_are_real_pivots():
    closes = [100, 105, 110, 105, 100, 95, 90, 95, 100, 105, 110, 105, 100] * 5
    df = make_daily(closes)
    s, r = ind.support_resistance(df, 100, 2.0)
    assert r and r[0] > 100 and s and s[0] < 100
    # alle Niveaus liegen innerhalb der tatsächlich gehandelten Spanne
    assert all(df["low"].min() - 1e-9 <= x <= df["high"].max() + 1e-9 for x in s + r)


# ------------------------------------------------------------------ Signale
def breakout_series():
    rng = np.random.default_rng(3)
    base = list(100 + rng.normal(0, 0.6, 230))  # Seitwärts um 100
    base = [min(x, 103.0) for x in base]
    for i in range(20, 230, 40):  # mehrfach Widerstand bei ~104
        base[i] = 104.0
    base += [103.5, 109.0]  # Ausbruch mit großer Kerze
    vol = [1e6] * (len(base) - 1) + [4e6]
    return make_daily(base, vol=vol)


def test_breakout_detected_with_multiple_categories():
    df = breakout_series()
    ser = {"1d": prices.Series(df, "1d", "Test", True)}
    a = analysis.assess("TEST", "Test AG", ser, None, NOW)
    cats = {s.category for s in a.signals if s.direction > 0}
    assert "ausbruch" in cats and "volumen" in cats
    assert a.direction == 1 and analysis.is_alert_worthy(a, 5)
    sc = analysis.scenarios(a)
    assert {"bull", "bear", "neutral", "entry", "invalid", "risks"} <= set(sc)
    assert "kein Handelssignal" in sc["entry"]


def test_no_alert_on_quiet_market():
    rng = np.random.default_rng(4)
    df = make_daily(100 + rng.normal(0, 0.3, 300))
    a = analysis.assess("Q", "Ruhig", {"1d": prices.Series(df, "1d", "Test", True)}, None, NOW)
    assert not analysis.is_alert_worthy(a, 5)


def test_incomplete_bar_dropped_and_stale_intraday_ignored():
    idx = pd.date_range(end=NOW - timedelta(minutes=2), periods=100, freq="5min", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 1.0}, index=idx)
    assert len(analysis.completed(df, "5m", NOW)) == 99
    old = df.copy()
    old.index = old.index - timedelta(hours=10)
    sn = analysis.snapshot(prices.Series(old, "5m", "T", True), NOW, True)
    assert sn is not None and not sn.fresh


# ------------------------------------------------------------------ News-Bewertung
def item(title, kind="aggregator", publisher="Reuters", summary="", mins_ago=10, link=None):
    return news.NewsItem(title=title, link=link or f"https://x.test/{abs(hash(title))}",
                         published=datetime.now(timezone.utc) - timedelta(minutes=mins_ago),
                         source="Test", source_type=kind, summary=summary, publisher=publisher)


@pytest.mark.parametrize("title,kind,pub,min_level", [
    ("Federal Reserve issues FOMC statement", "primary", "", "HOCH"),
    ("Nvidia cuts guidance as US imposes new export controls on AI chips to China", "aggregator", "Reuters", "KRITISCH"),
    ("Microsoft to acquire cybersecurity firm for $20 billion", "aggregator", "Bloomberg", "HOCH"),
    ("SEC approves spot Solana ETF applications", "aggregator", "CoinDesk", "HOCH"),
    ("Consumer Price Index – November 2026", "primary", "", "HOCH"),
])
def test_important_news_scores_high(title, kind, pub, min_level):
    rs = scoring.score_item(item(title, kind, pub), CFG)
    assert scoring.level_rank(rs.level) >= scoring.level_rank(min_level), (title, rs)


@pytest.mark.parametrize("title,pub", [
    ("3 AI Stocks to Buy Before They Soar in 2027", "The Motley Fool"),
    ("Is It Too Late to Buy Palantir Stock?", "Yahoo Finance"),
    ("Local bakery opens new store downtown", "Some Blog"),
])
def test_noise_scores_low(title, pub):
    rs = scoring.score_item(item(title, publisher=pub), CFG)
    assert rs.level == "NIEDRIG", (title, rs)


def test_asset_matching_ticker_case_sensitive():
    assert "AMD" in scoring.match_assets("AMD unveils new MI400 accelerator", CFG)
    assert "AMD" not in scoring.match_assets("Researchers made a breakthrough", CFG)
    assert "NVDA" in scoring.match_assets("Nvidia shares jump", CFG)


def test_edgar_items():
    it = item("8-K - Current report", kind="filing", publisher="SEC EDGAR",
              summary="Filed: 2026-12-04 Items 2.02 and 9.01")
    it.tags = ["NVDA"]
    rs = scoring.score_item(it, CFG)
    assert "NVDA" in rs.assets and any("2.02" in c for c in rs.categories)
    assert scoring.level_rank(rs.level) >= 1


# ------------------------------------------------------------------ Ablauf News
class Args:
    news_only = True
    market_only = False
    force_market = False


def run_with(monkeypatch, items, status=None):
    monkeypatch.setattr(news, "collect", lambda cfg: (list(items), status or {"Test": None}))
    return main.cmd_run(Args())


def test_first_run_seeds_without_flood_then_sends_individually(monkeypatch, env):
    old = [item("Nvidia cuts guidance on China export ban", link="https://x.test/a")]
    run_with(monkeypatch, old)
    mails = outbox(env)
    assert len(mails) == 1 and "gestartet" in mails[0]["Subject"]

    new = old + [
        item("Federal Reserve holds rates steady, FOMC statement says", kind="primary", publisher="", link="https://x.test/b"),
        item("Tesla to acquire battery maker in $5 billion deal", link="https://x.test/c"),
        item("5 Dividend Stocks to Buy Forever", publisher="The Motley Fool", link="https://x.test/d"),
    ]
    run_with(monkeypatch, new)
    mails = outbox(env)[1:]
    subjects = [m["Subject"] for m in mails]
    assert len(mails) == 2, subjects  # je Nachricht eine E-Mail, Rauschen gefiltert, alte nicht erneut
    assert all(s.startswith("[MARKET ALERT]") for s in subjects)
    assert any("TSLA" in s for s in subjects)
    body = mails[0].get_body(("plain",)).get_content()
    for h in ("1. NACHRICHT", "2. HINTERGRUND", "3. MÖGLICHE MARKTAUSWIRKUNG", "4. RELEVANZ",
              "5. ZEITHORIZONT", "6. QUELLE", "7. FAKTENPRÜFUNG"):
        assert h in body

    # gleicher Lauf nochmal -> keine Duplikate
    run_with(monkeypatch, new)
    assert len(outbox(env)) == 3

    # gleiche Story aus anderem Medium -> unterdrückt
    run_with(monkeypatch, new + [item("Tesla to acquire battery maker in $5 billion deal - CNBC",
                                       publisher="CNBC", link="https://y.test/zz")])
    assert len(outbox(env)) == 3

    # wesentliches Update (neue Zahl) -> UPDATE-Mail
    run_with(monkeypatch, new + [item("Tesla to acquire battery maker in $7.5 billion deal after rival bid",
                                       publisher="Reuters", link="https://z.test/upd")])
    m = outbox(env)
    assert len(m) == 4 and "UPDATE" in m[-1]["Subject"]


def test_email_cap_defers_rest(monkeypatch, env):
    run_with(monkeypatch, [])  # Initialisierung
    titles = [
        "Nvidia to acquire chip designer Arteris", "Apple faces EU antitrust fine over App Store",
        "Tesla recalls Cybertruck units after steering defect", "Microsoft announces layoffs in gaming unit",
        "Amazon AWS outage hits banks", "Meta unveils new AI model Llama successor",
        "Broadcom raises its outlook on AI demand", "Palantir wins Army contract worth $1 billion",
        "AMD launches MI500 GPU", "Alphabet Waymo expands robotaxi to Berlin",
        "Bitcoin ETF inflows record", "Ethereum exploit drains bridge", "Solana ETF filing amended",
        "Fed Powell signals patience", "ECB Lagarde warns on tariffs", "Gold record high on dollar slump",
        "Oil surges after OPEC cut", "DAX tumbles on trade war fears", "Treasury yields jump after CPI",
        "Nvidia CFO steps down",
    ]
    many = [item(t, link=f"https://x.test/m{i}") for i, t in enumerate(titles)]
    run_with(monkeypatch, many)
    first = len(outbox(env)) - 1
    assert first == CFG["settings"]["max_emails_per_run"]
    run_with(monkeypatch, many)
    assert len(outbox(env)) - 1 > first  # Rest im nächsten Lauf


def test_source_failure_alert_and_recovery(monkeypatch, env):
    th = CFG["settings"]["source_failure_threshold"]
    for _ in range(th):
        run_with(monkeypatch, [], {"Fed": "ConnectionError: down"})
    subj = [m["Subject"] for m in outbox(env)]
    assert sum("SYSTEM ALERT" in s for s in subj) == 1
    run_with(monkeypatch, [], {"Fed": "ConnectionError: down"})
    assert sum("SYSTEM ALERT" in m["Subject"] for m in outbox(env)) == 1  # nicht wiederholt
    run_with(monkeypatch, [], {"Fed": None})
    assert any("wieder verfügbar" in m["Subject"] for m in outbox(env))


def test_old_news_ignored(monkeypatch, env):
    run_with(monkeypatch, [])
    run_with(monkeypatch, [item("Nvidia cuts guidance after export ban", mins_ago=60 * 30)])
    assert len(outbox(env)) == 1


# ------------------------------------------------------------------ Ablauf Markt
def test_market_opportunity_mail(monkeypatch, env):
    df = breakout_series()
    df.index = df.index + (pd.Timestamp(datetime.now(timezone.utc)).floor("D") - df.index[-1] - pd.Timedelta(days=1))
    q = prices.Quote(float(df["close"].iloc[-1]), datetime.now(timezone.utc) - timedelta(minutes=3),
                     "Testquelle", True, 0, "geöffnet")

    def fake_yahoo(sym):
        if sym == "NVDA":
            return {"1d": prices.Series(df, "1d", "Testquelle Tag", True)}, q, []
        flat = make_daily(100 + np.random.default_rng(5).normal(0, 0.2, 300), end=datetime.now(timezone.utc) - timedelta(days=1))
        return {"1d": prices.Series(flat, "1d", "Testquelle Tag", True)}, None, []

    monkeypatch.setattr(prices, "load_yahoo_asset", fake_yahoo)
    monkeypatch.setattr(prices, "load_crypto_asset", lambda p, y: ({}, None, ["blocked"]))
    monkeypatch.setattr(prices, "coingecko_top", lambda n: [])

    class MArgs(Args):
        news_only = False
        market_only = True

    monkeypatch.setattr(news, "collect", lambda cfg: ([], {}))
    main.cmd_run(MArgs())  # Erstlauf: registriert, kein Alert
    st = state.load()
    st["opp_cooldown"] = {}
    state.save(st)
    main.cmd_run(MArgs())
    opp = [m for m in outbox(env) if "MARKET OPPORTUNITY" in m["Subject"]]
    assert len(opp) == 1 and "NVIDIA" in opp[0]["Subject"] and "BULLISCH" in opp[0]["Subject"]
    body = opp[0].get_body(("plain",)).get_content()
    for h in ("1. MARKT", "2. AKTUELLER KURS", "3. DATENQUELLE", "4. TECHNISCHE", "5. RSI, MACD",
              "6. UNTERSTÜTZUNGEN", "7. BULLISCHES", "8. BÄRISCHES", "9. MÖGLICHE ANALYTISCHE",
              "10. RISIKEN", "11. UNGÜLTIG"):
        assert h in body, h
    assert "Echtzeit" in body
    main.cmd_run(MArgs())  # Cooldown -> keine zweite Mail
    assert len([m for m in outbox(env) if "MARKET OPPORTUNITY" in m["Subject"]]) == 1


def test_html_render_escapes():
    m = emailer.Mail("[X] <b>", [("A", "x < y https://example.com/a?b=1"), ("L", ["<i>"])])
    h = m.html()
    assert "&lt;b&gt;" in h and "<a href='https://example.com/a?b=1'>" in h and "&lt;i&gt;" in h


def test_llm_path_rendering_and_update_suppression(monkeypatch, env):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    calls = []

    def fake(it, rs, prev, model, settings=None):
        calls.append(prev)
        same = bool(prev)
        return {"relevance": "HOCH", "asset_label": "NVIDIA", "what_happened": "NVIDIA meldet X.",
                "background": "Einordnung Y.", "impact": "Positiv", "impact_explanation": "Weil Z.",
                "horizon": "Kurzfristig", "market_effects": [{"market": "NVIDIA", "direction": "Positiv", "reason": "Mehr Umsatz."}],
                "confirmed": ["X laut Quelle"], "unclear": ["Details"],
                "is_rumor": False, "same_story_as_previous": same, "material_update": False,
                "update_note": "", "_usage": {"in": 500, "out": 200, "model": model}}

    monkeypatch.setattr(main.llm, "analyze", fake)
    run_with(monkeypatch, [])
    run_with(monkeypatch, [item("Nvidia wins $10 billion AI chip order from Saudi fund", link="https://x.test/l1")])
    m = outbox(env)
    assert len(m) == 2 and m[-1]["Subject"] == "[MARKET ALERT] – NVIDIA – HOCH"
    body = m[-1].get_body(("plain",)).get_content()
    assert "Gesamt: Positiv – Weil Z." in body and "NVIDIA: Positiv – Mehr Umsatz." in body
    assert "Bestätigt (laut Quelle): X laut Quelle" in body
    # gleiche Story, KI sagt: keine wesentliche Änderung -> keine Mail
    run_with(monkeypatch, [item("Nvidia wins $10 billion AI chip order from Saudi fund, sources say",
                                link="https://x.test/l2")])
    assert len(outbox(env)) == 2 and calls[-1]
    assert state.load()["llm_usage"]


def test_same_story_different_headlines_bundled(monkeypatch, env):
    run_with(monkeypatch, [])
    run_with(monkeypatch, [
        item("Nvidia's Huang says chips were smuggled to China in Senate hearing", publisher="BBC", link="https://x.test/h1"),
        item("Takeaways from Nvidia CEO Jensen Huang's grilling by US senators", publisher="Reuters", link="https://x.test/h2"),
    ])
    run_with(monkeypatch, [item("Congress embraces oversight of Nvidia after Huang testifies", publisher="Reuters",
                                link="https://x.test/h3")])
    assert len(outbox(env)) == 2  # Start-Mail + genau eine Story-Mail


def test_run_skipped_without_email_config(monkeypatch, env):
    monkeypatch.delenv("DRY_RUN")
    for k in ("SMTP_HOST", "SMTP_USER", "ALERT_TO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(news, "collect", lambda cfg: (_ for _ in ()).throw(AssertionError("darf nicht laufen")))
    assert main.cmd_run(Args()) == 0
    assert not (env / "state.json").exists() and not outbox(env)


# ------------------------------------------------------------------ Twelve Data / FRED
from mi import equities  # noqa: E402


class FakeResp:
    def __init__(self, payload=None, text=""):
        self._p, self.text = payload, text

    def json(self):
        return self._p


def td_values(start, n, minutes):
    rng = np.random.default_rng(7)
    px = 100 + rng.normal(0, 0.2, n).cumsum()
    return [{"datetime": (start + timedelta(minutes=minutes * i)).strftime("%Y-%m-%d %H:%M:%S"),
             "open": f"{p:.2f}", "high": f"{p + 0.3:.2f}", "low": f"{p - 0.3:.2f}", "close": f"{p:.2f}",
             "volume": "1000"} for i, p in enumerate(px)]


def test_twelvedata_loader_uses_header_key_and_cache(monkeypatch, env):
    monkeypatch.setenv("TWELVEDATA_API_KEY", "SECRET123")
    monkeypatch.setattr(equities, "TD_MIN_GAP", 0)
    prices.reset_breakers()
    now = datetime(2026, 12, 3, 17, 0, tzinfo=timezone.utc)  # Donnerstag 12:00 New York
    calls = []

    def fake_get(url, params=None, timeout=20, extra_headers=None):
        calls.append(params["interval"])
        assert "SECRET123" not in url and "SECRET123" not in str(params)
        assert extra_headers == {"Authorization": "apikey SECRET123"}
        if params["interval"] == "5min":
            n = 600
            return FakeResp({"status": "ok", "values": td_values(now - timedelta(minutes=5 * n), n, 5)})
        return FakeResp({"status": "ok", "values": td_values(now - timedelta(days=600), 600, 1440)})

    monkeypatch.setattr(equities.net, "get", fake_get)
    ser, q, errs = equities.load_td_asset("QQQ", "ETF QQQ als Näherung", now)
    assert not errs and {"5m", "15m", "1h", "4h", "1d", "1w"} <= set(ser)
    assert q.realtime and q.market_state == "geöffnet" and "Näherung" in q.source
    assert calls == ["5min", "1day"]
    equities.load_td_asset("QQQ", "", now + timedelta(minutes=15))
    assert calls == ["5min", "1day", "5min"]  # Tageskerzen aus dem Cache
    # Markt geschlossen: kein Intraday-Abruf
    sat = datetime(2026, 12, 5, 17, 0, tzinfo=timezone.utc)
    ser, q, _ = equities.load_td_asset("QQQ", "", sat)
    assert "5m" not in ser and q.market_state == "geschlossen" and not q.realtime


def test_twelvedata_error_message_has_no_key(monkeypatch, env):
    monkeypatch.setenv("TWELVEDATA_API_KEY", "SECRET123")
    monkeypatch.setattr(equities, "TD_MIN_GAP", 0)
    prices.reset_breakers()

    def boom(url, params=None, timeout=20, extra_headers=None):
        raise ConnectionError(f"failed for {url}?apikey=SECRET123")

    monkeypatch.setattr(equities.net, "get", boom)
    _, _, errs = equities.load_td_asset("NVDA", "", datetime(2026, 12, 3, 17, 0, tzinfo=timezone.utc))
    assert errs and all("SECRET123" not in e for e in errs)
    monkeypatch.setattr(equities.net, "get", lambda *a, **k: FakeResp({"status": "error", "code": 429,
                                                                      "message": "run out of API credits"}))
    prices.reset_breakers()
    _, _, errs = equities.load_td_asset("NVDA", "", datetime(2026, 12, 3, 17, 0, tzinfo=timezone.utc))
    assert any("429" in e for e in errs)


def test_market_hours():
    assert equities.us_market_open(datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc))      # 10:00 NY
    assert not equities.us_market_open(datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc))  # 8:00 NY
    assert not equities.us_market_open(datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc))  # Samstag


def test_fred_loader(monkeypatch):
    prices.reset_breakers()
    csv = "observation_date,DGS10\n" + "\n".join(
        f"{(datetime(2025, 1, 1) + timedelta(days=i)):%Y-%m-%d},{4 + (i % 7) / 100 if i % 50 else '.'}" for i in range(400))
    monkeypatch.setattr(equities.net, "get", lambda *a, **k: FakeResp(text=csv))
    ser, q, errs = equities.load_fred_asset("DGS10")
    assert not errs and "1d" in ser and "FRED" in q.source
    assert ser["1d"].df["close"].notna().all() and len(ser["1d"].df) == 392


# ------------------------------------------------------------------ Markt-Briefings
from mi import briefing  # noqa: E402


def ids(evs):
    return sorted(e["id"] for e in evs)


def test_briefing_times_winter_summer_holidays():
    st = {}
    # Winter: London 08:00 = 08:00 UTC, NY 09:30 = 14:30 UTC (+6 Min Wartezeit)
    assert ids(briefing.due(CFG, st, datetime(2026, 12, 4, 8, 3, tzinfo=timezone.utc))) == ["london_open"]
    assert briefing.due(CFG, st, datetime(2026, 12, 4, 7, 58, tzinfo=timezone.utc)) == []
    assert briefing.due(CFG, st, datetime(2026, 12, 4, 14, 33, tzinfo=timezone.utc)) == []
    assert ids(briefing.due(CFG, st, datetime(2026, 12, 4, 14, 37, tzinfo=timezone.utc))) == ["ny_open"]
    assert ids(briefing.due(CFG, st, datetime(2026, 12, 4, 16, 2, tzinfo=timezone.utc))) == ["london_preclose"]
    assert ids(briefing.due(CFG, st, datetime(2026, 12, 4, 20, 31, tzinfo=timezone.utc))) == ["ny_preclose"]
    # Sommer (BST/EDT): London 08:00 = 07:00 UTC, NY 15:30 = 19:30 UTC
    assert ids(briefing.due(CFG, st, datetime(2027, 6, 2, 7, 2, tzinfo=timezone.utc))) == ["london_open"]
    assert ids(briefing.due(CFG, st, datetime(2027, 6, 2, 19, 31, tzinfo=timezone.utc))) == ["ny_preclose"]
    # Wochenende, Feiertag, zu spät
    assert briefing.due(CFG, st, datetime(2026, 12, 5, 8, 3, tzinfo=timezone.utc)) == []
    assert briefing.due(CFG, st, datetime(2026, 12, 25, 8, 3, tzinfo=timezone.utc)) == []
    assert briefing.due(CFG, st, datetime(2026, 12, 4, 8, 55, tzinfo=timezone.utc)) == []
    # verkürzter Tag: NY schließt 24.12.2026 um 13:00 -> Briefing 12:30 NY = 17:30 UTC
    assert ids(briefing.due(CFG, st, datetime(2026, 12, 24, 17, 32, tzinfo=timezone.utc))) == ["ny_preclose"]


def test_briefing_sent_once_and_content(monkeypatch, env):
    now = datetime(2026, 12, 4, 20, 32, tzinfo=timezone.utc)
    st = {"stories": [{"title": "Nvidia wins big order", "ts": (now - timedelta(hours=2)).isoformat(),
                       "level": "HOCH", "impact": "Positiv", "link": "https://x.test/n", "assets": ["NVDA"]}],
          "opp_log": [{"title": "[MARKET OPPORTUNITY] – Bitcoin (BTC) – BÄRISCH",
                       "ts": (now - timedelta(hours=1)).isoformat()}]}
    df = make_daily(list(np.linspace(100, 120, 260)), end=now - timedelta(days=1))
    q = prices.Quote(123.0, now - timedelta(minutes=2), "Twelve Data – ETF QQQ als Näherung", True, 2, "geöffnet")
    ser = {"1d": prices.Series(df, "1d", "T", False)}
    a = analysis.assess("^NDX", "Nasdaq 100", ser, q, now)
    evs = briefing.due(CFG, st, now)
    assert ids(evs) == ["ny_preclose"]
    m = briefing.build(evs[0], CFG, st, [("^NDX", "Nasdaq 100", ser, q, a)], now)
    briefing.mark_sent(st, evs[0])
    assert briefing.due(CFG, st, now + timedelta(minutes=5)) == []
    assert m.subject.startswith("[MARKT-BRIEFING] – New York schließt in 30 Minuten – Fr 04.12.2026")
    t = m.text()
    assert "Nasdaq 100 (ETF QQQ): 123,00 +2,50 % ggü. Vortagesschluss" in t and "ggü. Vortagesschluss" in t
    assert "[HOCH] Nvidia wins big order – Einschätzung: Positiv" in t and "Bitcoin (BTC) – BÄRISCH" in t
    assert "GRÖSSTE BEWEGUNGEN" in t


def test_briefing_triggers_market_run(monkeypatch, env):
    run_with(monkeypatch, [])  # initialisieren
    fixed = datetime(2026, 12, 4, 8, 3, tzinfo=timezone.utc)

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(main, "datetime", FakeDT)
    flat = make_daily(100 + np.random.default_rng(5).normal(0, 0.2, 300), end=fixed - timedelta(days=1))
    monkeypatch.setattr(main.equities, "td_enabled", lambda: False)
    monkeypatch.setattr(prices, "load_yahoo_asset", lambda s: ({"1d": prices.Series(flat, "1d", "T", False)}, None, []))
    monkeypatch.setattr(main.equities, "load_fred_asset", lambda s: ({"1d": prices.Series(flat, "1d", "T", False)}, None, []))
    monkeypatch.setattr(prices, "load_crypto_asset", lambda p, y: ({}, None, []))
    monkeypatch.setattr(prices, "coingecko_top", lambda n: [])
    main.cmd_run(Args())  # news_only=True -> kein Briefing
    assert not any("BRIEFING" in m["Subject"] for m in outbox(env))

    class RArgs(Args):
        news_only = False

    main.cmd_run(RArgs())
    main.cmd_run(RArgs())
    br = [m for m in outbox(env) if "BRIEFING" in m["Subject"]]
    assert len(br) == 1 and "London eröffnet" in br[0]["Subject"]



# ------------------------------------------------------------------ Groq / Auswirkungen / Reaktion
from mi import llm  # noqa: E402


class GResp:
    def __init__(self, code, payload):
        self.status_code, self._p, self.text = code, payload, str(payload)

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


GOOD = {"relevance": "hoch", "asset_label": "NVIDIA", "what_happened": "Die USA verschärfen Exportregeln.",
        "background": "B.", "impact": "negativ", "impact_explanation": "E.",
        "market_effects": [{"market": "NVIDIA", "direction": "Negativ", "reason": "Weniger China-Umsatz."},
                           {"market": "AMD", "direction": "seltsam", "reason": "R."}],
        "horizon": "kurzfristig", "confirmed": ["Exportregeln"], "unclear": [], "is_rumor": "false",
        "same_story_as_previous": False, "material_update": False, "update_note": ""}


def test_groq_analysis_and_validation(monkeypatch):
    import requests
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr(llm, "_groq_model_cache", None)
    sent = {}
    monkeypatch.setattr(requests, "get", lambda url, headers=None, timeout=0: GResp(200, {"data": [
        {"id": "llama-3.3-70b-versatile", "active": True}, {"id": "llama-3.1-8b-instant", "active": True}]}))

    def post(url, headers=None, json=None, timeout=0):
        sent.update(json)
        assert headers["Authorization"] == "Bearer gsk_test"
        import json as js
        return GResp(200, {"choices": [{"message": {"content": "```json\n" + js.dumps(GOOD) + "\n```"}}],
                           "usage": {"prompt_tokens": 900, "completion_tokens": 300}})

    monkeypatch.setattr(requests, "post", post)
    it = item("Nvidia falls after export controls tightened")
    out = llm.analyze(it, scoring.score_item(it, CFG), [], "x", {})
    assert sent["model"] == "llama-3.3-70b-versatile"  # bestes verfügbares Modell der Vorzugsliste
    assert out["relevance"] == "HOCH" and out["impact"] == "Negativ" and out["horizon"] == "Kurzfristig"
    assert out["market_effects"][1]["direction"] == "Noch unklar" and out["is_rumor"] is False
    assert out["_usage"]["model"] == "groq:llama-3.3-70b-versatile"
    # Rate-Limit -> None (regelbasierter Fallback), ungültiger Schlüssel -> Fehler
    monkeypatch.setattr(requests, "post", lambda *a, **k: GResp(429, {}))
    assert llm.analyze(it, scoring.score_item(it, CFG), [], "x", {}) is None
    monkeypatch.setattr(requests, "post", lambda *a, **k: GResp(401, {}))
    with pytest.raises(llm.GroqAuthError):
        llm.analyze(it, scoring.score_item(it, CFG), [], "x", {})


def test_rule_mail_has_typical_effects():
    it = item("Nvidia cuts guidance after new export controls")
    rs = scoring.score_item(it, CFG)
    t = main.news_mail(it, rs.level, rs, None, None).text()
    assert "Richtung: NEGATIV" in t and "Exportkontrolle: Meist negativ" in t and "Gewinnwarnung: Negativ" in t


def test_measured_reaction():
    pub = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    st = {"px": {"NVDA": [["2026-12-04T14:55:00+00:00", 100.0], ["2026-12-04T15:30:00+00:00", 98.0],
                          ["2026-12-04T17:10:00+00:00", 97.0]]}}
    r = main.measured_reaction(st, ["NVDA", "AMD"], pub, {"NVDA": "NVIDIA", "AMD": "AMD"})
    assert r[0].startswith("NVIDIA: -3,00 % in 2,2 Std seit Veröffentlichung") and "100,00 → 97,00" in r[0]
    assert "noch nicht messbar" in r[1]


def test_digest_due_window_berlin():
    from datetime import datetime, timezone
    from mi import digest, main
    cfg = main.load_cfg()
    assert digest.due(cfg, {}, datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc))       # 15:00 Berlin
    assert digest.due(cfg, {}, datetime(2026, 12, 4, 20, 0, tzinfo=timezone.utc))       # 21:00 Berlin
    assert not digest.due(cfg, {}, datetime(2026, 12, 4, 13, 55, tzinfo=timezone.utc))  # 14:55
    assert not digest.due(cfg, {}, datetime(2026, 12, 4, 20, 5, tzinfo=timezone.utc))   # 21:05
    assert not digest.due(cfg, {}, datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc))  # Feiertag
    assert not digest.due(cfg, {}, datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc))   # Samstag
    st = {"last_digest": "2026-12-04T14:55:00+00:00"}
    assert not digest.due(cfg, st, datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc))
    assert digest.due(cfg, st, datetime(2026, 12, 4, 15, 9, tzinfo=timezone.utc))


def _fake_assessment(direction, score, price, prev_close):
    import pandas as pd
    from datetime import datetime, timezone
    from mi import analysis, prices
    d = analysis.Snapshot("1d", pd.Timestamp("2026-12-03"), prev_close, True, rsi=60, atr=2.0, trend="aufwärts",
                          supports=[price - 5], resistances=[price + 5])
    q = prices.Quote(price, datetime.now(timezone.utc), "Twelve Data", True, 0, "geöffnet")
    sig = [analysis.Signal("ausbruch", direction, score, "Ausbruch über 20-Tage-Hoch", "1d")] if score else []
    a = analysis.Assessment("X", "X", q, {}, {"1d": d}, sig, [], direction, score, ["ausbruch"] if score else [])
    return a, q


def test_digest_only_relevant_and_no_repeat():
    from datetime import datetime, timezone
    from mi import digest, main
    cfg = main.load_cfg()
    now = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    strong, qs = _fake_assessment(+1, 6.0, 100.0, 99.0)
    quiet, qq = _fake_assessment(0, 0.0, 50.0, 50.1)
    market = [("NVDA", "NVIDIA", {"1d": 1}, qs, strong), ("AAPL", "Apple", {"1d": 1}, qq, quiet),
              ("TSLA", "Tesla", {}, None, None)]
    st = {"stories": []}
    m = digest.build(cfg, st, market, now)
    assert m is not None and "NVIDIA" in m.subject and "Apple" not in m.text()
    assert "Warum relevant" in m.text() and "Tesla" in m.text()  # fehlende Daten erwähnt
    digest.mark_sent(st, now)
    # gleiche Lage 15 Minuten später: keine Wiederholung, keine E-Mail
    assert digest.build(cfg, st, market, datetime(2026, 12, 4, 15, 15, tzinfo=timezone.utc)) is None


def test_chance_rate_counts_history(tmp_path, monkeypatch):
    import numpy as np
    import pandas as pd
    from mi import chance
    monkeypatch.setenv("STATE_FILE", str(tmp_path / "state.json"))
    idx = pd.date_range("2024-01-01", periods=400, freq="B")
    closes = pd.Series(100 * np.cumprod(1 + np.random.default_rng(1).normal(0.001, 0.01, 400)), index=idx)
    chance.save_closes("NVDA", closes.to_frame("close"))
    res = chance.compute(chance.load_closes("NVDA"))
    assert [r.horizon for r in res] == [1, 5]
    for r in res:
        assert 0 <= r.p_up <= 1 and r.n >= chance.MIN_CASES and 0 <= r.base <= 1
    txt = "\n".join(chance.lines("NVIDIA", res))
    assert "steigend" in txt and "vergleichbare" in txt and "Normalwert" in txt
    assert "noch keine gespeicherte" in chance.for_symbols(["AMD"], {"AMD": "AMD"})[0]


def test_strict_filters_only_clear_results(monkeypatch, tmp_path):
    """Strenge Einstellungen: nur klare Richtung (News) und klare Chancenrate (Konstellationen/Überblick)."""
    from datetime import datetime, timezone
    from mi import digest, scoring
    assert scoring.headline_direction("Nvidia shares plunge after guidance cut")[0] == -1
    assert scoring.headline_direction("Nvidia CEO speaks at conference")[0] == 0
    cfg = main.load_cfg()
    cfg["digest"]["min_chance"] = 0.6
    strong, qs = _fake_assessment(+1, 6.0, 100.0, 99.0)
    # ohne gespeicherte Kurshistorie gibt es keine Chancenrate -> keine E-Mail
    assert digest.build(cfg, {"stories": []}, [("NVDA", "NVIDIA", {"1d": 1}, qs, strong)],
                        datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)) is None


def test_daily_mail_cap_pauses_until_1530():
    from datetime import datetime, timezone
    s = {"max_emails_per_day": 50, "daily_reset_time": "15:30"}
    st = {}
    t1 = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)   # 16:00 Berlin
    assert main.daily_left(st, s, t1) == 50
    main.count_mails(st, 50)
    assert main.daily_left(st, s, t1) == 0
    # nächster Morgen 10:00 Berlin: immer noch Pause
    assert main.daily_left(st, s, datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)) == 0
    # 15:30 Berlin (14:30 UTC im Winter): neuer Zeitraum
    assert main.daily_left(st, s, datetime(2026, 12, 15, 14, 30, tzinfo=timezone.utc)) == 50
    assert main.daily_left({}, {}, t1) is None


def test_paused_run_sends_nothing_but_registers(monkeypatch, tmp_path):
    import argparse
    from datetime import datetime, timezone
    monkeypatch.setenv("STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setenv("DRY_RUN", "1")
    seen = {}

    def fake_news(cfg, st, sender, budget, first_run):
        seen["news"] = (budget, first_run)
        return 0
    monkeypatch.setattr(main, "run_news", fake_news)
    st = state.load()
    st.update(initialized=True, mail_count={"period": main.mail_period(datetime.now(timezone.utc)), "n": 50})
    state.save(st)
    cfg = main.load_cfg()
    cfg["settings"]["max_emails_per_day"] = 50
    monkeypatch.setattr(main, "load_cfg", lambda: cfg)
    main.cmd_run(argparse.Namespace(news_only=True, market_only=False, force_market=False))
    assert seen["news"] == (0, True)  # Pause: nur registrieren, nichts senden
