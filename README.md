# Market Intelligence – 24/7 News- und Markt-Alerts per E-Mail

> **Neu:** Kurzvideo-Automat (10 Storytime-Shorts/Tag für TikTok & YouTube) → siehe [SHORTS.md](SHORTS.md)

Überwacht Nachrichten und Märkte rund um die Uhr in der Cloud (GitHub Actions) und sendet
**jede relevante Meldung bzw. Marktkonstellation als einzelne E-Mail**. Dein Computer muss dafür
nicht laufen. Es werden **keine Handelsaufträge** ausgeführt.

```
Datenquellen (RSS, SEC EDGAR, Coinbase, Yahoo, CoinGecko)
   ↓  alle 5 Min (GitHub Actions, kostenlos)
News-Scan  +  technische Analyse (alle 15 Min, 6 Zeiteinheiten)
   ↓
Bewertung: Regeln (immer)  →  optional Claude-KI (nur mit API-Schlüssel)
   ↓
Relevanzfilter (ab MITTEL)  →  Duplikat-/Story-Kontrolle (72 h)  →  Cooldown
   ↓
Einzel-E-Mail (SMTP, z. B. Gmail)      +  System-Alert bei Quellenausfall
```

## Was getestet wurde (04.12.2026)

| Bereich | Ergebnis |
|---|---|
| 24 automatische Tests (Indikatoren, Signale, Bewertung, Duplikate, Erstlauf-Schutz, E-Mail-Limit, Ausfall-Alert/Erholung, KI-Pfad, E-Mail-Aufbau) | alle bestanden |
| News-Quellen live: Fed, EZB, SEC, BLS (CPI, Arbeitsmarkt, PPI, JOLTS), BEA, NVIDIA Newsroom, Cointelegraph, 17 Google-News-Suchen, SEC-8-K für alle 10 Aktien | alle funktionieren |
| Krypto-Kurse live (Coinbase): BTC/ETH/SOL in 5m/15m/1h/4h/1d/1w inkl. aller Indikatoren | funktioniert, Echtzeit |
| End-to-End-Lauf mit Live-Daten (Testmodus) | 143 Meldungen aus 6 h → 6 E-Mails; 1 echte Marktkonstellation erkannt (BTC −10,4 % bei 5,6× Volumen, Bruch des 20-Tage-Tiefs) |
| Yahoo Finance | **von GitHub-Servern gesperrt (429)** – ersetzt durch Twelve Data (live getestet: 5-Min- und Tageskerzen, alle Indikatoren) und FRED (live getestet) |
| Echter E-Mail-Versand | **noch nicht getestet** – braucht deine Zugangsdaten (Schritt 3) |

## Datenquellen

| Quelle | Daten | Echtzeit? | Kosten / Limits | Hinweis |
|---|---|---|---|---|
| Coinbase Exchange API | BTC, ETH, SOL Kerzen | **Echtzeit** | kostenlos, öffentlich, kein Schlüssel | offizielle API |
| Twelve Data (offizielle API) | 10 Aktien; Nasdaq 100, S&P 500, Dow, DAX, Gold, Silber, Öl, Dollar **über ETFs als Näherung** (QQQ, SPY, DIA, EWG, GLD, SLV, USO, UUP) | US-Börsenzeit: Echtzeit laut Anbieter; die tatsächliche Verzögerung wird je Kurs **gemessen** und angegeben | kostenlos: 800 Abrufe/Tag, 8/Min, nur private Nutzung; Schlüssel nötig | System braucht ca. 520 Abrufe/Tag (nur zu Börsenzeiten, Tageskerzen zwischengespeichert) |
| FRED (US-Notenbank St. Louis) | 10-jährige US-Rendite | Tageswert, ca. 1 Handelstag verzögert | kostenlos, ohne Schlüssel | offizielle Quelle |
| Yahoo Finance | nur Ausweichquelle, falls kein Twelve-Data-Schlüssel hinterlegt ist | – | inoffiziell | **sperrt GitHub-Server (429)** – getestet am 04.12.2026 |
| CoinGecko | Top-50-Krypto, außergewöhnliche 24-h-Bewegungen | ca. 1–5 Min | kostenlos, ~5–15 Abrufe/Min | nur Breitenmessung |
| Fed, EZB, SEC, BLS, BEA, NVIDIA (RSS) | Primärquellen | Veröffentlichung sofort im Feed | kostenlos | bevorzugte Quellen |
| SEC EDGAR 8-K | Pflichtmitteilungen der 10 Aktien (Zahlen, Übernahmen, Vorstandswechsel, Cybervorfälle …) | Minuten nach Einreichung | kostenlos, max. 10 Abrufe/s | verlangt Kontakt-E-Mail im Abruf (Secret `SEC_CONTACT_EMAIL`) |
| Google News RSS | Reuters, Bloomberg, WSJ, CNBC, Handelsblatt … (Schlagzeilen) | Minuten | kostenlos | nur Schlagzeile + Link, kein Volltext |

