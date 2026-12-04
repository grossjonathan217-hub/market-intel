"""KI-Bewertung von Meldungen inklusive Einschätzung der Marktauswirkung.

Anbieter (der erste verfügbare wird verwendet):
1. Claude API (kostenpflichtig) – wenn ANTHROPIC_API_KEY gesetzt ist.
2. Groq (kostenloser Plan, ~1000 Anfragen/Tag, keine Kreditkarte) – wenn GROQ_API_KEY gesetzt ist.
Ohne Schlüssel: regelbasierte Bewertung (siehe scoring.py) mit typischen Auswirkungen je Thema.

Die KI erhält nur Titel, Kurztext, Quelle und Zeit einer Meldung und darf keine Fakten
hinzufügen. Die Einschätzung der Marktauswirkung ist ausdrücklich eine Einordnung, keine Prognose.
"""
from __future__ import annotations

import json
import logging
import os

log = logging.getLogger(__name__)

DIRECTIONS = ["Positiv", "Negativ", "Neutral", "Noch unklar"]
SCHEMA = {
    "type": "object",
    "properties": {
        "relevance": {"type": "string", "enum": ["KRITISCH", "HOCH", "MITTEL", "NIEDRIG"]},
        "asset_label": {"type": "string"},
        "what_happened": {"type": "string"},
        "background": {"type": "string"},
        "impact": {"type": "string", "enum": DIRECTIONS},
        "impact_explanation": {"type": "string"},
        "market_effects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "market": {"type": "string"},
                    "direction": {"type": "string", "enum": DIRECTIONS},
                    "reason": {"type": "string"},
                },
                "required": ["market", "direction", "reason"],
                "additionalProperties": False,
            },
        },
        "horizon": {"type": "string", "enum": ["Kurzfristig", "Mittelfristig", "Langfristig"]},
        "confirmed": {"type": "array", "items": {"type": "string"}},
        "unclear": {"type": "array", "items": {"type": "string"}},
        "is_rumor": {"type": "boolean"},
        "same_story_as_previous": {"type": "boolean"},
        "material_update": {"type": "boolean"},
        "update_note": {"type": "string"},
    },
    "required": ["relevance", "asset_label", "what_happened", "background", "impact",
                 "impact_explanation", "market_effects", "horizon", "confirmed", "unclear", "is_rumor",
                 "same_story_as_previous", "material_update", "update_note"],
    "additionalProperties": False,
}

SYSTEM = """Du bist ein nüchterner Finanznachrichten-Analyst. Du bewertest EINE Meldung für einen privaten
Anleger, der folgende Märkte beobachtet: NVIDIA, AMD, Tesla, Microsoft, Apple, Amazon, Alphabet, Meta,
Broadcom, Palantir, Bitcoin, Ethereum, Solana, Nasdaq 100, S&P 500, Dow Jones, DAX, Gold, Silber, Öl,
US-Dollar, US-Staatsanleihen sowie Fed/EZB, Inflation, Arbeitsmarkt, Geopolitik und Handelskonflikte.

Regeln:
- Verwende für "what_happened" und "confirmed" NUR Fakten, die im übergebenen Titel/Kurztext stehen.
  Erfinde keine Zahlen, Zitate, Kurse oder Details. Wenn der Kurztext dünn ist, sag das in "unclear".
- "background" und "impact_explanation" sind deine Einordnung (allgemeines Wissen), sachlich und
  vorsichtig formuliert, ohne Kursziele und ohne Wahrscheinlichkeiten.
- "market_effects": 1 bis 4 der beobachteten Märkte, die am deutlichsten betroffen sein könnten, je mit
  Richtung und einer kurzen Begründung des Wirkungsmechanismus (z. B. "höhere Zinsen belasten
  wachstumsstarke Technologiewerte"). Wenn die Richtung nicht seriös ableitbar ist: "Noch unklar".
  Keine Prozentangaben, keine Kursziele.
- Gerüchte, "sources say", "reportedly", "laut Insidern" => is_rumor=true und als unbestätigt kennzeichnen.
- Relevanz streng vergeben: KRITISCH = sofort marktbewegend für beobachtete Märkte (z. B. Zinsentscheid,
  Gewinnwarnung, große Übernahme, Exportverbot für KI-Chips, ETF-Zulassung, großer Hack);
  HOCH = deutliche Bedeutung; MITTEL = beachtenswert; NIEDRIG = Meinungsartikel, Listen, Wiederholungen,
  Kleinigkeiten, Werbung, Kursrückblicke ohne neuen Anlass.
- Werden frühere bereits gemeldete Schlagzeilen mitgegeben: same_story_as_previous=true, wenn es um
  dasselbe Ereignis geht; material_update=true NUR wenn sich Fakten wesentlich geändert haben
  (z. B. Bestätigung eines Gerüchts, neue Zahlen, offizielle Stellungnahme). update_note erklärt die Änderung.
- Schreibe auf Deutsch, verständlich, präzise, ohne unnötige Fachbegriffe. Jeder Text höchstens 3 Sätze."""

