"""Regelbasierte Relevanzbewertung von Nachrichten (läuft immer, auch ohne KI).

Dient als (1) eigenständige Bewertung ohne KI und (2) kostensparender Vorfilter vor der KI.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .news import NewsItem

LEVELS = ["NIEDRIG", "MITTEL", "HOCH", "KRITISCH"]


def level_rank(lv: str) -> int:
    return LEVELS.index(lv) if lv in LEVELS else 0


# (Regex, Punkte, Kategorie) – englische und deutsche Begriffe
RULES: list[tuple[str, float, str]] = [
    # Notenbanken & Makro
    (r"\b(fomc|federal open market committee)\b.*\b(statement|decision)\b", 6, "Notenbank"),
    (r"\b(raises|cuts|lowers|hikes|holds|keeps|leaves)\b.*\b(rates?|interest)\b", 5, "Zinsentscheid"),
    (r"\b(rate (cut|hike|decision))\b|\bzinsentscheid|\bleitzins", 4, "Zinsentscheid"),
    (r"\b(monetary policy (decisions?|statement)|geldpolitische beschlüsse)\b", 6, "Zinsentscheid"),
    (r"\bpowell\b|\blagarde\b", 1.5, "Notenbank"),
    (r"\b(cpi|consumer price index|inflation|pce|ppi|producer price)\b", 4, "Inflation"),
    (r"\b(nonfarm payrolls?|payroll employment|job openings|jolts|jobs report|unemployment rate|employment situation|arbeitsmarkt)\b", 4, "Arbeitsmarkt"),
    (r"\b(gdp|gross domestic product)\b", 2, "Konjunktur"),
    (r"\b(treasury yields?|bond yields?|10-year)\b", 1.5, "Anleihen"),
    # Unternehmen
    (r"\b(earnings|quarterly results|q[1-4] results|beats estimates|misses estimates|revenue guidance|quartalszahlen)\b", 4, "Quartalszahlen"),
    (r"\b(guidance cut|cuts guidance|lowers (its )?(outlook|forecast|guidance)|profit warning|gewinnwarnung)\b", 6, "Gewinnwarnung"),
    (r"\b(raises (its )?(outlook|forecast|guidance))\b", 4, "Prognose"),
    (r"\b(to acquire|acquires|acquisition|merger|takeover|buyout|übernahme)\b", 4, "Übernahme"),
    (r"\b(partnership|strategic alliance|collaborat\w+|kooperation)\b", 1.5, "Kooperation"),
    (r"(\$\s?\d+(\.\d+)?\s?(billion|bn|trillion)\b|\bmilliarden\b)", 2, "Großvolumen"),
    (r"\b(order|contract|deal)\b", 1, "Auftrag"),
    (r"\b(layoffs?|job cuts|to cut \d+|stellenabbau|entlassungen)\b", 3, "Entlassungen"),
    (r"\b(ceo|cfo|chief executive)\b.*\b(steps down|resigns|ousted|departs|to leave|appointed|named)\b", 4, "Management"),
    (r"\b(launch(es)?|unveil(s|ed)?|announces?|introduces?)\b.*\b(chip|gpu|model|ai|product)\b", 1.5, "Produkt"),
    (r"\b(export (controls?|restrictions?|ban)|chip ban|entity list)\b", 5, "Exportkontrolle"),
    (r"\b(antitrust|doj|ftc|lawsuit|probe|investigation|fine[sd]?|kartell)\b", 2.5, "Regulierung/Recht"),
    (r"\b(senate|congress\w*|hearing|testif\w+|grill(ed|ing)|lawmakers|subpoena\w*|smuggl\w+)\b", 3, "Politik/Anhörung"),
    (r"\b(scandal|affair|accounting irregularit\w+|fraud)\b", 2, "Reputation"),
    (r"\b(stock split|buyback|share repurchase|dividend)\b", 2, "Kapitalmaßnahme"),
    (r"\b(downgrade[sd]?|upgrade[sd]?)\b", 1.5, "Analysten"),
    # Krypto
    (r"\b(etf)\b.*\b(approv\w+|reject\w+|filing|inflows?|outflows?)\b|\bspot (bitcoin|ether|solana) etf\b", 4, "ETF"),
    (r"\b(sec|cftc|regulat\w+|stablecoin bill|mica|crypto bill)\b", 2, "Krypto-Regulierung"),
    (r"\b(hack(ed)?|exploit(ed)?|stolen|breach|drained)\b", 4, "Sicherheitsvorfall"),
    (r"\b(treasury|reserve)\b.*\bbitcoin\b|\b(buys?|bought|purchases?|sells?|sold|dumps?)\b.*\b(bitcoin|btc|ether|eth)\b", 2.5, "Institutionelle Investition"),
    # Geopolitik & Markt
    (r"\b(tariffs?|sanctions?|trade war|zölle|handelskonflikt|embargo)\b", 3, "Handelskonflikt"),
    (r"\b(war|invasion|missile|airstrikes?|ceasefire|military|krieg)\b", 3, "Geopolitik"),
    (r"\b(plunge[sd]?|crash(es|ed)?|soar(s|ed)?|surge[sd]?|tumble[sd]?|sell-?off|rout|record high|all-time high|"
     r"lowest (level|since)|slump(s|ed)?|sinks?|rall(y|ies|ied)|(drops?|falls?|jumps?|loses|gains?) (nearly |almost |more than )?\d+(\.\d+)?%|"
     r"market cap|einbruch|rekordhoch)\b", 2.5, "Starke Kursbewegung"),
    (r"\b(halt(ed)?|bankrupt\w*|default|insolvenz|chapter 11)\b", 5, "Kritisches Ereignis"),
    (r"\b(shutdown|debt ceiling|government shutdown)\b", 2.5, "US-Politik"),
]
_COMPILED = [(re.compile(p, re.I), w, c) for p, w, c in RULES]

# Typische Füll- und Meinungsartikel ohne Nachrichtenwert
NOISE = re.compile(
    r"(stocks? to buy|should you (buy|sell)|is it too late|better buy|millionaire|prediction:|"
    r"\bmy (top|favorite)\b|could make you|\bforever\b|dividend stocks|\bbest \w+ stocks\b|"
    r"\b\d+ (reasons|things|stocks)\b|what to watch|here'?s why|price prediction|"
    r"how to (buy|invest)|the smartest|no-brainer|motley fool|week ahead|stock of the day)",
    re.I,
)
LOW_QUALITY_PUBLISHERS = re.compile(
    r"(motley fool|fool\.com|investorplace|24/7 wall st|zacks|gurufocus|benzinga|seeking alpha|"
    r"tipranks|marketbeat|nasdaq|ainvest|coinpedia|u\.today|finbold|thestreet|the street|yahoo finance video|"
    r"traders union|wisevoter|biggo|market periodical|tikr|tmgm|coinpaper|pluang|kalkine|simply wall st|"
    r"cryptorank|journalarta|stocktwits|invezz|briefs finance|coinfomania|trefis|gotrade|stock titan|"
    r"financefeeds|fourweekmba|blockchain news|crypto briefing|bitcoin news|coingape|watcher\.guru|"
    r"tradingview|fxstreet|marketscreener|insidermonkey|investing\.com india|basic tutorials)",
    re.I,
)
# Etablierte Redaktionen (Bonus). Unbekannte Medien über den Aggregator erhalten einen Abzug.
QUALITY_PUBLISHERS = re.compile(
    r"(reuters|bloomberg|financial times|\bft\b|wall street journal|wsj|cnbc|associated press|ap news|"
    r"new york times|washington post|barron'?s|marketwatch|investor'?s business daily|handelsblatt|"
    r"börsen-zeitung|faz|frankfurter allgemeine|tagesschau|spiegel|n-tv|wirtschaftswoche|manager magazin|"
    r"nikkei|the information|axios|politico|fortune|business insider|techcrunch|the verge|forbes|"
    r"globe and mail|coindesk|the block|decrypt|cointelegraph|dl news|federal reserve|european central bank|"
    r"sec\.gov|financial post|the economist|guardian|bbc)",
    re.I,
)
NEUTRAL_PUBLISHERS = re.compile(r"(yahoo|investing\.com|morningstar|kiplinger)", re.I)

# 8-K-Items mit Marktbedeutung
EDGAR_ITEMS = {
    "1.01": (3, "Wesentlicher Vertrag"), "1.05": (6, "Cybersicherheitsvorfall"),
    "2.01": (5, "Übernahme/Verkauf abgeschlossen"), "2.02": (4, "Geschäftszahlen"),
    "2.05": (4, "Restrukturierung/Kosten"), "2.06": (4, "Wertminderung"),
    "3.01": (5, "Börsennotierung gefährdet"), "4.02": (7, "Bilanzkorrektur"),
    "5.02": (2, "Management-/Vorstandswechsel"), "8.01": (1.5, "Sonstiges Ereignis"),
    "7.01": (1, "Reg-FD-Mitteilung"),
}


OUR_CB = re.compile(r"\b(fed|fomc|federal reserve|powell|ecb|ezb|european central bank|europäische zentralbank|lagarde)\b", re.I)


@dataclass
class RuleScore:
    score: float
    level: str
    categories: list[str] = field(default_factory=list)
    assets: list[str] = field(default_factory=list)
    noise: bool = False


def match_assets(text: str, cfg: dict) -> list[str]:
    found = []
    for group in ("stocks", "crypto", "macro_assets"):
        for a in cfg.get(group, []):
            names = [a["name"], *a.get("aliases", [])]
            if group == "stocks":
                names.append(a["symbol"])
            for n in names:
                if len(n) <= 4 and n.isupper():
                    pat = rf"(?<![\w$]){re.escape(n)}(?!\w)"  # Ticker case-sensitiv
                    flags = 0
                else:
                    pat = rf"(?<!\w){re.escape(n)}(?!\w)"
                    flags = re.I
                if re.search(pat, text, flags):
                    found.append(a["symbol"])
                    break
    return found


def score_item(it: NewsItem, cfg: dict) -> RuleScore:
    text = f"{it.title}. {it.summary}"
    cats: list[str] = []
    score = 0.0
    for rx, w, c in _COMPILED:
        if rx.search(it.title) or rx.search(it.summary[:300]):
            if c not in cats:
                cats.append(c)
                score += w
    if it.source_type == "filing":
        items = re.findall(r"\b(\d\.\d\d)\b", it.summary)
        best = 0.0
        for code in items:
            if code in EDGAR_ITEMS:
                w, c = EDGAR_ITEMS[code]
                cats.append(f"8-K {code}: {c}")
                best = max(best, w)
        score += best
    # Zins-/Notenbankthemen zählen nur bei Fed/EZB voll (z. B. nicht Indien, Türkei)
    if ("Zinsentscheid" in cats or "Notenbank" in cats) and not OUR_CB.search(text) \
            and it.source_type != "primary":
        score -= 4
        cats = [c for c in cats if c not in ("Zinsentscheid", "Notenbank")] + ["Andere Notenbank"]
    assets = sorted(set(match_assets(text, cfg) + it.tags))
    if assets:
        score += 1.5 + 0.5 * min(len(assets) - 1, 2)
    elif score > 0 and not any(c in cats for c in (
            "Zinsentscheid", "Notenbank", "Inflation", "Arbeitsmarkt", "Handelskonflikt", "Geopolitik",
            "Krypto-Regulierung", "ETF", "Sicherheitsvorfall", "Kritisches Ereignis", "Konjunktur")):
        score *= 0.5  # kein Bezug zu beobachteten Märkten und kein Makrothema
    if it.source_type in ("primary", "filing"):
        score += 1.5
        if any(c in cats for c in ("Zinsentscheid", "Notenbank", "Inflation", "Arbeitsmarkt")):
            score += 2
    elif it.source_type == "media":
        score += 1
    elif QUALITY_PUBLISHERS.search(it.publisher or ""):
        score += 1.5
    elif not NEUTRAL_PUBLISHERS.search(it.publisher or ""):
        score -= 1.5  # unbekanntes Medium
    noise = bool(NOISE.search(it.title)) or bool(LOW_QUALITY_PUBLISHERS.search(it.publisher or ""))
    if noise:
        score -= 4
    # Primärquellen ohne Schlagwort (z. B. Fed-Personalien) bleiben niedrig
    level = ("KRITISCH" if score >= 10 else "HOCH" if score >= 7 else "MITTEL" if score >= 4.5 else "NIEDRIG")
    return RuleScore(round(score, 1), level, cats, assets, noise)


# ---------------------------------------------------------------- Richtung aus der Schlagzeile
POS_WORDS = [r"beats?", r"tops?", r"surges?", r"soars?", r"jumps?", r"rall(y|ies)", r"climbs?", r"gains?", r"rises?",
             r"record (high|revenue|profit|sales)", r"raises? (guidance|forecast|outlook)", r"upgrades?", r"approv(es|ed|al)",
             r"wins?", r"partnership", r"buyback", r"cuts? (rates?|interest)", r"rate cut", r"inflows?",
             r"steigt", r"legt zu", r"rekord", r"erholt"]
NEG_WORDS = [r"miss(es|ed)?", r"plunges?", r"plummets?", r"tumbles?", r"sinks?", r"slumps?", r"falls?", r"drops?",
             r"slides?", r"crash(es)?", r"sell-?off", r"downgrades?", r"cuts? (guidance|forecast|outlook)",
             r"warns?", r"lawsuit", r"sues?", r"probe", r"investigation", r"fine[sd]?", r"ban(s|ned)?", r"tariffs?",
             r"sanctions?", r"recall", r"hack(ed)?", r"exploit", r"stolen", r"outflows?", r"layoffs?", r"delay(s|ed)?",
             r"raises? (rates?|interest)", r"rate hike", r"hotter", r"fällt", r"bricht ein", r"verlust", r"warnung"]


def headline_direction(title: str) -> tuple[int, list[str]]:
    """+1 positiv / −1 negativ / 0 unklar, anhand typischer Schlüsselwörter der Schlagzeile."""
    t = title.lower()
    pos = [m.group(0) for w in POS_WORDS if (m := re.search(rf"\b{w}\b", t))]
    neg = [m.group(0) for w in NEG_WORDS if (m := re.search(rf"\b{w}\b", t))]
    if len(pos) > len(neg):
        return 1, pos
    if len(neg) > len(pos):
        return -1, neg
    return 0, pos + neg
