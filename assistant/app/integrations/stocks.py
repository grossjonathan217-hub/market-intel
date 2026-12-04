"""Aktienkurse (Yahoo-Finance-Kursdaten, kostenlos, ohne Schlüssel)."""
from __future__ import annotations

import re

import httpx

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
SEARCH = "https://query2.finance.yahoo.com/v1/finance/search"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; assistent/1.0)"}

INDICES = {"^GSPC": "S&P 500", "^IXIC": "Nasdaq", "^DJI": "Dow Jones", "^GDAXI": "DAX"}


def format_quote(q: dict) -> str:
    arrow = "🟢" if (q.get("change_pct") or 0) >= 0 else "🔴"
    pct = f"{q['change_pct']:+.2f} %" if q.get("change_pct") is not None else "?"
    return f"{arrow} {q.get('name') or q['symbol']}: {q['price']:,.2f} {q.get('currency', '')} ({pct})"


class Stocks:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=15, headers=HEADERS)

    async def quote(self, symbol: str) -> dict:
        symbol = symbol.strip().upper()
        r = await self.client.get(CHART.format(symbol=symbol), params={"range": "5d", "interval": "1d"})
        if r.status_code == 404:
            raise ValueError(f"Kürzel '{symbol}' nicht gefunden")
        r.raise_for_status()
        res = (r.json().get("chart", {}).get("result") or [None])[0]
        if not res:
            raise ValueError(f"Keine Kursdaten für '{symbol}'")
        meta = res.get("meta", {})
        price = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        closes = [c for c in ((res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []) if c]
        if len(closes) >= 2:  # Vortag aus der Tagesreihe ist genauer als chartPreviousClose bei range=5d
            prev = closes[-2]
        if price is None:
            raise ValueError(f"Kein aktueller Kurs für '{symbol}'")
        return {"symbol": symbol, "name": meta.get("shortName") or meta.get("longName") or symbol,
                "price": float(price), "prev_close": prev, "currency": meta.get("currency", ""),
                "change_pct": ((price - prev) / prev * 100) if prev else None}

    async def resolve(self, query: str) -> str:
        """'Apple' -> 'AAPL'. Ein Kürzel wird direkt übernommen."""
        q = query.strip()
        if re.fullmatch(r"\^?[A-Za-z0-9.\-]{1,12}", q) and (q.isupper() or "." in q or q.startswith("^")):
            return q.upper()
        r = await self.client.get(SEARCH, params={"q": q, "quotesCount": 1, "newsCount": 0, "lang": "de-DE"})
        r.raise_for_status()
        quotes = r.json().get("quotes") or []
        if not quotes:
            raise ValueError(f"Keine Aktie zu '{query}' gefunden")
        return quotes[0]["symbol"]