Nicht verwendet: TradingView (keine kostenlose API), CoinMarketCap (Schlüssel nötig, kein Mehrwert),
CoinDesk-RSS (sperrt automatisierte Abrufe, daher über Google News eingebunden).

**Grenzen, ehrlich:** GitHub startet geplante Läufe oft 3–15 Minuten verspätet. Realistisch kommen
Alerts also **5–20 Minuten nach Veröffentlichung**, nicht sekundengenau.

## Einrichtung (ca. 15 Minuten)

### 1. GitHub-Repository
1. Kostenloses Konto auf github.com, dann **New repository** → Name z. B. `market-intel`.
2. **Öffentlich (public)** wählen: Nur dann sind Läufe alle 5 Minuten unbegrenzt kostenlos.
   Deine Secrets (Passwörter, Schlüssel) bleiben auch in öffentlichen Repos verborgen.
   *Privat* geht auch, dann reichen die 2.000 Freiminuten nur für ca. einen Lauf alle 30 Minuten:
   in `.github/workflows/monitor.yml` `*/5` durch `*/30` ersetzen.
3. Alle Dateien dieses Ordners hochladen (oder mich per GitHub-Verknüpfung pushen lassen).

### 2. Gmail-App-Passwort (sicherer als dein echtes Passwort)
1. Google-Konto → Sicherheit → **Bestätigung in zwei Schritten** aktivieren (falls noch nicht).
2. https://myaccount.google.com/apppasswords → App-Name „Market Intel“ → 16-stelliges Passwort kopieren.
   Es kann nur E-Mails senden/lesen und ist jederzeit dort widerrufbar.

### 3. Secrets im Repository eintragen
Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Wert |
|---|---|
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `465` |
| `SMTP_USER` | deine Gmail-Adresse |
| `SMTP_PASSWORD` | das 16-stellige App-Passwort |
| `ALERT_TO` | Empfängeradresse der Alerts |
| `SEC_CONTACT_EMAIL` | eine Kontaktadresse (SEC-Pflicht) |
| `TWELVEDATA_API_KEY` | kostenloser Schlüssel von twelvedata.com (für Aktien/Indizes/Rohstoffe) |
| `GROQ_API_KEY` | *optional, kostenlos*: KI-Einschätzung der Marktauswirkung (siehe unten) |
| `ANTHROPIC_API_KEY` | *optional, kostenpflichtig*: KI-Bewertung mit Claude (hat Vorrang vor Groq) |
| `HEALTHCHECK_URL` | *optional*, siehe „Ausfallsicherheit“ |

Passwörter **nie** in den Chat oder in Dateien schreiben, nur in die GitHub-Secrets.

### 4. Testen und starten
1. Reiter **Actions** → Workflows aktivieren, falls nachgefragt.
2. **market-intel-monitor → Run workflow** mit `test-email` → Test-E-Mail muss ankommen.
3. **Run workflow** mit `run` → Erstlauf: Du erhältst „Market Intelligence gestartet“ mit einer
   Liste funktionierender und fehlerhafter Quellen. Alte Meldungen werden dabei nur registriert,
   nicht verschickt (keine E-Mail-Flut).
4. Ab dann läuft alles automatisch alle 5 Minuten.

