"""Story-Erstellung per KI (Groq kostenlos oder Claude API)."""
from __future__ import annotations

import json
import logging
import os
import random
import re

import requests

log = logging.getLogger("shorts.story")

GROQ_BASE = "https://api.groq.com/openai/v1"
GROQ_PREFERRED = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "moonshotai/kimi-k2-instruct",
                  "openai/gpt-oss-20b", "llama-3.1-8b-instant"]

SYSTEM = """Du schreibst virale Kurzvideo-Skripte (TikTok, YouTube Shorts, Instagram Reels) für einen \
Voiceover-Kanal mit Untertiteln. Regeln:
- Der ERSTE Satz ist ein extrem starker Hook (max. 12 Wörter), der sofort Neugier weckt. Keine Begrüßung.
- Kurze, gesprochene Sätze. Keine Emojis, keine Hashtags, keine Regieanweisungen, keine Aufzählungszeichen im Sprechtext.
- Spannungsbogen mit Mini-Cliffhangern, damit niemand wegwischt. Konkrete Details statt Allgemeinplätze.
- Der letzte Satz soll möglichst nahtlos in den ersten übergehen (Loop-Effekt) ODER eine Frage an die Zuschauer sein.
- Eigene, originelle Inhalte. Keine echten Privatpersonen, keine Marken-Diffamierung, nichts Sexuelles, \
keine Gewaltverherrlichung, keine gefährlichen Challenges, kein Hass. Fiktion ist erlaubt (wird als KI-Inhalt gekennzeichnet).
- Nutze NIE Wörter, die Plattformen abstrafen (z. B. Suizid, töten) – umschreibe sie.
Antworte ausschließlich mit JSON."""

JSON_SPEC = """JSON-Felder:
"title": Overlay-Text oben im Video, max. 7 Wörter, neugierig machend,
"narration": der komplette Sprechtext (genau {words} Wörter, ±10),
"caption": Beschreibung für TikTok/YouTube (1–2 Sätze, regt Kommentare an),
"hashtags": Liste aus 5–8 passenden Hashtags ohne #, Mischung aus groß und nischig,
"youtube_title": YouTube-Titel max. 70 Zeichen,
"bg_keywords": 2 englische Stichwörter für passendes Stock-Hintergrundvideo."""


def provider() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "claude"
    if os.environ.get("GROQ_API_KEY", "").strip():
        return "groq"
    return None


def pick_format(formats: list[dict], recent_ids: list[str], rng: random.Random) -> dict:
    """Gewichtete Auswahl; das zuletzt benutzte Format wird nicht direkt wiederholt."""
    pool = [f for f in formats if not recent_ids or f["id"] != recent_ids[-1]] or formats
    return rng.choices(pool, weights=[float(f.get("weight", 1)) for f in pool])[0]


def build_prompt(fmt: dict, language: str, words: int, avoid_titles: list[str]) -> str:
    avoid = "\n".join(f"- {t}" for t in avoid_titles[-40:]) or "- (keine)"
    lang = {"de": "Deutsch", "en": "Englisch"}.get(language, language)
    return (f"Sprache: {lang}.\nFormat: {fmt['name']}\n{fmt['prompt'].strip()}\n\n"
            f"Diese Themen/Titel gab es schon – schreibe etwas völlig anderes:\n{avoid}\n\n"
            + JSON_SPEC.format(words=words))