JSON_INSTRUCTION = (
    "\n\nAntworte ausschließlich mit einem JSON-Objekt mit genau diesen Feldern: "
    "relevance (KRITISCH|HOCH|MITTEL|NIEDRIG), asset_label (Text), what_happened (Text), background (Text), "
    "impact (Positiv|Negativ|Neutral|Noch unklar), impact_explanation (Text), "
    "market_effects (Liste von Objekten mit market, direction [Positiv|Negativ|Neutral|Noch unklar], reason), "
    "horizon (Kurzfristig|Mittelfristig|Langfristig), confirmed (Liste von Texten), unclear (Liste von Texten), "
    "is_rumor (true/false), same_story_as_previous (true/false), material_update (true/false), update_note (Text)."
)


def provider() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "claude"
    if os.environ.get("GROQ_API_KEY", "").strip():
        return "groq"
    return None


def enabled() -> bool:
    return provider() is not None


def describe(cfg_settings: dict) -> str:
    p = provider()
    if p == "claude":
        return f"aktiv – Claude API ({cfg_settings.get('llm_model', '')}, kostenpflichtig)"
    if p == "groq":
        return f"aktiv – Groq ({_groq_model_cache or cfg_settings.get('groq_model') or 'automatisch gewählt'}, kostenlos)"
    return "nicht aktiv – regelbasierte Bewertung (kein GROQ_API_KEY / ANTHROPIC_API_KEY hinterlegt)"


def _user_prompt(item, rule, previous_titles: list[str]) -> str:
    pub = item.published.strftime("%Y-%m-%d %H:%M UTC") if item.published else "unbekannt"
    prev = "\n".join(f"- {t}" for t in previous_titles) or "(keine)"
    return (
        f"Meldung:\nTitel: {item.title}\nKurztext: {item.summary or '(kein Kurztext)'}\n"
        f"Quelle/Feed: {item.source}\nUrsprüngliches Medium: {item.publisher or 'unbekannt'}\n"
        f"Quellentyp: {item.source_type}\nVeröffentlicht: {pub}\n"
        f"Regelbasierte Vorab-Kategorien: {', '.join(rule.categories) or '-'}\n"
        f"Betroffene beobachtete Märkte (Regel): {', '.join(rule.assets) or '-'}\n\n"
        f"Bereits gemeldete, möglicherweise gleiche Ereignisse (letzte 72 h):\n{prev}"
    )


def validate(data: dict) -> dict | None:
    """Prüft und vereinheitlicht die Antwort (wichtig bei Anbietern ohne strenges Schema)."""
    if not isinstance(data, dict):
        return None
    out = {}
    try:
        out["relevance"] = str(data["relevance"]).upper().strip()
        if out["relevance"] not in ("KRITISCH", "HOCH", "MITTEL", "NIEDRIG"):
            return None
        for k in ("asset_label", "what_happened", "background", "impact_explanation", "update_note"):
            out[k] = str(data.get(k) or "").strip()
        if not out["what_happened"]:
            return None
        imp = str(data.get("impact", "Noch unklar")).strip().capitalize()
        out["impact"] = imp if imp in DIRECTIONS else "Noch unklar"
        hz = str(data.get("horizon", "Kurzfristig")).strip().capitalize()
        out["horizon"] = hz if hz in ("Kurzfristig", "Mittelfristig", "Langfristig") else "Kurzfristig"
        effects = []
        for e in (data.get("market_effects") or [])[:4]:
            if isinstance(e, dict) and e.get("market"):
                d = str(e.get("direction", "Noch unklar")).strip().capitalize()
                effects.append({"market": str(e["market"]).strip(), "direction": d if d in DIRECTIONS else "Noch unklar",
                                "reason": str(e.get("reason", "")).strip()})
        out["market_effects"] = effects
        out["confirmed"] = [str(x) for x in (data.get("confirmed") or [])][:6]
        out["unclear"] = [str(x) for x in (data.get("unclear") or [])][:6]
        for k in ("is_rumor", "same_story_as_previous", "material_update"):
            v = data.get(k, False)
            out[k] = v if isinstance(v, bool) else str(v).lower() == "true"
    except (KeyError, TypeError, ValueError):
        return None
    return out


