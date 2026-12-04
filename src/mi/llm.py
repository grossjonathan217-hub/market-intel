"""Optionale KI-Bewertung mit der Claude API (nur aktiv, wenn ANTHROPIC_API_KEY gesetzt ist).

Claude erhält ausschließlich Titel, Kurztext, Quelle und Zeit einer Meldung und darf
keine Fakten hinzufügen. Hintergrund/Auswirkung sind als Einordnung gekennzeichnet.
"""
from __future__ import annotations

import json
import logging
import os

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {
        "relevance": {"type": "string", "enum": ["KRITISCH", "HOCH", "MITTEL", "NIEDRIG"]},
        "asset_label": {"type": "string"},
        "what_happened": {"type": "string"},
        "background": {"type": "string"},
        "impact": {"type": "string", "enum": ["Positiv", "Negativ", "Neutral", "Noch unklar"]},
        "impact_explanation": {"type": "string"},
        "horizon": {"type": "string", "enum": ["Kurzfristig", "Mittelfristig", "Langfristig"]},
        "confirmed": {"type": "array", "items": {"type": "string"}},
        "unclear": {"type": "array", "items": {"type": "string"}},
        "is_rumor": {"type": "boolean"},
        "same_story_as_previous": {"type": "boolean"},
        "material_update": {"type": "boolean"},
        "update_note": {"type": "string"},
    },
    "required": ["relevance", "asset_label", "what_happened", "background", "impact",
                 "impact_explanation", "horizon", "confirmed", "unclear", "is_rumor",
                 "same_story_as_previous", "material_update", "update_note"],
    "additionalProperties": False,
}

SYSTEM = """Du bist ein nüchterner Finanznachrichten-Analyst. Du bewertest EINE Meldung für einen privaten
Anleger, der folgende Märkte beobachtet: NVIDIA, AMD, Tesla, Microsoft, Apple, Amazon, Alphabet, Meta,
Broadcom, Palantir, Bitcoin, Ethereum, Solana, Nasdaq 100, S&P 500, Dow Jones, DAX, Gold, Silber, Öl,
US-Dollar sowie Fed/EZB, Inflation, Arbeitsmarkt, Anleihen, Geopolitik und Handelskonflikte.

Regeln:
- Verwende für "what_happened" und "confirmed" NUR Fakten, die im übergebenen Titel/Kurztext stehen.
  Erfinde keine Zahlen, Zitate, Kurse oder Details. Wenn der Kurztext dünn ist, sag das in "unclear".
- "background" und "impact_explanation" sind deine Einordnung (allgemeines Wissen), sachlich und
  vorsichtig formuliert, ohne Kursziele und ohne Wahrscheinlichkeiten.
- Gerüchte, "sources say", "reportedly", "laut Insidern" => is_rumor=true und als unbestätigt kennzeichnen.
- Relevanz streng vergeben: KRITISCH = sofort marktbewegend für beobachtete Märkte (z. B. Zinsentscheid,
  Gewinnwarnung, große Übernahme, Exportverbot für KI-Chips, ETF-Zulassung, großer Hack);
  HOCH = deutliche Bedeutung; MITTEL = beachtenswert; NIEDRIG = Meinungsartikel, Listen, Wiederholungen,
  Kleinigkeiten, Werbung, Kursrückblicke ohne neuen Anlass.
- Werden frühere bereits gemeldete Schlagzeilen mitgegeben: same_story_as_previous=true, wenn es um
  dasselbe Ereignis geht; material_update=true NUR wenn sich Fakten wesentlich geändert haben
  (z. B. Bestätigung eines Gerüchts, neue Zahlen, offizielle Stellungnahme). update_note erklärt die Änderung.
- Schreibe auf Deutsch, verständlich, präzise, ohne unnötige Fachbegriffe. Jeder Text höchstens 3 Sätze."""


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def analyze(item, rule, previous_titles: list[str], model: str) -> dict | None:
    """Liefert das JSON-Ergebnis oder None (dann regelbasierter Fallback)."""
    if not enabled():
        return None
    import anthropic

    client = anthropic.Anthropic(max_retries=3, timeout=60)
    pub = item.published.strftime("%Y-%m-%d %H:%M UTC") if item.published else "unbekannt"
    prev = "\n".join(f"- {t}" for t in previous_titles) or "(keine)"
    user = (
        f"Meldung:\nTitel: {item.title}\nKurztext: {item.summary or '(kein Kurztext)'}\n"
        f"Quelle/Feed: {item.source}\nUrsprüngliches Medium: {item.publisher or 'unbekannt'}\n"
        f"Quellentyp: {item.source_type}\nVeröffentlicht: {pub}\n"
        f"Regelbasierte Vorab-Kategorien: {', '.join(rule.categories) or '-'}\n"
        f"Betroffene beobachtete Märkte (Regel): {', '.join(rule.assets) or '-'}\n\n"
        f"Bereits gemeldete, möglicherweise gleiche Ereignisse (letzte 72 h):\n{prev}"
    )
    kwargs = dict(
        model=model,
        max_tokens=4000,
        system=SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": user}],
    )
    try:
        if "haiku" in model:
            resp = client.messages.create(**kwargs)
        else:
            # Server-seitiger Fallback, falls das Modell eine Anfrage ablehnt
            resp = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    except anthropic.AuthenticationError:
        log.error("Claude API: ungültiger API-Schlüssel")
        raise
    except anthropic.RateLimitError:
        log.warning("Claude API: Rate-Limit – regelbasierter Fallback")
        return None
    except anthropic.APIStatusError as e:
        log.warning("Claude API Fehler %s – regelbasierter Fallback", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Claude API nicht erreichbar – regelbasierter Fallback")
        return None
    if resp.stop_reason == "refusal":
        return None
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    u = resp.usage
    data["_usage"] = {"in": u.input_tokens, "out": u.output_tokens, "model": model}
    return data
