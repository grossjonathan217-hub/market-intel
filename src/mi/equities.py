"""Aktien-, ETF- und Anleihedaten aus offiziellen kostenlosen Quellen.

- Twelve Data (kostenloser Basic-Plan, API-Schlüssel nötig): US-Aktien und ETFs.
  Limits: 800 Abrufe/Tag, 8/Minute; nur private Nutzung. Ein Abruf liefert bis zu
  5000 Kerzen, daher genügt *ein* 5-Minuten-Abruf je Wert für 5m/15m/1h/4h.
  Tageskerzen werden zwischengespeichert und höchstens alle 8 Stunden erneuert.
- FRED (Federal Reserve Bank of St. Louis): Tageswerte, z. B. 10-jährige US-Rendite.
  Ohne Schlüssel, offizielle Quelle, ca. 1 Handelstag verzögert.

Die Verzögerung wird nicht behauptet, sondern aus dem Zeitstempel der letzten Kerze gemessen.
"""
from __future__ import annotations

import io
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import net
from .prices import OHLCV, Quote, Series, _guard, _resample, _track, _weekly

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
TD_URL = "https://api.twelvedata.com/time_series"
TD_MIN_GAP = 7.8  # Sekunden zwischen Abrufen (8 pro Minute)
DAILY_MAX_AGE_H = 8
_last_td = 0.0


def td_enabled() -> bool:
    return bool(os.environ.get("TWELVEDATA_API_KEY", "").strip())


def us_market_open(now: datetime) -> bool:
    """Reguläre US-Handelszeit Mo–Fr 9:30–16:00 New York (Feiertage nicht berücksichtigt:
    an Feiertagen sind die Daten dann einfach nicht aktuell und werden ignoriert)."""
    t = now.astimezone(NY)
    if t.weekday() >= 5:
        return False
    mins = t.hour * 60 + t.minute
    return 9 * 60 + 30 <= mins < 16 * 60 + 10  # 10 Min Nachlauf für die letzten Kerzen


def td_series(symbol: str, interval: str, outputsize: int) -> pd.DataFrame:
    global _last_td
    _guard("twelvedata")
    wait = TD_MIN_GAP - (time.time() - _last_td)
    if wait > 0:
        time.sleep(wait)
    _last_td = time.time()
    key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    try:
        r = net.get(TD_URL, params={"symbol": symbol, "interval": interval, "outputsize": outputsize,
                                    "timezone": "UTC", "order": "asc"},
                    extra_headers={"Authorization": f"apikey {key}"}, timeout=30)
        j = r.json()
    except Exception as e:  # noqa: BLE001 – Meldung ohne URL/Schlüssel weitergeben
        _track("twelvedata", False)
        raise RuntimeError(f"Twelve Data {symbol} {interval}: {type(e).__name__}") from None
    if j.get("status") != "ok" or not j.get("values"):
        _track("twelvedata", False)
        raise RuntimeError(f"Twelve Data {symbol} {interval}: {j.get('code', '')} {str(j.get('message', ''))[:160]}")
    _track("twelvedata", True)
    df = pd.DataFrame(j["values"])
    df.index = pd.to_datetime(df["datetime"], utc=True)
    if "volume" not in df:
        df["volume"] = 0
    return df[OHLCV].astype(float).sort_index()