## Marktauswirkung in jeder Nachrichten-E-Mail

Abschnitt 3 jeder News-E-Mail beschreibt die mögliche Auswirkung, je nach Ausbaustufe:

| Stufe | Kosten | Inhalt |
|---|---|---|
| Ohne Schlüssel | 0 € | typische Wirkungsmuster des erkannten Themas (z. B. „Exportkontrolle: meist negativ für Chipkonzerne“) |
| **Groq** (Secret `GROQ_API_KEY`, empfohlen) | **0 €** (kostenloser Plan, ~1000 Anfragen/Tag, keine Kreditkarte) | KI-Einschätzung je betroffenem Markt mit Richtung und Begründung, Hintergrund, Faktenprüfung |
| Claude API (Secret `ANTHROPIC_API_KEY`) | ab ca. 2 $/Monat | wie Groq, in der Regel genauer |

Zusätzlich wird die **tatsächliche Kursreaktion gemessen** (Kurs vor der Meldung → aktueller Kurs) und
in den Markt-Briefings zu jeder Meldung angezeigt – echte Zahlen statt Prognose.

Groq einrichten: auf console.groq.com kostenlos registrieren → „API Keys“ → „Create API Key“ →
als Secret `GROQ_API_KEY` eintragen → unter Actions „Run workflow“ mit `test-ai` prüfen.

## KI-Bewertung mit Claude (optional, kostenpflichtig)

Ohne Schlüssel bewertet das System per Regelwerk (Schlagworte, Quellenqualität, betroffene Märkte,
Story-Bündelung). Das ist kostenlos, liefert aber keine inhaltliche Einordnung („Positiv/Negativ“,
Hintergrund) und ist weniger treffsicher.

Mit `ANTHROPIC_API_KEY` (Konto unter console.anthropic.com, Abrechnung nach Verbrauch) bewertet
Claude jede vorgefilterte Meldung (ca. 130 pro Tag): Relevanz, Hintergrund, Marktauswirkung,
Zeithorizont, Faktenprüfung (bestätigt/unklar/Gerücht) und ob es ein wesentliches Update zu einer
bereits gemeldeten Story ist. Claude darf dabei **nur Fakten aus der Meldung** verwenden.

Geschätzte Kosten (Modell in `config/watchlist.yaml` → `llm_model`):

| Modell | ca. pro Monat |
|---|---|
| `claude-haiku-5-5` | ~2 $ |
| `claude-sonnet-5-5` | ~30 $ |
| `claude-opus-5-5` (Voreinstellung) | ~60 $ |

Schätzung aus realem Meldungsaufkommen; tatsächlicher Verbrauch steht in `state.json` → `llm_usage`.
Lege in der Anthropic Console ein Ausgabenlimit fest.

## Ausfallsicherheit

- **Wiederholungsversuche** bei Netzfehlern; ausgefallene Quelle wird im Lauf übersprungen (Schutzschalter).
- **Quellenüberwachung:** Ist eine Quelle 6 Läufe in Folge (~30 Min) fehlerhaft →
  `[SYSTEM ALERT]`-E-Mail; bei Erholung → `[SYSTEM] wieder verfügbar`.
- **Veraltete Kurse:** Kurse älter als 30 Min (+ Anbieterverzögerung) bei offenem Markt → Alert;
  Intraday-Signale aus nicht aktuellen Daten werden ignoriert und gekennzeichnet.
- **Komplettausfall:** GitHub schickt bei fehlgeschlagenen Läufen automatisch eine E-Mail.
  Gegen „läuft gar nicht mehr“ (z. B. deaktivierter Zeitplan) empfiehlt sich ein kostenloser
  Totmannschalter: Konto auf healthchecks.io, Check mit Periode 10 Min/Grace 30 Min anlegen,
  Ping-URL als Secret `HEALTHCHECK_URL` eintragen. Bleiben Pings aus, mailt healthchecks.io dich.
- **Keepalive:** monatlicher Mini-Commit, damit GitHub den Zeitplan nicht nach 60 Tagen pausiert.
- **Duplikate:** Link + Titel werden 7 Tage gespeichert; gleiche Storys aus anderen Medien werden
  72 h gebündelt; erneute Meldung nur bei wesentlicher Änderung (`[MARKET ALERT – UPDATE]`).