def _clean_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def validate(d: dict) -> dict:
    for k in ("title", "narration", "caption"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise ValueError(f"Feld fehlt: {k}")
    narration = re.sub(r"[#*_\[\]<>]", "", d["narration"])
    narration = re.sub(r"\s+", " ", narration).strip()
    tags = d.get("hashtags") or []
    if isinstance(tags, str):
        tags = re.split(r"[\s,]+", tags)
    tags = [re.sub(r"[^\w]", "", t) for t in tags if t]
    return {
        "title": d["title"].strip()[:80],
        "narration": narration,
        "caption": d["caption"].strip()[:1500],
        "hashtags": [t for t in tags if t][:8],
        "youtube_title": (d.get("youtube_title") or d["title"]).strip()[:90],
        "bg_keywords": [str(k) for k in (d.get("bg_keywords") or [])][:3],
    }


def complete(system: str, user: str, cfg: dict) -> str:
    p = provider()
    if p == "claude":
        import anthropic

        client = anthropic.Anthropic()
        resp = client.messages.create(model=cfg.get("claude_model", "claude-sonnet-5-5"), max_tokens=3000,
                                      system=system, messages=[{"role": "user", "content": user}])
        return next((b.text for b in resp.content if b.type == "text"), "")
    if p == "groq":
        return _groq(system, user, cfg)
    raise RuntimeError("Keine KI konfiguriert: GROQ_API_KEY (kostenlos) oder ANTHROPIC_API_KEY als Secret hinterlegen.")


_groq_model: str | None = None


def _groq(system: str, user: str, cfg: dict) -> str:
    global _groq_model
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY'].strip()}"}
    if not _groq_model:
        wanted = cfg.get("groq_model")
        try:
            r = requests.get(f"{GROQ_BASE}/models", headers=headers, timeout=20)
            r.raise_for_status()
            avail = {m["id"] for m in r.json().get("data", [])}
        except Exception as e:  # noqa: BLE001
            log.warning("Groq-Modellliste nicht abrufbar (%s)", e)
            avail = set()
        _groq_model = next((m for m in [wanted, *GROQ_PREFERRED] if m and (not avail or m in avail)),
                           sorted(avail)[0] if avail else GROQ_PREFERRED[0])
    body = {"model": _groq_model, "temperature": 1.0, "max_tokens": 3000,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    r = requests.post(f"{GROQ_BASE}/chat/completions", headers=headers, json=body, timeout=120)
    if r.status_code == 400:
        body.pop("response_format")
        r = requests.post(f"{GROQ_BASE}/chat/completions", headers=headers, json=body, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"] or ""


def generate(fmt: dict, cfg: dict, avoid_titles: list[str], words: int, attempts: int = 3) -> dict:
    user = build_prompt(fmt, cfg.get("language", "de"), words, avoid_titles)
    last: Exception | None = None
    for i in range(attempts):
        try:
            story = validate(_clean_json(complete(SYSTEM, user, cfg.get("llm", {}))))
            n = len(story["narration"].split())
            if n < words * 0.75:
                raise ValueError(f"Text zu kurz ({n} Wörter)")
            story["format"] = fmt["id"]
            return story
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("Story-Versuch %d fehlgeschlagen: %s", i + 1, e)
            user += f"\n\nACHTUNG: Der letzte Versuch war ungültig ({e}). Halte dich exakt an das JSON-Format und die Wortzahl."
    raise RuntimeError(f"Keine gültige Story erhalten: {last}")


def extend(story: dict, extra_words: int, cfg: dict) -> dict:
    """Verlängert eine zu kurze Geschichte (Monetarisierung erst ab > 1 Minute)."""
    user = (f"Diese Geschichte ist zu kurz. Schreibe sie um und verlängere sie um ca. {extra_words} Wörter "
            f"(mehr Details, Dialog, eine zusätzliche Wendung). Hook und Ende beibehalten.\n\n"
            f"{story['narration']}\n\nAntworte als JSON: {{\"narration\": \"...\"}}")
    d = _clean_json(complete(SYSTEM, user, cfg.get("llm", {})))
    new = re.sub(r"\s+", " ", re.sub(r"[#*_\[\]<>]", "", d["narration"])).strip()
    if len(new.split()) > len(story["narration"].split()):
        story = {**story, "narration": new}
    return story


# Nur für Offline-Tests/Probeläufe ohne KI-Schlüssel – wird nie hochgeladen.
DEMO_STORY = {
    "title": "In dieser Stadt ist alles anders",
    "narration": (
        "In dieser Stadt darf man nach acht Uhr abends nicht mehr flüstern. Kein Witz. "
        "Mein Nachbar hat es letzte Woche versucht und am nächsten Morgen stand ein Chor vor seiner Tür. "
        "In dieser Stadt bezahlt man im Supermarkt mit Komplimenten. Je ehrlicher, desto mehr Rabatt. "
        "Die Kassiererin hat mir gestern zwanzig Prozent gegeben, weil ich gesagt habe, ihre Brille sieht aus wie ein Fenster zu einem besseren Leben. "
        "In dieser Stadt hat jeder Hund einen Job. Der Dackel von gegenüber ist Steuerberater und lowkey der reichste Mann im Viertel. "
        "No cap, er fährt einen Roller mit Sitzheizung. "
        "In dieser Stadt gibt es nur eine Ampel, und die entscheidet nach Laune. Montags ist sie immer rot, weil sie Montage hasst. "
        "Niemand beschwert sich, denn in dieser Stadt hat die Ampel einen Anwalt. Den Dackel. "
        "Und in dieser Stadt gibt es eine einzige Regel, die niemand je brechen darf. Du darfst niemals fragen, wer die Regeln gemacht hat. "
        "Ich habe es heute Morgen trotzdem getan. Ich bin zum Rathaus gegangen, habe an die große Tür geklopft und gefragt. "
        "Die Tür ging auf. Dahinter saß niemand. Nur ein Zettel lag auf dem Tisch. Darauf stand mein Name. "
        "Und darunter in meiner eigenen Handschrift: Neue Regel Nummer eins. In dieser Stadt darf man nach acht Uhr abends nicht mehr flüstern."
    ),
    "caption": "Würdest du in dieser Stadt wohnen wollen? 👀",
    "hashtags": ["inthistown", "storytime", "fyp", "geschichte", "plottwist"],
    "youtube_title": "In dieser Stadt gibt es nur eine Regel…",
    "bg_keywords": ["small town", "night city"],
    "format": "in_this_town",
}
