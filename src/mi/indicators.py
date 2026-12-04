"""Technische Indikatoren (reine pandas-Implementierung, nachvollziehbar und testbar)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI nach Wilder."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd,
                         "width": (2 * k * sd) / mid})


def vwap_session(df: pd.DataFrame) -> pd.Series:
    """Tages-VWAP (je Kalendertag UTC neu verankert). Nur für Intraday sinnvoll."""
    if df["volume"].sum() == 0:
        return pd.Series(np.nan, index=df.index)
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.floor("D")
    pv = (tp * df["volume"]).groupby(day).cumsum()
    vv = df["volume"].groupby(day).cumsum().replace(0, np.nan)
    return pv / vv


def relative_volume(vol: pd.Series, n: int = 20) -> pd.Series:
    base = vol.shift(1).rolling(n, min_periods=n).mean()
    return vol / base.replace(0, np.nan)


def swing_points(df: pd.DataFrame, window: int = 3) -> tuple[pd.Series, pd.Series]:
    """Lokale Hochs/Tiefs: Extremwert innerhalb ±window Kerzen."""
    span = 2 * window + 1
    hi = df["high"]
    lo = df["low"]
    is_hi = hi == hi.rolling(span, center=True).max()
    is_lo = lo == lo.rolling(span, center=True).min()
    return hi[is_hi], lo[is_lo]


def support_resistance(df: pd.DataFrame, price: float, atr_val: float, window: int = 3,
                       lookback: int = 250) -> tuple[list[float], list[float]]:
    """Clustert Umkehrpunkte zu Zonen. Liefert (Unterstützungen absteigend, Widerstände aufsteigend).

    Es werden ausschließlich historisch tatsächlich erreichte Hochs/Tiefs verwendet –
    keine berechneten Kursziele.
    """
    d = df.tail(lookback)
    highs, lows = swing_points(d, window)
    pts = sorted(list(highs.values) + list(lows.values))
    if not pts or not np.isfinite(atr_val) or atr_val <= 0:
        return [], []
    tol = 0.5 * atr_val
    clusters: list[list[float]] = []
    for p in pts:
        if clusters and p - clusters[-1][-1] <= tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    # Zonen mit nur einer Berührung zählen weniger; behalten, aber nach Stärke filtern
    levels = [(float(np.mean(c)), len(c)) for c in clusters]
    sup = sorted([lv for lv, n in levels if lv < price], reverse=True)
    res = sorted([lv for lv, n in levels if lv > price])
    return sup[:3], res[:3]


def bullish_divergence(close: pd.Series, osc: pd.Series, lows: pd.Series, max_age: int = 8) -> bool:
    """Kurs macht tieferes Tief, Oszillator höheres Tief (letzte zwei Swing-Tiefs)."""
    lows = lows.dropna()
    if len(lows) < 2:
        return False
    a, b = lows.index[-2], lows.index[-1]
    if close.index.get_loc(close.index[-1]) - close.index.get_loc(b) > max_age:
        return False
    return bool(lows[b] < lows[a] and osc.get(b, np.nan) > osc.get(a, np.nan) and osc.get(b, 100) < 45)


def bearish_divergence(close: pd.Series, osc: pd.Series, highs: pd.Series, max_age: int = 8) -> bool:
    highs = highs.dropna()
    if len(highs) < 2:
        return False
    a, b = highs.index[-2], highs.index[-1]
    if close.index.get_loc(close.index[-1]) - close.index.get_loc(b) > max_age:
        return False
    return bool(highs[b] > highs[a] and osc.get(b, np.nan) < osc.get(a, np.nan) and osc.get(b, 0) > 55)