- Höchstens 12 E-Mails pro Lauf; der Rest folgt im nächsten Lauf (nichts geht verloren).

## Anpassen

Alles in `config/watchlist.yaml`: Aktien/Coins/Indizes hinzufügen, Feeds und Google-News-Suchen
ändern, Mindestrelevanz (`min_news_relevance`), Analyse-Intervall, Cooldown, Signalschwelle.

## Technische Analyse – Regeln

- Zeiteinheiten 5 Min, 15 Min, 1 Std, 4 Std, Tag, Woche; Indikatoren RSI, MACD, EMA20/50,
  SMA50/200, VWAP, ATR, Bollinger, relatives Volumen, relative Stärke zum Nasdaq 100,
  Unterstützungen/Widerstände (nur tatsächliche historische Wendepunkte), Divergenzen.
- Ein Alert erfordert **mindestens zwei unabhängige Signalkategorien** in dieselbe Richtung
  (z. B. Ausbruch + Volumen) und eine Mindeststärke; der Wochen-/Tagestrend fließt ein.
- Nur abgeschlossene Kerzen; keine erfundenen Kursziele oder Wahrscheinlichkeiten;
  Entry-Bereiche sind ausdrücklich analytische Szenarien, keine Handelssignale.

## Lokal ausführen (optional)

```bash
pip install -r requirements.txt pytest
python -m pytest -q                               # Tests
DRY_RUN=1 PYTHONPATH=src python -m mi run         # Testlauf, E-Mails landen in outbox/
```

## Marktüberblick (nur die relevantesten Lagen)
Mo–Fr von 15:00 bis 21:00 Uhr deutscher Zeit wird alle 15 Minuten geprüft. Eine E-Mail **[MARKTÜBERBLICK]** kommt
nur, wenn es relevante neue Lagen gibt – höchstens 5 Märkte, sortiert nach Wichtigkeit (Signalstärke, Tagesbewegung,
Kurs an einer Entscheidungsmarke). Unveränderte Lagen werden höchstens alle 3 Stunden wiederholt.
Einstellbar im Abschnitt `digest` in `config/watchlist.yaml` (`window`, `max_items`, `min_relevance`, `repeat_hours`).
Einzelanalyse auf Anfrage: Workflow manuell starten mit `analyze Gold` (oder `analyze NVIDIA` usw.).

## Zuverlässiger Takt
GitHub startet geplante Workflows oft nur sporadisch (teils nur alle 30–60 Minuten). Darum läuft jeder geplante
Start ca. 5,5 Stunden und prüft darin selbst alle 5 Minuten (`python -m mi loop`). Kommt währenddessen ein neuer
geplanter Start, wartet er und übernimmt direkt danach. Zusätzlich startet jeder Überwachungslauf am Ende den
nächsten selbst (Kette); der Zeitplan ist nur noch Reserve. Der Zustand wird etwa stündlich gesichert.
Stoppen: Actions → market-intel-monitor → „…“ → *Disable workflow*.
Manuelle Befehle (`test-email`, `test-ai`, `analyze …`) laufen sofort, ohne auf die Überwachung zu warten.

## Richtung und Chancenrate
Jede Nachrichten-E-Mail nennt eine **Richtung** (POSITIV / NEGATIV / UNKLAR – mit KI aus der Analyse, ohne KI aus
Signalwörtern der Schlagzeile) und für die betroffenen Märkte eine **Chancenrate**: wie oft der Kurs dieses Marktes
in den letzten ca. 2 Jahren bei vergleichbarer technischer Lage (Trend, RSI, Tagesbewegung) am nächsten Handelstag
bzw. nach 5 Handelstagen höher stand – mit Fallzahl und Normalwert. Das ist eine gemessene Häufigkeit, keine
sichere Vorhersage; die Nachricht selbst ist darin nicht enthalten. Auch Marktüberblick, Konstellations-E-Mails und
`analyze` zeigen die Chancenrate.
