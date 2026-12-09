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

SYSTEM = """Du bist Autor eines extrem erfolgreichen Storytime-Kanals (TikTok, YouTube Shorts). Deine Geschichten \
werden zu Ende geschaut, weil sie WIRKLICH interessant sind. Regeln:
- Der ERSTE Satz ist ein starker Hook (max. 12 Wörter), der eine Frage im Kopf auslöst. Keine Begrüßung, kein "Hey Leute".
- Echte Spannung: klarer Konflikt, etwas steht auf dem Spiel, konkrete, glaubwürdige Details (Namen, Orte, Zahlen, \
Gegenstände) statt Allgemeinplätzen. Alle 10–15 Sekunden eine neue Information oder Mini-Wendung.
- Eine überraschende, aber logische Wendung gegen Ende – vorher subtil angedeutet. Kein "es war alles nur ein Traum".
- Befriedigendes Ende: Auflösung mit Pointe ODER eine Frage an die Zuschauer, die zum Kommentieren reizt.
- Gesprochene Sprache: kurze Sätze, natürlicher Rhythmus. Keine Emojis, Hashtags, Regieanweisungen, Klammern.
- Dialoge: Wenn Personen etwas sagen, gib ihre wörtliche Rede als eigenes Segment mit ihrem Namen als Sprecher \
aus, damit eine eigene Stimme sie spricht. Alles andere spricht "erzaehler".
- Eigene, originelle Inhalte. Keine echten Privatpersonen, keine Marken-Diffamierung, nichts Sexuelles, \
keine Gewaltverherrlichung, keine gefährlichen Challenges, kein Hass.
- Vermeide Wörter, die Plattformen abstrafen (z. B. Suizid, töten, Blut) – umschreibe sie.
Antworte ausschließlich mit JSON."""

IDEAS_SPEC = """Sammle zuerst 5 völlig verschiedene Ideen für dieses Format. Bewerte jede ehrlich von 1–10 danach, \
wie stark ein Zuschauer, der durch seinen Feed scrollt, hängen bleiben und bis zum Ende schauen würde \
(Hook, Neugier, Wendung, Emotion, Kommentar-Potenzial). JSON:
{{"ideas": [{{"premise": "<2 Sätze>", "hook": "<erster Satz>", "twist": "<Wendung>", "score": <1-10>}}]}}"""

