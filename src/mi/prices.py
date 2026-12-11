"""Kursdaten aus kostenlosen Quellen.

Quellen (Stand der Prüfung, siehe README):
- Coinbase Exchange API (offiziell, öffentlich, ohne Schlüssel): Krypto in Echtzeit.
- Yahoo Finance Chart-Endpunkt (inoffiziell, keine API-Garantie): Aktien, Indizes,
  Futures. US-Aktien i. d. R. nahezu Echtzeit, viele Indizes/Futures verzögert.
  Die tatsächliche Verzögerung wird aus den Metadaten gelesen und ausgewiesen.
- Stooq (CSV, Tagesdaten): Ausweichquelle für Tageskerzen.
"""
from __future__ import annotations

import io
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from . import net

log = logging.getLogger(__name__)

OHLCV = ["open", "high", "low", "close", "volume"]


@dataclass
class Series:
    """Kerzen einer Zeiteinheit plus Herkunftsangaben."""

    df: pd.DataFrame  # Index: UTC-Zeitstempel (Kerzenbeginn), Spalten OHLCV
    timeframe: str
    source: str
    realtime: bool
    delay_min: int = 0  # vom Anbieter angegebene Verzögerung
    notes: list[str] = field(default_factory=list)

    @property
    def last_ts(self) -> pd.Timestamp | None:
        return None if self.df.empty else self.df.index[-1]


@dataclass
class Quote:
    price: float
    ts: datetime  # Zeitpunkt des letzten Kurses (UTC)
    source: str
    realtime: bool
    delay_min: int
    market_state: str = "unbekannt"

    def age_min(self, now: datetime | None = None) -> float:
        now = now or datetime.now(timezone.utc)
        return (now - self.ts).total_seconds() / 60


# ------------------------------------------------------------------ Schutzschalter
# Fällt eine Quelle in einem Lauf mehrfach aus (z. B. 429 Rate-Limit), wird sie für den Rest
# des Laufs übersprungen, statt jeden Abruf erneut warten zu lassen.
_fails: dict[str, int] = {}
BREAKER = 3


def _guard(source: str) -> None:
    if _fails.get(source, 0) >= BREAKER:
        raise RuntimeError(f"{source}: in diesem Lauf nach {BREAKER} Fehlern übersprungen")


def _track(source: str, ok: bool) -> None:
    _fails[source] = 0 if ok else _fails.get(source, 0) + 1


def reset_breakers() -> None:
    _fails.clear()


# ------------------------------------------------------------------ Yahoo
def yahoo_chart(symbol: str, interval: str, rng: str) -> tuple[pd.DataFrame, dict]:
    _guard("yahoo")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    try:
        r = net.get(url, params={"interval": interval, "range": rng, "includePrePost": "false"})
    except Exception:
        _track("yahoo", False)
        raise
    _track("yahoo", True)
    data = r.json()["chart"]
    if data.get("error"):
        raise RuntimeError(f"Yahoo-Fehler {symbol}: {data['error']}")
    res = data["result"][0]
    meta = res.get("meta", {})
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame(
        {k: q.get(k) for k in OHLCV},
        index=pd.to_datetime(ts, unit="s", utc=True),
    )
    df = df.dropna(subset=["close"]).astype(float)
    df["volume"] = df["volume"].fillna(0)
    return df, meta


def _resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    if df.empty:
        return df
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    out = df.resample(rule, label="left", closed="left").agg(agg)
    return out.dropna(subset=["close"])


def _weekly(df: pd.DataFrame) -> pd.DataFrame:
    """Wochenkerzen Montag–Sonntag (UTC)."""
    if df.empty:
        return df
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    out = df.resample("W-MON", label="left", closed="left").agg(agg)
    return out.dropna(subset=["close"])


def _meta_quote(meta: dict, source: str) -> Quote | None:
    price = meta.get("regularMarketPrice")
    t = meta.get("regularMarketTime")
    if price is None or t is None:
        return None
    delay = int(meta.get("exchangeDataDelayedBy") or 0)
    now = time.time()
    state = "unbekannt"
    period = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    if period.get("start") and period.get("end"):
        state = "geöffnet" if period["start"] <= now <= period["end"] else "geschlossen"
    return Quote(
        price=float(price),
        ts=datetime.fromtimestamp(t, tz=timezone.utc),
        source=source,
        realtime=delay == 0,
        delay_min=delay,
        market_state=state,
    )


def stooq_daily(symbol: str) -> pd.DataFrame:
    _guard("stooq")
    url = "https://stooq.com/q/d/l/"
    try:
        r = net.get(url, params={"s": symbol, "i": "d"}, timeout=10)
    except Exception:
        _track("stooq", False)
        raise
    _track("stooq", True)
    text = r.text.strip()
    if not text or text.lower().startswith(("no data", "<")):
        raise RuntimeError(f"Stooq liefert keine Daten für {symbol}")
    df = pd.read_csv(io.StringIO(text))
    df.columns = [c.lower() for c in df.columns]
    df.index = pd.to_datetime(df["date"], utc=True)
    if "volume" not in df:
        df["volume"] = 0.0
    return df[OHLCV].astype(float).tail(600)


