"""Technische Analyse und Erkennung interessanter Marktkonstellationen.

Grundsatz: Ein Alert entsteht nur, wenn mehrere *unabhängige* Signalkategorien in
dieselbe Richtung zeigen (nie ein einzelner Indikator). Alle Kursbereiche stammen
aus tatsächlich gehandelten historischen Hochs/Tiefs – es werden keine Kursziele
oder Wahrscheinlichkeiten erfunden.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import indicators as ind
from .prices import Quote, Series

TF_MIN = {"5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
TF_LABEL = {"5m": "5 Min", "15m": "15 Min", "1h": "1 Std", "4h": "4 Std", "1d": "Tag", "1w": "Woche"}
CLOSE_LABEL = {"1d": "Tagesschluss", "4h": "4-Std-Schlusskurs", "1w": "Wochenschluss",
               "1h": "Stunden-Schlusskurs", "15m": "15-Min-Schlusskurs", "5m": "5-Min-Schlusskurs"}


@dataclass
class Snapshot:
    tf: str
    ts: pd.Timestamp
    close: float
    fresh: bool
    rsi: float = math.nan
    macd: float = math.nan
    macd_signal: float = math.nan
    macd_hist: float = math.nan
    ema20: float = math.nan
    ema50: float = math.nan
    sma50: float = math.nan
    sma200: float = math.nan
    atr: float = math.nan
    bb_upper: float = math.nan
    bb_lower: float = math.nan
    vwap: float = math.nan
    relvol: float = math.nan
    trend: str = "unklar"
    supports: list[float] = field(default_factory=list)
    resistances: list[float] = field(default_factory=list)


@dataclass
class Signal:
    category: str
    direction: int  # +1 bullisch, -1 bärisch
    weight: float
    text: str
    tf: str


@dataclass
class Assessment:
    symbol: str
    name: str
    quote: Quote | None
    sources: dict[str, str]
    snaps: dict[str, Snapshot]
    signals: list[Signal]
    data_notes: list[str]
    direction: int = 0
    score: float = 0.0
    categories: list[str] = field(default_factory=list)

    def summary_key(self) -> str:
        return f"{self.symbol}:{'bull' if self.direction > 0 else 'bear'}"


def _f(x) -> float:
    try:
        v = float(x)
        return v if np.isfinite(v) else math.nan
    except (TypeError, ValueError):
        return math.nan


def completed(df: pd.DataFrame, tf: str, now: datetime) -> pd.DataFrame:
    """Entfernt die noch laufende (unvollständige) Kerze."""
    if df.empty:
        return df
    end = df.index[-1] + pd.Timedelta(minutes=TF_MIN[tf])
    if tf == "1d":
        # Tageskerzen von Börsen beginnen zur Eröffnung; als abgeschlossen gilt sie nach 1 Tag
        end = df.index[-1] + pd.Timedelta(hours=20)
    return df.iloc[:-1] if end > pd.Timestamp(now) else df


def snapshot(series: Series, now: datetime, market_open: bool | None) -> Snapshot | None:
    df = completed(series.df, series.timeframe, now)
    if len(df) < 30:
        return None
    tf = series.timeframe
    c = df["close"]
    last_end = df.index[-1] + pd.Timedelta(minutes=TF_MIN[tf])
    age_min = (pd.Timestamp(now) - last_end).total_seconds() / 60
    allowed = 2.5 * TF_MIN[tf] + series.delay_min + 5
    if tf == "1d":
        fresh = age_min < 4 * 1440  # Wochenenden/Feiertage berücksichtigt
    elif tf == "1w":
        fresh = age_min < 9 * 1440
    else:
        fresh = age_min <= allowed and market_open is not False
    m = ind.macd(c)
    bb = ind.bollinger(c)
    a = ind.atr(df)
    s = Snapshot(
        tf=tf, ts=df.index[-1], close=float(c.iloc[-1]), fresh=bool(fresh),
        rsi=_f(ind.rsi(c).iloc[-1]),
        macd=_f(m["macd"].iloc[-1]), macd_signal=_f(m["signal"].iloc[-1]), macd_hist=_f(m["hist"].iloc[-1]),
        ema20=_f(ind.ema(c, 20).iloc[-1]), ema50=_f(ind.ema(c, 50).iloc[-1]),
        sma50=_f(ind.sma(c, 50).iloc[-1]), sma200=_f(ind.sma(c, 200).iloc[-1]),
        atr=_f(a.iloc[-1]), bb_upper=_f(bb["upper"].iloc[-1]), bb_lower=_f(bb["lower"].iloc[-1]),
        relvol=_f(ind.relative_volume(df["volume"]).iloc[-1]) if df["volume"].sum() > 0 else math.nan,
    )
    if tf in ("5m", "15m", "1h"):
        s.vwap = _f(ind.vwap_session(df).iloc[-1])
    if np.isfinite(s.ema20) and np.isfinite(s.ema50):
        if s.close > s.ema20 > s.ema50:
            s.trend = "aufwärts"
        elif s.close < s.ema20 < s.ema50:
            s.trend = "abwärts"
        else:
            s.trend = "seitwärts"
    if np.isfinite(s.atr):
        s.supports, s.resistances = ind.support_resistance(df, s.close, s.atr)
    return s


# ---------------------------------------------------------------- Signale
def _cross_up(a: pd.Series, b: pd.Series | float) -> bool:
    b1 = b.iloc[-1] if isinstance(b, pd.Series) else b
    b0 = b.iloc[-2] if isinstance(b, pd.Series) else b
    return bool(a.iloc[-2] <= b0 and a.iloc[-1] > b1)


def _cross_down(a: pd.Series, b: pd.Series | float) -> bool:
    b1 = b.iloc[-1] if isinstance(b, pd.Series) else b
    b0 = b.iloc[-2] if isinstance(b, pd.Series) else b
    return bool(a.iloc[-2] >= b0 and a.iloc[-1] < b1)


def _fmt(x: float) -> str:
    if not np.isfinite(x):
        return "n/v"
    if abs(x) >= 1000:
        return f"{x:,.0f}".replace(",", ".")
    if abs(x) >= 10:
        return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{x:.4f}".replace(".", ",")


def detect_signals(series: dict[str, Series], snaps: dict[str, Snapshot], now: datetime) -> list[Signal]:
    sig: list[Signal] = []

    # ---- Tages- und 4h-Chart: Strukturbrüche, Trend, Momentum, Divergenzen
    for tf in ("1d", "4h"):
        if tf not in series or tf not in snaps or not snaps[tf].fresh:
            continue
        df = completed(series[tf].df, tf, now)
        if len(df) < 60:
            continue
        c = df["close"]
        a = ind.atr(df)
        atr_v = float(a.iloc[-1])
        if not np.isfinite(atr_v) or atr_v <= 0:
            continue
        w = 1.0 if tf == "1d" else 0.7  # Tagessignale zählen mehr
        rv = ind.relative_volume(df["volume"]).iloc[-1] if df["volume"].sum() > 0 else np.nan
        vol_ok = np.isfinite(rv) and rv >= 1.3
        vol_txt = f", Volumen {rv:.1f}× Durchschnitt" if np.isfinite(rv) else ""

        # Ausbruch / Bruch eines wichtigen Kursbereichs: Schlusskurs über dem höchsten Hoch
        # (bzw. unter dem tiefsten Tief) der vorangegangenen N Kerzen, erstmals in dieser Kerze.
        n_look = 20 if tf == "1d" else 30
        prior = df.iloc[-1 - n_look:-1]
        prior2 = df.iloc[-2 - n_look:-2]
        hh, ll = float(prior["high"].max()), float(prior["low"].min())
        hh2, ll2 = float(prior2["high"].max()), float(prior2["low"].min())
        if c.iloc[-1] > hh + 0.1 * atr_v and c.iloc[-2] <= hh2:
            sig.append(Signal("ausbruch", +1, w * (3 if vol_ok else 2),
                              f"Schlusskurs über dem {n_look}-Kerzen-Hoch {_fmt(hh)} ({TF_LABEL[tf]}{vol_txt})", tf))
        if c.iloc[-1] < ll - 0.1 * atr_v and c.iloc[-2] >= ll2:
            sig.append(Signal("ausbruch", -1, w * (3 if vol_ok else 2),
                              f"Schlusskurs unter dem {n_look}-Kerzen-Tief {_fmt(ll)} ({TF_LABEL[tf]}{vol_txt})", tf))

        # Trendwechsel
        s200 = ind.sma(c, 200)
        if tf == "1d" and s200.notna().iloc[-2]:
            if _cross_up(c, s200):
                sig.append(Signal("trendwechsel", +1, 2, "Kurs schließt über der 200-Tage-Linie", tf))
            elif _cross_down(c, s200):
                sig.append(Signal("trendwechsel", -1, 2, "Kurs schließt unter der 200-Tage-Linie", tf))
        e20, e50 = ind.ema(c, 20), ind.ema(c, 50)
        if e50.notna().iloc[-2]:
            if _cross_up(e20, e50):
                sig.append(Signal("trendwechsel", +1, w * 1.5, f"EMA20 kreuzt EMA50 nach oben ({TF_LABEL[tf]})", tf))
            elif _cross_down(e20, e50):
                sig.append(Signal("trendwechsel", -1, w * 1.5, f"EMA20 kreuzt EMA50 nach unten ({TF_LABEL[tf]})", tf))

        # Momentum (MACD)
        m = ind.macd(c)
        if m["signal"].notna().iloc[-2]:
            if _cross_up(m["macd"], m["signal"]):
                sig.append(Signal("momentum", +1, w * 1.0, f"MACD kreuzt Signallinie nach oben ({TF_LABEL[tf]})", tf))
            elif _cross_down(m["macd"], m["signal"]):
                sig.append(Signal("momentum", -1, w * 1.0, f"MACD kreuzt Signallinie nach unten ({TF_LABEL[tf]})", tf))

        # RSI: Rückkehr aus Extremzonen (nicht das bloße Extrem)
        r_ = ind.rsi(c)
        if r_.notna().iloc[-2]:
            if r_.iloc[-2] < 30 <= r_.iloc[-1]:
                sig.append(Signal("rsi", +1, w * 1.5, f"RSI verlässt überverkaufte Zone ({r_.iloc[-1]:.0f}, {TF_LABEL[tf]})", tf))
            elif r_.iloc[-2] > 70 >= r_.iloc[-1]:
                sig.append(Signal("rsi", -1, w * 1.5, f"RSI verlässt überkaufte Zone ({r_.iloc[-1]:.0f}, {TF_LABEL[tf]})", tf))

        # Divergenzen
        highs, lows = ind.swing_points(df, 3)
        if ind.bullish_divergence(c, r_, lows):
            sig.append(Signal("divergenz", +1, w * 2, f"Bullische RSI-Divergenz (tieferes Kurstief, höheres RSI-Tief, {TF_LABEL[tf]})", tf))
        if ind.bearish_divergence(c, r_, highs):
            sig.append(Signal("divergenz", -1, w * 2, f"Bärische RSI-Divergenz (höheres Kurshoch, tieferes RSI-Hoch, {TF_LABEL[tf]})", tf))

        # Volumen + große Kerze
        move = c.iloc[-1] - c.iloc[-2]
        if np.isfinite(rv) and rv >= 2.5 and abs(move) >= 1.5 * atr_v:
            d = 1 if move > 0 else -1
            sig.append(Signal("volumen", d, w * 3,
                              f"Ungewöhnliches Volumen ({rv:.1f}×) bei starker {'Aufwärts' if d > 0 else 'Abwärts'}kerze "
                              f"({move / c.iloc[-2] * 100:+.1f} %, {TF_LABEL[tf]})", tf))

        # Volatilität: Ausbruch aus Bollinger-Squeeze
        bb = ind.bollinger(c)
        wid = bb["width"]
        if wid.notna().sum() > 120:
            squeeze = wid.iloc[-2] <= wid.iloc[-121:-1].quantile(0.1)
            if squeeze and c.iloc[-1] > bb["upper"].iloc[-1]:
                sig.append(Signal("volatilität", +1, w * 2, f"Ausbruch aus enger Bollinger-Phase nach oben ({TF_LABEL[tf]})", tf))
            elif squeeze and c.iloc[-1] < bb["lower"].iloc[-1]:
                sig.append(Signal("volatilität", -1, w * 2, f"Ausbruch aus enger Bollinger-Phase nach unten ({TF_LABEL[tf]})", tf))

    # ---- Intraday: außergewöhnliche Bewegung (nur mit frischen Daten)
    for tf in ("1h", "15m"):
        if tf not in series or tf not in snaps or not snaps[tf].fresh:
            continue
        df = completed(series[tf].df, tf, now)
        if len(df) < 40:
            continue
        a = ind.atr(df)
        rv = ind.relative_volume(df["volume"]).iloc[-1] if df["volume"].sum() > 0 else np.nan
        move = df["close"].iloc[-1] - df["close"].iloc[-2]
        if np.isfinite(a.iloc[-2]) and abs(move) >= 3 * a.iloc[-2] and (not np.isfinite(rv) or rv >= 2.5):
            d = 1 if move > 0 else -1
            rv_txt = f", Volumen {rv:.1f}×" if np.isfinite(rv) else ""
            sig.append(Signal("intraday", d, 2.5,
                              f"Außergewöhnliche {TF_LABEL[tf]}-Kerze: {move / df['close'].iloc[-2] * 100:+.2f} % "
                              f"(≈{abs(move) / a.iloc[-2]:.1f}× ATR{rv_txt})", tf))
            break
    return sig


def assess(symbol: str, name: str, series: dict[str, Series], quote: Quote | None,
           now: datetime | None = None, benchmark_daily: pd.DataFrame | None = None) -> Assessment:
    now = now or datetime.now(timezone.utc)
    market_open = None
    if quote is not None and quote.market_state == "geschlossen":
        market_open = False
    elif quote is not None and quote.market_state in ("geöffnet", "24/7"):
        market_open = True
    snaps: dict[str, Snapshot] = {}
    notes: list[str] = []
    for tf, s in series.items():
        sn = snapshot(s, now, market_open)
        if sn:
            snaps[tf] = sn
            if not sn.fresh and tf not in ("1d", "1w"):
                notes.append(f"{TF_LABEL[tf]}-Daten nicht aktuell (Markt geschlossen oder Quelle verzögert) – ignoriert")
    sigs = detect_signals(series, snaps, now)
    a = Assessment(symbol, name, quote, {tf: s.source for tf, s in series.items()}, snaps, sigs, notes)

    # Relative Stärke gegenüber Benchmark (20 Tage)
    if benchmark_daily is not None and "1d" in series and len(series["1d"].df) > 21 and len(benchmark_daily) > 21:
        own = series["1d"].df["close"]
        rs = (own.iloc[-1] / own.iloc[-21] - 1) - (benchmark_daily["close"].iloc[-1] / benchmark_daily["close"].iloc[-21] - 1)
        a.data_notes.append(f"Relative Stärke vs. Benchmark (20 Tage): {rs * 100:+.1f} Prozentpunkte")

    score_up = sum(s.weight for s in sigs if s.direction > 0)
    score_dn = sum(s.weight for s in sigs if s.direction < 0)
    a.direction = 1 if score_up > score_dn else -1 if score_dn > score_up else 0
    if a.direction:
        same = [s for s in sigs if s.direction == a.direction]
        opp = score_dn if a.direction > 0 else score_up
        a.categories = sorted({s.category for s in same})
        a.score = (score_up if a.direction > 0 else score_dn) - 0.5 * opp
        # Übergeordneter Trend (Woche + Tag)
        trends = [snaps[t].trend for t in ("1w", "1d") if t in snaps]
        want = "aufwärts" if a.direction > 0 else "abwärts"
        against = "abwärts" if a.direction > 0 else "aufwärts"
        if trends and all(t == want for t in trends):
            a.score += 1
        elif against in trends:
            a.score -= 1
    return a


def is_alert_worthy(a: Assessment, min_score: float) -> bool:
    return a.direction != 0 and a.score >= min_score and len(a.categories) >= 2


# ---------------------------------------------------------------- Szenarien
def scenarios(a: Assessment) -> dict[str, str]:
    d = a.snaps.get("1d") or a.snaps.get("4h") or next(iter(a.snaps.values()), None)
    if d is None:
        return {}
    px = a.quote.price if a.quote else d.close
    atr_v = d.atr if np.isfinite(d.atr) else 0.0
    S = d.supports + [math.nan] * 3
    R = d.resistances + [math.nan] * 3
    tfl = CLOSE_LABEL[d.tf]
    out: dict[str, str] = {}

    has_s, has_r = bool(np.isfinite(S[0])), bool(np.isfinite(R[0]))
    no_sup = "Unter dem aktuellen Kurs liegt im Analysezeitraum kein historischer Wendepunkt (Kurs auf Zeitraum-Tief)."
    no_res = "Über dem aktuellen Kurs liegt im Analysezeitraum kein historischer Wendepunkt (Kurs nahe Zeitraum-Hoch)."
    out["bull"] = (
        (f"Solange der Kurs über der Unterstützung {_fmt(S[0])} bleibt, ist die Struktur intakt. " if has_s else
         "Eine Stabilisierung auf dem aktuellen Niveau wäre die Voraussetzung für eine Erholung. ")
        + (f"Ein {tfl} über {_fmt(R[0])} würde den Weg in Richtung des nächsten historischen Widerstands "
           + (f"{_fmt(R[1])} öffnen." if np.isfinite(R[1]) else "freimachen (darüber kein weiterer Wendepunkt im Zeitraum).")
           if has_r else no_res)
    )
    out["bear"] = (
        (f"Ein {tfl} unter {_fmt(S[0])} würde die Unterstützung brechen"
         + (f"; nächste historische Unterstützungszone: {_fmt(S[1])}." if np.isfinite(S[1]) else
            "; darunter kein weiterer Wendepunkt im Zeitraum.") if has_s else
         no_sup + " Weitere Abgaben sind ohne technische Auffangzone möglich.")
        + (f" Scheitert der Kurs am Widerstand {_fmt(R[0])}, bliebe der Abwärtsdruck bestehen." if has_r else "")
    )
    if has_s and has_r:
        out["neutral"] = (f"Seitwärtsbewegung zwischen {_fmt(S[0])} und {_fmt(R[0])}, solange keiner der beiden "
                          f"Bereiche per {tfl} nachhaltig überwunden wird.")
    elif has_r:
        out["neutral"] = (f"Bodenbildung unterhalb von {_fmt(R[0])}: Der Kurs pendelt sich ein, ohne diesen Bereich "
                          f"zurückzuerobern. {no_sup}")
    elif has_s:
        out["neutral"] = (f"Konsolidierung oberhalb von {_fmt(S[0])} ohne neue Hochs. {no_res}")
    else:
        out["neutral"] = "Keine abgegrenzte Handelsspanne erkennbar."
    if a.direction > 0:
        lvl = next((s for s in d.supports if s < px), math.nan)
        broke = [s for s in a.signals if s.category == "ausbruch" and s.direction > 0]
        if broke and np.isfinite(S[0]):
            out["entry"] = (f"Analytisches Szenario (kein Handelssignal): Rücktest des Ausbruchsbereichs "
                            f"{_fmt(S[0])}–{_fmt(S[0] + 0.5 * atr_v)} mit anschließender Stabilisierung.")
        elif np.isfinite(lvl):
            out["entry"] = (f"Analytisches Szenario (kein Handelssignal): Bestätigung im Bereich "
                            f"{_fmt(lvl)}–{_fmt(lvl + 0.5 * atr_v)} (Unterstützung + halbe Tagesschwankung).")
        out["invalid"] = (f"Die bullische Einschätzung gilt nicht mehr bei einem {tfl} unter "
                          f"{_fmt((lvl if np.isfinite(lvl) else px) - atr_v)} (Unterstützung minus 1 ATR).")
    else:
        lvl = next((r for r in d.resistances if r > px), math.nan)
        broke = [s for s in a.signals if s.category == "ausbruch" and s.direction < 0]
        if broke and np.isfinite(R[0]):
            out["entry"] = (f"Analytisches Szenario (kein Handelssignal): Rücktest des gebrochenen Bereichs "
                            f"{_fmt(R[0] - 0.5 * atr_v)}–{_fmt(R[0])} von unten.")
        elif np.isfinite(lvl):
            out["entry"] = (f"Analytisches Szenario (kein Handelssignal): Abprall im Bereich "
                            f"{_fmt(lvl - 0.5 * atr_v)}–{_fmt(lvl)} (Widerstand minus halbe Tagesschwankung).")
        out["invalid"] = (f"Die bärische Einschätzung gilt nicht mehr bei einem {tfl} über "
                          f"{_fmt((lvl if np.isfinite(lvl) else px) + atr_v)} (Widerstand plus 1 ATR).")

    risks = []
    w = a.snaps.get("1w")
    if w and ((a.direction > 0 and w.trend == "abwärts") or (a.direction < 0 and w.trend == "aufwärts")):
        risks.append("Signal läuft gegen den übergeordneten Wochentrend.")
    if a.direction > 0 and np.isfinite(d.rsi) and d.rsi > 70:
        risks.append(f"RSI bereits überkauft ({d.rsi:.0f}) – Rückschlaggefahr erhöht.")
    if a.direction < 0 and np.isfinite(d.rsi) and d.rsi < 30:
        risks.append(f"RSI bereits überverkauft ({d.rsi:.0f}) – Gegenbewegungen möglich.")
    if np.isfinite(d.relvol) and d.relvol < 0.8:
        risks.append("Unterdurchschnittliches Volumen – Bewegung wenig bestätigt.")
    if a.quote and not a.quote.realtime:
        risks.append(f"Kursdaten laut Anbieter um ca. {a.quote.delay_min} Min verzögert.")
    risks.append("Termine (Quartalszahlen, Notenbank, Konjunkturdaten) können die Lage jederzeit ändern.")
    risks.append("Technische Muster scheitern häufig; dies ist keine Anlageberatung.")
    out["risks"] = " ".join(risks)
    return out


fmt = _fmt