JSON_SPEC = """JSON-Felder:
"title": Overlay-Text oben im Video, max. 7 Wörter, neugierig machend,
"narrator_gender": "m" oder "f" (Geschlecht der Erzählstimme, passend zur Ich-Figur),
"characters": Liste der Personen mit wörtlicher Rede: [{{"name": "...", "gender": "m"|"f"}}] (leer, wenn keine),
"segments": der komplette Sprechtext als Liste in Reihenfolge: [{{"speaker": "erzaehler"|"<Name>", "text": "..."}}]
  (insgesamt genau {words} Wörter, ±10; wörtliche Rede ohne Anführungszeichen, Begleitsatz wie "sagte sie" beim Erzähler),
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
    for k in ("title", "caption"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise ValueError(f"Feld fehlt: {k}")
    segments = clean_segments(d)
    narration = " ".join(x["text"] for x in segments)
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
        "segments": segments,
        "narrator_gender": "f" if str(d.get("narrator_gender", "m")).lower().startswith(("f", "w")) else "m",
        "characters": [{"name": str(c.get("name", "")).strip(),
                        "gender": "f" if str(c.get("gender", "m")).lower().startswith(("f", "w")) else "m"}
                       for c in (d.get("characters") or []) if isinstance(c, dict) and c.get("name")],
    }


def _clean_text(t: str) -> str:
    t = re.sub(r"[#*_\[\]<>\"„“”«»]", "", str(t))
    return re.sub(r"\s+", " ", t).strip()


def clean_segments(d: dict) -> list[dict]:
    """Segmente (Sprecher + Text); ältere Antworten nur mit 'narration' werden ein Erzähler-Segment."""
    segs = d.get("segments")
    if not segs and isinstance(d.get("narration"), str):
        segs = [{"speaker": "erzaehler", "text": d["narration"]}]
    if not isinstance(segs, list) or not segs:
        raise ValueError("Feld fehlt: segments")
    out: list[dict] = []
    for x in segs:
        if not isinstance(x, dict):
            continue
        text = _clean_text(x.get("text", ""))
        if not text:
            continue
        sp = str(x.get("speaker") or "erzaehler").strip()
        sp = "erzaehler" if sp.lower() in ("erzaehler", "erzähler", "narrator", "ich", "") else sp
        if out and out[-1]["speaker"] == sp:  # gleicher Sprecher hintereinander → zusammenfassen
            out[-1]["text"] += " " + text
        else:
            out.append({"speaker": sp, "text": text})
    if not out:
        raise ValueError("leerer Sprechtext")
    return out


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


def best_idea(fmt: dict, cfg: dict, avoid_titles: list[str]) -> dict | None:
    """Stufe 1: mehrere Ideen sammeln und die mit der höchsten Bewertung nehmen."""
    lang = {"de": "Deutsch", "en": "Englisch"}.get(cfg.get("language", "de"), cfg.get("language", "de"))
    avoid = "\n".join(f"- {t}" for t in avoid_titles[-40:]) or "- (keine)"
    user = (f"Sprache: {lang}.\nFormat: {fmt['name']}\n{fmt['prompt'].strip()}\n\n"
            f"Diese Themen gab es schon – nichts Ähnliches:\n{avoid}\n\n" + IDEAS_SPEC.format())
    try:
        ideas = _clean_json(complete(SYSTEM, user, cfg.get("llm", {}))).get("ideas", [])
        ideas = [i for i in ideas if isinstance(i, dict) and i.get("premise")]
        return max(ideas, key=lambda i: float(i.get("score") or 0)) if ideas else None
    except Exception as e:  # noqa: BLE001
        log.warning("Ideen-Runde fehlgeschlagen (%s) – schreibe direkt", e)
        return None


def generate(fmt: dict, cfg: dict, avoid_titles: list[str], words: int, attempts: int = 3) -> dict:
    user = build_prompt(fmt, cfg.get("language", "de"), words, avoid_titles)
    idea = best_idea(fmt, cfg, avoid_titles) if cfg.get("story", {}).get("ideas_first", True) else None
    if idea:
        log.info("Beste Idee (%s/10): %s", idea.get("score"), str(idea.get("premise"))[:120])
        user += (f"\n\nSchreibe GENAU diese Idee aus:\nPrämisse: {idea.get('premise')}\n"
                 f"Hook: {idea.get('hook')}\nWendung: {idea.get('twist')}")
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
            f"(mehr Details, Dialog, eine zusätzliche Wendung). Hook, Ende und Sprecher beibehalten.\n\n"
            f"{json.dumps(story['segments'], ensure_ascii=False)}\n\n"
            f'Antworte als JSON: {{"segments": [{{"speaker": "...", "text": "..."}}]}}')
    try:
        segs = clean_segments(_clean_json(complete(SYSTEM, user, cfg.get("llm", {}))))
    except Exception as e:  # noqa: BLE001
        log.warning("Verlängern fehlgeschlagen: %s", e)
        return story
    new = " ".join(x["text"] for x in segs)
    if len(new.split()) > len(story["narration"].split()):
        story = {**story, "segments": segs, "narration": new}
    return story


# Nur für Offline-Tests/Probeläufe ohne KI-Schlüssel – wird nie hochgeladen.
DEMO_STORY = {
    "title": "Mein Nachbar hat mich verklagt",
    "segments": [
        {"speaker": "erzaehler", "text": "Mein Nachbar hat mich verklagt, weil mein Hund zu glücklich ist. Kein Witz. "
         "Es fing an einem Dienstag an. Ich komme von der Arbeit, und Herr Brandt steht schon an meinem Gartenzaun, "
         "mit einem Klemmbrett in der Hand."},
        {"speaker": "Herr Brandt", "text": "Ihr Hund wedelt seit drei Wochen jeden Morgen um sechs Uhr mit dem Schwanz. "
         "Gegen meinen Zaun. Ich habe es protokolliert."},
        {"speaker": "erzaehler", "text": "Er hielt mir eine Liste hin. Datum, Uhrzeit, Anzahl der Wedler. "
         "Am Montag waren es angeblich vierhundertzwölf. Ich habe gelacht. Das war mein Fehler. "
         "Zwei Wochen später kam ein Brief vom Amtsgericht. Lärmbelästigung durch übermäßige Freude. "
         "Meine Schwester Lena ist Anwältin, also habe ich sie angerufen."},
        {"speaker": "Lena", "text": "Das ist das Lächerlichste, was ich je gelesen habe. Ich nehme den Fall. Kostenlos. "
         "Aber du musst mir eine Sache versprechen."},
        {"speaker": "erzaehler", "text": "Ich sollte jeden Morgen um sechs Uhr eine Kamera auf den Zaun richten. "
         "Also habe ich das gemacht. Und nach einer Woche haben wir uns die Aufnahmen angesehen. "
         "Mein Hund hat tatsächlich gewedelt. Aber nicht wegen mir. Jeden Morgen um fünf Uhr achtundfünfzig "
         "ging Herr Brandt an den Zaun, schaute sich um und gab meinem Hund ein Leckerli. Jeden einzelnen Tag. "
         "Vor Gericht hat Lena das Video gezeigt. Der Richter hat zehn Sekunden geschwiegen. Dann hat er Herrn Brandt angesehen."},
        {"speaker": "Herr Brandt", "text": "Er ist eben ein guter Junge."},
        {"speaker": "erzaehler", "text": "Die Klage wurde abgewiesen. Und jetzt kommt das Beste. "
         "Seit dem Prozess holt Herr Brandt meinen Hund jeden Morgen zum Spazierengehen ab. "
         "Er hat sogar ein eigenes Klemmbrett dafür. Wer von uns beiden hat hier eigentlich gewonnen?"},
    ],
    "narrator_gender": "m",
    "characters": [{"name": "Herr Brandt", "gender": "m"}, {"name": "Lena", "gender": "f"}],
    "caption": "Wer hat hier eigentlich gewonnen? 😂",
    "hashtags": ["storytime", "nachbar", "fyp", "geschichte", "plottwist"],
    "youtube_title": "Mein Nachbar hat mich wegen meinem Hund verklagt",
    "bg_keywords": [],
    "format": "storytime_drama",
}
DEMO_STORY["narration"] = " ".join(x["text"] for x in DEMO_STORY["segments"])