def _stooq_symbol(yahoo_symbol: str) -> str | None:
    mapping = {"^GSPC": "^spx", "^NDX": "^ndx", "^DJI": "^dji", "^GDAXI": "^dax",
               "GC=F": "gc.f", "SI=F": "si.f", "CL=F": "cl.f"}
    if yahoo_symbol in mapping:
        return mapping[yahoo_symbol]
    if yahoo_symbol.isalpha():
        return f"{yahoo_symbol.lower()}.us"
    return None


def load_yahoo_asset(symbol: str) -> tuple[dict[str, Series], Quote | None, list[str]]:
    """Lädt alle Zeiteinheiten mit nur drei Anfragen (5m, 1h, 1d) und resampelt."""
    errors: list[str] = []
    out: dict[str, Series] = {}
    quote: Quote | None = None
    src = "Yahoo Finance (inoffizielle Chart-Schnittstelle)"

    def mk(df, tf, meta):
        delay = int(meta.get("exchangeDataDelayedBy") or 0)
        return Series(df, tf, src, realtime=delay == 0, delay_min=delay)

    try:
        df5, meta = yahoo_chart(symbol, "5m", "5d")
        quote = _meta_quote(meta, src)
        out["5m"] = mk(df5, "5m", meta)
        out["15m"] = mk(_resample(df5, "15min"), "15m", meta)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{symbol} 5m: {e}")
    try:
        df1h, meta = yahoo_chart(symbol, "60m", "3mo")
        quote = quote or _meta_quote(meta, src)
        out["1h"] = mk(df1h, "1h", meta)
        out["4h"] = mk(_resample(df1h, "4h"), "4h", meta)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{symbol} 1h: {e}")
    try:
        dfd, meta = yahoo_chart(symbol, "1d", "2y")
        quote = quote or _meta_quote(meta, src)
        out["1d"] = mk(dfd, "1d", meta)
        out["1w"] = mk(_weekly(dfd), "1w", meta)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{symbol} 1d: {e}")
        st = _stooq_symbol(symbol)
        if st:
            try:
                dfd = stooq_daily(st)
                out["1d"] = Series(dfd, "1d", "Stooq (Tagesdaten, verzögert)", realtime=False, delay_min=15)
                out["1w"] = Series(_weekly(dfd), "1w", "Stooq (Tagesdaten, verzögert)", realtime=False, delay_min=15)
            except Exception as e2:  # noqa: BLE001
                errors.append(f"{symbol} Stooq: {e2}")
    return out, quote, errors


# ------------------------------------------------------------------ Coinbase
def coinbase_candles(product: str, granularity: int) -> pd.DataFrame:
    _guard("coinbase")
    url = f"https://api.exchange.coinbase.com/products/{product}/candles"
    try:
        r = net.get(url, params={"granularity": granularity})
    except Exception:
        _track("coinbase", False)
        raise
    _track("coinbase", True)
    rows = r.json()
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"Coinbase liefert keine Kerzen für {product}")
    df = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
    df.index = pd.to_datetime(df["time"], unit="s", utc=True)
    return df[OHLCV].astype(float).sort_index()


def load_crypto_asset(product: str, yahoo_symbol: str | None) -> tuple[dict[str, Series], Quote | None, list[str]]:
    errors: list[str] = []
    out: dict[str, Series] = {}
    quote = None
    src = "Coinbase Exchange API (offiziell, Echtzeit)"
    try:
        d5 = coinbase_candles(product, 300)
        out["5m"] = Series(d5, "5m", src, realtime=True)
        out["15m"] = Series(_resample(d5, "15min"), "15m", src, realtime=True)
        last = d5.index[-1] + pd.Timedelta(minutes=5)
        quote = Quote(float(d5["close"].iloc[-1]), min(last.to_pydatetime(), datetime.now(timezone.utc)),
                      src, True, 0, "24/7")
    except Exception as e:  # noqa: BLE001
        errors.append(f"{product} 5m: {e}")
    try:
        d1h = coinbase_candles(product, 3600)
        out["1h"] = Series(d1h, "1h", src, realtime=True)
        out["4h"] = Series(_resample(d1h, "4h"), "4h", src, realtime=True)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{product} 1h: {e}")
    daily = None
    if yahoo_symbol:
        try:
            daily, _ = yahoo_chart(yahoo_symbol, "1d", "2y")
            dsrc = "Yahoo Finance (Tageskerzen)"
        except Exception as e:  # noqa: BLE001
            errors.append(f"{yahoo_symbol} 1d: {e}")
    if daily is None:
        try:
            daily = coinbase_candles(product, 86400)
            dsrc = src
        except Exception as e:  # noqa: BLE001
            errors.append(f"{product} 1d: {e}")
    if daily is not None:
        out["1d"] = Series(daily, "1d", dsrc, realtime=True)
        out["1w"] = Series(_weekly(daily), "1w", dsrc, realtime=True)
    return out, quote, errors


# ------------------------------------------------------------------ CoinGecko
def coingecko_top(n: int = 50) -> list[dict]:
    url = "https://api.coingecko.com/api/v3/coins/markets"
    r = net.get(url, params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": n,
                             "page": 1, "price_change_percentage": "24h"})
    return r.json()