# ------------------------------------------------------------------ Tageskerzen-Cache
def _cache_dir() -> Path:
    d = Path(os.environ.get("STATE_FILE", "state/state.json")).parent / "prices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cached_daily(symbol: str, now: datetime) -> tuple[pd.DataFrame | None, bool]:
    """(Daten, noch frisch?)"""
    d = _cache_dir()
    f, meta = d / f"{symbol}_1d.csv", d / f"{symbol}_1d.json"
    if not f.exists() or not meta.exists():
        return None, False
    df = pd.read_csv(f, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    fetched = datetime.fromisoformat(json.loads(meta.read_text())["fetched"])
    return df, now - fetched < timedelta(hours=DAILY_MAX_AGE_H)


def _store_daily(symbol: str, df: pd.DataFrame, now: datetime) -> None:
    d = _cache_dir()
    df.to_csv(d / f"{symbol}_1d.csv")
    (d / f"{symbol}_1d.json").write_text(json.dumps({"fetched": now.isoformat()}))


def td_daily(symbol: str, now: datetime) -> tuple[pd.DataFrame, list[str]]:
    errs: list[str] = []
    cached, fresh = _cached_daily(symbol, now)
    if cached is not None and fresh:
        return cached, errs
    try:
        df = td_series(symbol, "1day", 600)
        _store_daily(symbol, df, now)
        return df, errs
    except Exception as e:  # noqa: BLE001
        errs.append(str(e))
        if cached is not None:
            return cached, errs  # ältere Kopie weiterverwenden
        raise RuntimeError("; ".join(errs)) from None


# ------------------------------------------------------------------ Lader
def load_td_asset(td_symbol: str, note: str = "", now: datetime | None = None
                  ) -> tuple[dict[str, Series], Quote | None, list[str]]:
    now = now or datetime.now(timezone.utc)
    src = "Twelve Data (offizielle API, kostenloser Plan)" + (f" – {note}" if note else "")
    out: dict[str, Series] = {}
    errs: list[str] = []
    quote = None
    is_open = us_market_open(now)
    if is_open:
        try:
            d5 = td_series(td_symbol, "5min", 5000)
            out["5m"] = Series(d5, "5m", src, realtime=True)
            out["15m"] = Series(_resample(d5, "15min"), "15m", src, realtime=True)
            # Stundenkerzen der US-Börse beginnen um :30 New York -> Raster an 9:30 ausrichten
            h1 = d5.resample("60min", offset="30min").agg(
                {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
            out["1h"] = Series(h1, "1h", src, realtime=True)
            out["4h"] = Series(_resample(d5, "4h"), "4h", src, realtime=True)
            end = d5.index[-1] + pd.Timedelta(minutes=5)
            age = (pd.Timestamp(now) - end).total_seconds() / 60
            quote = Quote(float(d5["close"].iloc[-1]), min(end.to_pydatetime(), now), src,
                          realtime=age <= 7, delay_min=max(0, int(round(age))), market_state="geöffnet")
        except Exception as e:  # noqa: BLE001
            errs.append(str(e))
    try:
        dd, e2 = td_daily(td_symbol, now)
        errs += e2
        out["1d"] = Series(dd, "1d", src, realtime=False)
        out["1w"] = Series(_weekly(dd), "1w", src, realtime=False)
        if quote is None:
            last = dd.index[-1]
            quote = Quote(float(dd["close"].iloc[-1]), (last + pd.Timedelta(hours=20)).to_pydatetime()
                          if last + pd.Timedelta(hours=20) < pd.Timestamp(now) else now, src + " – letzter Tageswert",
                          realtime=False, delay_min=0, market_state="geöffnet" if is_open else "geschlossen")
    except Exception as e:  # noqa: BLE001
        errs.append(str(e))
    return out, quote, errs


def fred_daily(series_id: str) -> pd.DataFrame:
    _guard("fred")
    try:
        r = net.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series_id}, timeout=20)
    except Exception as e:  # noqa: BLE001
        _track("fred", False)
        raise RuntimeError(f"FRED {series_id}: {type(e).__name__}") from None
    _track("fred", True)
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "close"]
    df = df[pd.to_numeric(df["close"], errors="coerce").notna()].tail(700)
    df.index = pd.to_datetime(df["date"], utc=True)
    c = df["close"].astype(float)
    return pd.DataFrame({"open": c.shift(1).fillna(c), "high": c, "low": c, "close": c, "volume": 0.0})


def load_fred_asset(series_id: str) -> tuple[dict[str, Series], Quote | None, list[str]]:
    src = f"FRED – Federal Reserve Bank of St. Louis ({series_id}, Tageswerte, ca. 1 Handelstag verzögert)"
    try:
        df = fred_daily(series_id)
    except Exception as e:  # noqa: BLE001
        return {}, None, [str(e)]
    df[["open", "high", "low"]] = df[["open", "high", "low"]].astype(float)
    df["high"] = df[["open", "close"]].max(axis=1)
    df["low"] = df[["open", "close"]].min(axis=1)
    last = df.index[-1]
    q = Quote(float(df["close"].iloc[-1]), (last + pd.Timedelta(hours=21)).to_pydatetime(), src,
              realtime=False, delay_min=0, market_state="Tageswert")
    return {"1d": Series(df, "1d", src, realtime=False), "1w": Series(_weekly(df), "1w", src, realtime=False)}, q, []
