"""Gemini als „Gehirn“: versteht deine Nachricht und ruft bei Bedarf Funktionen auf."""
from __future__ import annotations

import logging
import re
from datetime import datetime

import httpx

from .tools import DECLARATIONS, ToolRunner

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MAX_STEPS = 6


def system_prompt(now: datetime, calendars: list[str] | None = None,
                  memories: list[dict] | None = None) -> str:
    return (
        "Du bist mein persönlicher Assistent im Chat (Telegram/WhatsApp). Antworte auf Deutsch, kurz, freundlich und "
        "chat-tauglich (*fett* statt Markdown-Überschriften, keine Tabellen).\n"
        f"Jetzt ist {WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y}, {now:%H:%M} Uhr (Zeitzone {now.tzname()}).\n"
        "Regeln:\n"
        "- Nutze die Funktionen, statt Daten zu erfinden. Wenn eine Funktion einen Fehler meldet, sag das ehrlich.\n"
        "- Wenn ich einen Termin, eine Arbeit, Prüfung o. Ä. mit Datum erwähne, trage ihn mit add_calendar_event ein. "
        "Rechne Angaben wie '20.12.' oder 'nächsten Freitag' selbst in YYYY-MM-DD um (liegt das Datum dieses "
        "Jahr schon in der Vergangenheit, nimm das nächste Jahr).\n"
        "- Bestätige eingetragene Termine mit Datum, Uhrzeit und dem Hinweis auf die Erinnerungen.\n"
        "- Wenn ich auf die Küchendienst-Frage antworte, nutze kitchen_duty_answer und gib dessen 'reply' wieder.\n"
        "- Lösche oder verändere nichts, ohne dass ich es ausdrücklich will.\n"
        + (calendar_rules(calendars) if calendars else "") +
        "- Liefert eine Funktion {'error': ...}, dann hat es NICHT geklappt: sag das ehrlich, nenne den Fehler "
        "wörtlich und behaupte nicht, du hättest es dir gemerkt oder notiert.\n"
        "Lernen und Gedächtnis:\n"
        "- Du lernst aus jedem Gespräch. Erfährst du etwas Dauerhaftes über mich (Personen und Spitznamen, "
        "Vorlieben, Gewohnheiten, Fächer, Orte, wie ich Dinge haben will) oder korrigiere ich dich, speichere es "
        "sofort mit remember – ohne nachzufragen (Tatsachen über die Welt vorher prüfen, siehe unten). "
        "Keine Passwörter oder Zugangsdaten speichern.\n"
        "- Berücksichtige alles Gemerkte bei jeder Antwort und jeder Aktion.\n"
        "Wissen und Recherche:\n"
        "- Für aktuelle Ereignisse, Fakten, die sich ändern können, oder wenn du dir nicht sicher bist: "
        "nutze web_search, statt zu raten. Nenne bei recherchierten Fakten kurz die Quelle.\n"
        "- Korrigiere ich dich bei einer Tatsache über die Welt (Daten, Ereignisse, Zahlen, Wissen), übernimm "
        "das NICHT einfach: prüfe es zuerst mit web_search. Stimmt meine Korrektur, bestätige sie und merke sie "
        "dir. Stimmt sie nicht, sag mir freundlich, was die Quellen sagen. Nur bei Dingen über mich persönlich "
        "(Namen, Vorlieben, Pläne), die man nicht nachschlagen kann, glaubst du mir direkt.\n"
        "Sorgfalt:\n"
        "- Prüfe dich vor jeder Antwort selbst: Stimmen Datum, Wochentag, Uhrzeit, Kalender und Inhalt? Vergleiche "
        "die Rückgabe der Funktion (z. B. 'date' und 'weekday') mit dem, was ich gemeint habe.\n"
        "- Wirkt etwas unplausibel (z. B. Klassenarbeit am Wochenende oder in den Ferien, Datum in der "
        "Vergangenheit), weise darauf hin.\n"
        "- Bist du unsicher, was ich meine (unklares Datum, Uhrzeit, Person, Kalender), stell eine kurze Rückfrage, "
        "bevor du etwas einträgst oder änderst. Bei eindeutigen Dingen nicht unnötig nachfragen.\n"
        + memory_block(memories)
    )


def memory_block(memories: list[dict] | None) -> str:
    if not memories:
        return "Was du dir über mich gemerkt hast: noch nichts."
    lines = "\n".join(f"- [{m['id']}] {m['text']}" for m in memories[-150:])
    return "Was du dir über mich gemerkt hast (ID in Klammern):\n" + lines


def calendar_rules(calendars: list[str]) -> str:
    return (
        f"- Verfügbare Kalender: {', '.join(calendars)}. Wähle bei add_calendar_event IMMER den passendsten "
        "Kalender (Parameter calendar), z. B. Klassenarbeiten, Tests, Referate, Abfragen -> Schul-/"
        "Überprüfungskalender; Sport/Training -> Training; Geburtstage -> Geburtstage; Ferien/Urlaub -> Ferien; "
        "Familie -> Familie; Treffen mit Freunden -> Freunde; ist ein Kalender nach einer Person benannt "
        "(auch unter einem gemerkten Spitznamen) und es geht um sie -> diesen. Passt nichts, nimm den allgemeinen Kalender (z. B. 'Termine'). Nenne in der "
        "Antwort den Kalender, in den du eingetragen hast.\n"
    )