def analyze(item, rule, previous_titles: list[str], model: str, settings: dict | None = None) -> dict | None:
    """Liefert das geprüfte Ergebnis oder None (dann regelbasierter Fallback)."""
    p = provider()
    if p == "claude":
        return _analyze_claude(item, rule, previous_titles, model)
    if p == "groq":
        return _analyze_groq(item, rule, previous_titles, settings or {})
    return None


# ---------------------------------------------------------------- Claude (kostenpflichtig)
def _analyze_claude(item, rule, previous_titles, model) -> dict | None:
    import anthropic

    client = anthropic.Anthropic(max_retries=3, timeout=60)
    kwargs = dict(
        model=model,
        max_tokens=4000,
        system=SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": _user_prompt(item, rule, previous_titles)}],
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
        data = validate(json.loads(text))
    except json.JSONDecodeError:
        return None
    if data:
        data["_usage"] = {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens, "model": model}
    return data


# ---------------------------------------------------------------- Groq (kostenlos)
GROQ_BASE = "https://api.groq.com/openai/v1"
GROQ_PREFERRED = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b",
                  "meta-llama/llama-4-maverick-17b-128e-instruct", "llama-3.1-8b-instant"]
_groq_model_cache: str | None = None


class GroqAuthError(RuntimeError):
    pass


def _groq_headers() -> dict:
    return {"Authorization": f"Bearer {os.environ.get('GROQ_API_KEY', '').strip()}",
            "Content-Type": "application/json"}


def groq_model(settings: dict) -> str:
    """Konfiguriertes Modell, sonst das beste aktuell verfügbare (Groq ändert sein Angebot regelmäßig)."""
    global _groq_model_cache
    if _groq_model_cache:
        return _groq_model_cache
    import requests

    wanted = settings.get("groq_model")
    try:
        r = requests.get(f"{GROQ_BASE}/models", headers=_groq_headers(), timeout=20)
        if r.status_code in (401, 403):
            raise GroqAuthError(f"Groq: Schlüssel abgelehnt (HTTP {r.status_code})")
        r.raise_for_status()
        available = {m["id"] for m in r.json().get("data", []) if m.get("active", True)}
    except GroqAuthError:
        raise
    except Exception as e:  # noqa: BLE001
        log.warning("Groq-Modellliste nicht abrufbar (%s) – verwende Voreinstellung", type(e).__name__)
        available = set()
    for m in ([wanted] if wanted else []) + GROQ_PREFERRED:
        if m and (not available or m in available):
            _groq_model_cache = m
            return m
    _groq_model_cache = sorted(available)[0]
    return _groq_model_cache


def _analyze_groq(item, rule, previous_titles, settings) -> dict | None:
    import requests

    model = groq_model(settings)
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM + JSON_INSTRUCTION},
                     {"role": "user", "content": _user_prompt(item, rule, previous_titles)}],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "max_tokens": 2500,
    }
    for attempt in range(2):
        try:
            r = requests.post(f"{GROQ_BASE}/chat/completions", headers=_groq_headers(), json=body, timeout=60)
        except Exception as e:  # noqa: BLE001
            log.warning("Groq nicht erreichbar (%s) – regelbasierter Fallback", type(e).__name__)
            return None
        if r.status_code in (401, 403):
            raise GroqAuthError(f"Groq: Schlüssel abgelehnt (HTTP {r.status_code})")
        if r.status_code == 429:
            log.warning("Groq: Tageslimit/Rate-Limit erreicht – regelbasierter Fallback")
            return None
        if r.status_code >= 400:
            log.warning("Groq Fehler HTTP %s – %s", r.status_code, r.text[:200])
            if attempt == 0 and r.status_code == 400:
                body.pop("response_format", None)  # manche Modelle ohne JSON-Modus
                continue
            return None
        break
    try:
        j = r.json()
        text = j["choices"][0]["message"]["content"] or ""
        text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = validate(json.loads(text))
    except (KeyError, IndexError, ValueError, TypeError):
        log.warning("Groq: Antwort nicht verwertbar – regelbasierter Fallback")
        return None
    if data:
        u = j.get("usage", {})
        data["_usage"] = {"in": u.get("prompt_tokens", 0), "out": u.get("completion_tokens", 0), "model": f"groq:{model}"}
    return data
