"""Chancenrate: gemessene historische Häufigkeit steigender Kurse bei vergleichbarer Lage.

Methode (für jeden Markt einzeln, aus seiner eigenen Tageskurs-Historie, ca. 2–3 Jahre):
  Lage eines Tages = Trend (Kurs über/unter 50-Tage-Linie) + RSI-Bereich + Tagesbewegung.
  Gesucht werden alle früheren Tage mit derselben Lage; gezählt wird, wie oft der Kurs
  1 bzw. 5 Handelstage später höher stand. Bei zu wenigen Fällen wird die Lage gröber gefasst.

Das ist eine Statistik über die Vergangenheit, keine Vorhersage: Nachrichten, Termine und
Marktumfeld sind darin nicht berücksichtigt. Fallzahl und Vergleichswert (alle Tage) werden
immer mit ausgegeben, damit erkennbar ist, ob die Lage überhaupt vom Normalfall abweicht.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import indicators

MIN_CASES = 25


def _dir() -> Path:
    d = Path(os.environ.get("STATE_FILE", "state/state.json")).parent / "prices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file(sym: str) -> Path:
    return _dir() / f"closes_{re.sub(r'[^A-Za-z0-9]+', '_', sym)}.csv"


def save_closes(sym: str, df: pd.DataFrame) -> None:
    """Merkt sich die Tagesschlusskurse (vom Marktlauf), damit auch News-E-Mails sie nutzen können."""
    try:
        df[["close"]].astype(float).to_csv(_file(sym))
    except Exception:  # noqa: BLE001
        pass


def load_closes(sym: str) -> pd.Series | None:
    f = _file(sym)
    if not f.exists():
        return None
    s = pd.read_csv(f, index_col=0)["close"].astype(float)
    return s if len(s) >= 120 else None


@dataclass
class Chance:
    horizon: int
    p_up: float     # Anteil Fälle mit höherem Kurs nach `horizon` Handelstagen
    n: int          # Anzahl vergleichbarer Fälle
    base: float     # Anteil über alle Tage (Vergleichswert)
    median: float   # mittlere (Median-)Veränderung in % in den vergleichbaren Fällen
    setup: str      # Beschreibung der Lage
    since: str


def _features(c: pd.Series) -> pd.DataFrame:
    ema50 = c.ewm(span=50, adjust=False).mean()
    r = indicators.rsi(c)
    ret = c.pct_change()
    return pd.DataFrame({
        "trend": np.where(c > ema50, "über", "unter"),
        "rsi": pd.cut(r, [-1, 30, 45, 55, 70, 101], labels=["unter 30", "30–45", "45–55", "55–70", "über 70"]),
        "ret": pd.cut(ret, [-np.inf, -0.02, -0.005, 0.005, 0.02, np.inf],
                      labels=["Tagesverlust über 2 %", "leichter Verlust", "kaum verändert", "leichter Gewinn",
                              "Tagesgewinn über 2 %"]),
    }, index=c.index)


def compute(closes: pd.Series, price: float | None = None, horizons=(1, 5)) -> list[Chance]:
    c = closes.dropna().astype(float)
    if price is not None and np.isfinite(price) and price > 0:
        c = pd.concat([c, pd.Series([price], index=[str(c.index[-1]) + "+live"])])
    if len(c) < 120:
        return []
    feats = _features(c)
    now = feats.iloc[-1]
    out = []
    for h in horizons:
        fwd = (c.shift(-h) / c - 1)
        valid = feats.iloc[60:].index.intersection(fwd.dropna().index)
        if len(valid) < MIN_CASES:
            continue
        hist = feats.loc[valid]
        f = fwd.loc[valid]
        base = float((f > 0).mean())
        chosen = None
        for cols in (["trend", "rsi", "ret"], ["trend", "rsi"], ["trend"]):
            m = np.ones(len(hist), dtype=bool)
            for col in cols:
                m &= (hist[col] == now[col]).to_numpy()
            if m.sum() >= MIN_CASES:
                chosen = (cols, m)
                break
        if chosen is None:
            continue
        cols, m = chosen
        sel = f[m]
        desc = {"trend": f"Kurs {now['trend']} der 50-Tage-Linie", "rsi": f"RSI {now['rsi']}", "ret": str(now["ret"])}
        out.append(Chance(h, float((sel > 0).mean()), int(m.sum()), base, float(sel.median() * 100),
                          ", ".join(desc[x] for x in cols), str(c.index[60])[:7]))
    return out


def label(p: float) -> str:
    if p >= 0.55:
        return "eher positiv"
    if p <= 0.45:
        return "eher negativ"
    return "ausgeglichen"


def pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def lines(name: str, res: list[Chance]) -> list[str]:
    if not res:
        return [f"{name}: zu wenig Kurshistorie für eine Chancenrate"]
    parts = []
    for r in res:
        span = "nächster Handelstag" if r.horizon == 1 else f"in {r.horizon} Handelstagen"
        parts.append(f"{span}: steigend {pct(r.p_up)} / fallend {pct(1 - r.p_up)} ({label(r.p_up)})")
    r0 = res[-1]
    med = f"{r0.median:+.1f} %".replace(".", ",")
    edge = r0.p_up - r0.base
    cmp = ("entspricht etwa dem Normalwert – kein besonderer Vorteil" if abs(edge) < 0.05 else
           f"{abs(edge) * 100:.0f} Prozentpunkte {'über' if edge > 0 else 'unter'} dem Normalwert")
    y, m = r0.since[:4], r0.since[5:7]
    return [f"{name}: " + " · ".join(parts) +
            f"\n   5-Tage-Wert {cmp} (an {pct(r0.base)} aller Tage stieg der Kurs). Grundlage: {r0.n} vergleichbare "
            f"Tage seit {m}/{y} ({r0.setup}); typische Veränderung {med} in {r0.horizon} Tagen."]


NOTE = ("Chancenrate = gemessene Häufigkeit in der Kursgeschichte dieses Marktes bei vergleichbarer technischer "
        "Lage, KEINE sichere Vorhersage. Die konkrete Nachricht und künftige Ereignisse sind darin nicht enthalten. "
        "Werte nahe 50 % bedeuten: keine erkennbare Tendenz.")


def for_symbols(symbols: list[str], names: dict, prices: dict | None = None) -> list[str]:
    out = []
    for s in symbols:
        c = load_closes(s)
        if c is None:
            out.append(f"{names.get(s, s)}: noch keine gespeicherte Kurshistorie (folgt nach dem nächsten Marktlauf)")
            continue
        out += lines(names.get(s, s), compute(c, (prices or {}).get(s)))
    return out