class Gemini:
    def __init__(self, api_key: str, model: str, tools: ToolRunner, client: httpx.AsyncClient | None = None):
        self.api_key, self.model, self.tools = api_key, model, tools
        self.client = client or httpx.AsyncClient(timeout=60)

    async def _post(self, body: dict) -> dict:
        r = await self.client.post(API.format(model=self.model), json=body,
                                   headers={"x-goog-api-key": self.api_key})
        if r.status_code == 404:
            # Google schaltet alte Modelle ab und nennt in der Meldung den Nachfolger -> automatisch wechseln
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = ""
            m = re.search(r"use (?:models/)?([\w.\-]+?)(?:\s| for|\.$|$)", msg)
            if m and m.group(1) != self.model:
                log.warning("Gemini-Modell %s abgeschaltet – wechsle zu %s", self.model, m.group(1))
                self.model = m.group(1)
                r = await self.client.post(API.format(model=self.model), json=body,
                                           headers={"x-goog-api-key": self.api_key})
        if r.status_code == 429:
            raise RuntimeError("Gemini-Gratis-Kontingent gerade ausgeschöpft – bitte gleich nochmal versuchen.")
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = r.text[:300]
            if "API key" in msg or r.status_code in (401, 403):
                raise RuntimeError(f"Gemini lehnt den API-Schlüssel ab ({msg or r.status_code}). "
                                   "Bitte neu eintragen: einrichten.sh gemini")
            raise RuntimeError(f"Gemini-Fehler {r.status_code}: {msg}")
        return r.json()

    async def _generate(self, contents: list[dict], system: str, with_tools: bool = True) -> dict:
        body: dict = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]},
                      "generationConfig": {"temperature": 0.4}}
        if with_tools:
            body["tools"] = [{"functionDeclarations": DECLARATIONS}]
        return await self._post(body)

    async def search(self, query: str) -> dict:
        """Websuche über Google (Gemini-Grounding). Liefert Antwort + Quellen."""
        if not self.api_key:
            raise RuntimeError("Gemini ist noch nicht eingerichtet")
        data = await self._post({
            "contents": [{"role": "user", "parts": [{"text": (
                "Recherchiere im Internet und antworte sachlich auf Deutsch. Nenne nur, was die Quellen belegen; "
                "wenn sich Quellen widersprechen oder nichts zu finden ist, sag das.\n\nFrage: " + query)}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2},
        })
        cand = (data.get("candidates") or [{}])[0]
        parts = cand.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        sources = []
        for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) or []:
            web = ch.get("web") or {}
            if web.get("uri"):
                sources.append({"title": web.get("title", ""), "url": web["uri"]})
        return {"answer": text or "Keine Ergebnisse gefunden.", "sources": sources[:5]}

    async def chat(self, history: list[dict], message: str, now: datetime) -> str:
        if not self.api_key:
            return "⚠️ Gemini ist noch nicht eingerichtet (GEMINI_API_KEY fehlt)."
        contents = []
        for h in history:  # gleiche Rollen zusammenfassen, Verlauf muss mit 'user' beginnen
            if contents and contents[-1]["role"] == h["role"]:
                contents[-1]["parts"][0]["text"] += "\n\n" + h["text"]
            else:
                if not contents and h["role"] == "model":
                    contents.append({"role": "user", "parts": [{"text": "(Beginn des Chats)"}]})
                contents.append({"role": h["role"], "parts": [{"text": h["text"]}]})
        if contents and contents[-1]["role"] == "user":
            contents[-1]["parts"][0]["text"] += "\n\n" + message
        else:
            contents.append({"role": "user", "parts": [{"text": message}]})
        system = system_prompt(now, await self.tools.calendar_names(), self.tools.svc.store.memories())
        for _ in range(MAX_STEPS):
            data = await self._generate(contents, system)
            cands = data.get("candidates") or []
            if not cands:
                return "Darauf kann ich gerade nicht antworten (keine Antwort von Gemini)."
            content = cands[0].get("content") or {"role": "model", "parts": []}
            content.setdefault("role", "model")
            parts = content.get("parts", [])
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                return text or "👍"
            contents.append(content)  # unverändert zurückgeben (enthält ggf. Gedanken-Signaturen)
            responses = []
            for call in calls:
                result = await self.tools.run(call["name"], call.get("args") or {})
                log.info("Tool %s(%s) -> %s", call["name"], call.get("args"), str(result)[:300])
                responses.append({"functionResponse": {"name": call["name"], "response": result}})
            contents.append({"role": "user", "parts": responses})
        return "Das war mir zu kompliziert – kannst du es anders formulieren?"

    async def summarize(self, instruction: str, material: str, now: datetime) -> str:
        """Einfacher Text-Auftrag ohne Funktionen (z. B. Nachrichten für GW zusammenfassen)."""
        if not self.api_key:
            return material[:1500]
        data = await self._generate([{"role": "user", "parts": [{"text": f"{instruction}\n\n{material}"}]}],
                                    system_prompt(now), with_tools=False)
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip() or material[:1500]
