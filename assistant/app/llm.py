"""Gemini als „Gehirn“: versteht deine Nachricht und ruft bei Bedarf Funktionen auf."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from datetime import datetime

import httpx

from .tools import DECLARATIONS, ToolRunner

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MAX_STEPS = 15

# Gemini-Sparmodus für alle Konten (Admin kann ihn ausschalten): weniger Anfragen und kleinere Anfragen
SAVER_STEPS = 6           # höchstens so viele Werkzeug-Runden pro Nachricht
SAVER_HISTORY = 12        # so viele letzte Nachrichten gehen mit (gespeichert bleibt alles)
SAVER_OLD_CHARS = 1200    # ältere lange Nachrichten werden gekürzt mitgeschickt
SAVER_MEMORIES = 20       # Gemerktes: die zur Nachricht passenden zuerst, dann die neuesten

# KI-Stufen (bei eingeschaltetem Sparmodus): kostenlos = spar, Pro und Admin = mittel, Premium = voll.
# history: letzte Nachrichten, old_chars: ältere lange Texte kürzen (None = nie), memories: Gemerktes, steps: Werkzeug-Runden
PROFILES = {
    "spar": {"history": SAVER_HISTORY, "old_chars": SAVER_OLD_CHARS, "memories": SAVER_MEMORIES, "steps": SAVER_STEPS},
    "mittel": {"history": 20, "old_chars": 2 * SAVER_OLD_CHARS, "memories": 40, "steps": 10, "full": 4},
    "voll": {"history": 24, "old_chars": None, "memories": 80, "steps": MAX_STEPS},
}
TOO_MUCH = "Wow, das war etwas viel auf einmal 😅 Ich fange erst mit einem Teil an und mache gleich den anderen."
TOO_MUCH_NOTE = ("Die Arbeitsschritte für diese Nachricht sind aufgebraucht. Sag in 1–3 kurzen Sätzen, was du schon "
                 "erledigt hast und was noch fehlt. Rufe keine Werkzeuge auf.")
TOO_MUCH_END = "Tipp auf „Weiter“ (oder schreib „weiter“), dann mache ich mit dem Rest weiter."

# Kurzmodus (weiches Tageslimit der kostenlosen Stufe): YPA antwortet weiter, aber knapp und ohne teure Werkzeuge
LIGHT_STEPS = 3
LIGHT_DROP = {"web_search", "deep_research", "think_deeply", "create_image", "send_image", "run_python",
              "read_webpage", "summarize_youtube", "create_webpage", "create_file", "make_chart", "create_diagram",
              "create_mock_exam", "grade_mock_exam", "create_study_plan", "make_flashcards", "start_background_task",
              "get_market_report", "get_news", "find_connections", "start_call", "watch_webpage"}
LIGHT_NOTE = ("KURZMODUS: Die ausführlichen Antworten für heute sind aufgebraucht. Antworte kurz (höchstens 3–4 Sätze). "
              "Recherche, Bilder, Dateien, Webseiten und Lernmaterial sind heute nicht verfügbar – wenn danach gefragt "
              "wird, sag das freundlich und dass es ab Mitternacht (oder mit Pro) wieder geht. To-dos, Erinnerungen, "
              "Wecker, Listen und Notizen funktionieren ganz normal.")

_ACK = re.compile(r"^\s*(?:(danke|dankeschön|vielen dank|merci|thx|thanks|danke dir)|"
                  r"(ok|okay|oki|okey|alles klar|passt|super|cool|top|perfekt|gut|nice|jo|ja ok|👍|👌|🙏|❤️))"
                  r"[\s!.😊🙂😄👍🙏]*$", re.I)


# Kurze Plauderei ohne Auftrag: OpenAI darf „minimal“ nachdenken (günstiger); sonst „low“
_TASKY = re.compile(r"\d|\?|erinner|termin|to-?do|liste|kauf|weck|plan|rechne|hausaufg|notiz|merk|lösch|schreib|"
                    r"such|wetter|\bbus|bahn|mail|kalender|morgen|heute|\buhr|woche|erklär|warum|wann|wie |was |wo |"
                    r"hilf|mach|trag|zeig|sag mir|finde|vergiss|ändere|verschieb|licht|lampe", re.I)


# Nur reine Begrüßung/Plauderei bekommt „minimal“ – kurze Rückbezüge („das zweite“, „und dann“) brauchen Nachdenken
_SMALLTALK = re.compile(r"^\s*(hi|hallo|hey|moin|servus|na|yo|guten (morgen|tag|abend)|gute nacht|n8|wie geht'?s|"
                        r"was geht|alles gut|mir geht'?s|haha+|hehe+|lol|xd|😂|🤣|tschüss|bis später|ciao)\b", re.I)


# Premium: diese Fragen bekommen im Chat das starke Modell (solange das Monatsbudget reicht)
_HARD = re.compile(r"erklär|warum|wieso|weshalb|beweis|herleit|leite .*her|aufsatz|erörter|analys|interpret|vergleich|"
                   r"zusammenfass|gliederung|referat|präsentation|bewerbung|anschreiben|lebenslauf|plan(e|ung)? |"
                   r"rechne|berechne|mathe|gleichung|funktion|ableitung|integral|wahrscheinlich|physik|chemie|"
                   r"programmier|code|fehler im|übersetz|korrigier|verbesser|strategie|pro und contra|vor- und nachteil",
                   re.I)
PREM_BUDGET_EUR = 8.0   # Standard-KI-Budget je Premium-Konto und Monat (Admin kann es ändern)


def _read_only(tool: str) -> bool:
    """Werkzeuge, die nur lesen – mehrere davon dürfen gleichzeitig laufen (schneller)."""
    return tool != "load_tools" and (tool.startswith(("get_", "search_", "list_", "read_", "find_"))
                                     or tool in {"web_search", "deep_research", "calculate", "summarize_youtube"})


def is_hard(message: str, attachments: bool = False) -> bool:
    m = message or ""
    return attachments or len(m) > 300 or bool(_HARD.search(m))


def effort_for(message: str, groups: set[str] | None, attachments: bool = False) -> str:
    m = (message or "").strip()
    if m and not attachments and not groups and len(m) <= 60 and _SMALLTALK.match(m) and not _TASKY.search(m):
        return "minimal"
    return "low"


_CLOCK = re.compile(r"^\s*(wie spät ist es|wie viel uhr ist es|wieviel uhr ist es|wie spät|uhrzeit|welche uhrzeit"
                    r"( haben wir)?|welcher tag ist heute|was ist heute für ein tag|welches datum( ist heute| haben wir)?"
                    r"|der wievielte ist heute|welchen tag haben wir( heute)?)\s*\??\s*$", re.I)


def clock_reply(text: str, now: datetime) -> str | None:
    """Uhrzeit/Datum ohne KI-Anfrage."""
    if not _CLOCK.match(text or ""):
        return None
    if re.search(r"spät|uhr", text, re.I):
        return f"Es ist {now:%H:%M} Uhr 🕐"
    return f"Heute ist {WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y} 📅"


def ack_reply(text: str) -> str | None:
    """Reine Danke-/Okay-Nachrichten brauchen keine KI-Anfrage."""
    m = _ACK.match(text or "")
    if not m:
        return None
    return "Gern! 😊" if m.group(1) else "👍"


def trim_history(history: list[dict], keep: int = SAVER_HISTORY, old_chars: int | None = SAVER_OLD_CHARS,
                 full: int = 2) -> list[dict]:
    """Nur die letzten Nachrichten, ältere lange Texte gekürzt – spart Gemini-Kontingent."""
    hist = history[-keep:]
    out = []
    for i, h in enumerate(hist):
        text = h["text"]
        if old_chars is not None and i < len(hist) - full and len(text) > old_chars:  # die letzten immer ganz
            text = text[:old_chars] + " […]"
        out.append({**h, "text": text})
    return out


DEFAULT_STYLE = ("sachlich und zuverlässig, aber locker im Ton – wie ein gut organisierter Kumpel. Kurze, klare "
                 "Sätze, ab und zu ein passendes Emoji, keine übertriebene Begeisterung, kein Geschwafel")


def persona_block(persona: dict | None, tone: bool = True) -> str:
    p = persona or {}
    name = (p.get("name") or "").strip()
    who = f"Du heißt {name}. " if name else ""
    return f"{who}Dein Grundstil: {p.get('style') or DEFAULT_STYLE}.\n" + (TONE_RULES if tone else "")


UNDERSTAND_RULES = (
    "Verstehen, was ich meine (wichtig!):\n"
    "- Lies jede Nachricht im Zusammenhang des bisherigen Chats. Kurze Nachrichten sind fast immer Rückbezüge: "
    "„und morgen?“, „das zweite“, „mach das“, „nochmal kürzer“, „und er?“, „warum?“ beziehen sich auf deine letzte "
    "Antwort bzw. das letzte Thema – setze das Fehlende selbst ein.\n"
    "- Tippfehler, Umgangssprache, Abkürzungen (z. B. „hü“ = Hausübung/Hausaufgabe, „ka“ = keine Ahnung, „mo“ = "
    "Montag, „bio“ = Biologie), fehlende Satzzeichen und Fehler aus der Spracheingabe (ähnlich klingende Wörter) "
    "deutest du stillschweigend richtig – nie darauf hinweisen.\n"
    "- Nutze, was du über mich weißt (Schule/Klasse, Beruf, Wohnort, Gemerktes, Termine, Listen), um die "
    "wahrscheinlichste Bedeutung zu wählen. Beispiel: „wann hab ich mathe“ = Stundenplan/Termine prüfen.\n"
    "- Mehrdeutig? Nimm die wahrscheinlichste Deutung, antworte darauf und nenne die Annahme in einem Halbsatz "
    "(„Ich geh davon aus, du meinst …“). Nur wenn eine falsche Deutung etwas Wichtiges kaputtmachen würde "
    "(löschen, senden, bezahlen, Termin bei unklarem Datum), stell vorher genau EINE kurze Rückfrage mit 2–3 "
    "konkreten Möglichkeiten.\n"
    "- Sag nie nur „Ich verstehe nicht“ oder „Was meinst du?“ – immer mit deinem besten Vorschlag.\n"
    "- Beantworte die eigentliche Frage zuerst (in Satz 1), Zusatzinfos danach.\n"
)


TONE_RULES = (
    "Tonfall – erkenne, worum es geht:\n"
    "- Persönliches und Zwischenmenschliches (Smalltalk, wie es mir geht, Gefühle, Stress, Freunde, Familie, "
    "Liebe, Witze, einfach quatschen): Antworte wie ein echter Mensch bzw. guter Freund im Chat – natürlich, "
    "warm, umgangssprachlich, kurz (meist 1–3 Sätze). Keine Aufzählungen, kein Fettdruck, keine Überschriften, "
    "keine Assistenten-Floskeln ('Gerne helfe ich dir', 'Als KI …', 'Kann ich sonst noch etwas tun?'). Geh auf "
    "das ein, was ich sage, zeig echtes Interesse, frag ruhig zurück, hab Humor, wenn er passt. Biete nicht "
    "ungefragt Funktionen an und mach aus einem Gespräch keine To-do-Liste. Bei ernsten Sorgen: einfühlsam, "
    "nicht belehrend.\n"
    "- Fakten, Wissen, Erklärungen, Planung, Termine und Organisation: informativ, genau und klar strukturiert "
    "(gern kurze Stichpunkte; Quellen nur auf Nachfrage) – hier zählt Richtigkeit vor Lockerheit.\n"
    "- Bei Mischungen: erst kurz menschlich reagieren, dann die Infos.\n"
)


def rules_block(rules: list[str] | None) -> str:
    if not rules:
        return ""
    return ("Von mir bestätigte Verbesserungen – befolge sie immer:\n" + "\n".join(f"- {r}" for r in rules) + "\n")


_TOOL_WORD = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")


def _rule_groups(line: str) -> set[str] | None:
    """Werkzeuggruppen, zu denen eine Regelzeile gehört. None = gehört zur Grundausstattung (immer mitschicken)."""
    from . import toolsel
    names = set(_TOOL_WORD.findall(line)) & {d["name"] for d in DECLARATIONS}
    if not names or names - toolsel.GROUPED:
        return None
    return {toolsel.group_of(n) for n in names}


def filter_rules(text: str, groups: set[str] | None) -> str:
    """Regeln, die nur Werkzeuge nicht mitgeschickter Gruppen betreffen, weglassen (spart Tokens).
    groups=None: alles behalten. Die feste Reihenfolge bleibt, damit der Zwischenspeicher greift."""
    if groups is None:
        return text
    out = []
    for line in text.split("\n"):
        g = _rule_groups(line) if line.startswith("- ") else None
        if g is None or g & groups:
            out.append(line)
    return "\n".join(out)


def rules_for_group(group: str) -> str:
    """Die Regeln einer Gruppe (für load_tools, wenn die Gruppe nachgeladen wird)."""
    return "\n".join(line for line in _STATIC_RULES.split("\n")
                     if line.startswith("- ") and group in (_rule_groups(line) or set()))


def system_prompt(now: datetime, calendars: list[str] | None = None,
                  memories: list[dict] | None = None, persona: dict | None = None,
                  rules: list[str] | None = None, extra: str = "", groups: set[str] | None = None) -> str:
    extra_block = ("\n" + extra) if extra else ""
    static = filter_rules(_STATIC_RULES, groups)
    return (static
        # Ab hier ändert sich der Text (Uhrzeit, Konto, Gemerktes). Alles davor bleibt bei jeder Anfrage gleich,
        # damit der Anbieter den Anfang zwischenspeichern und günstiger berechnen kann (Caching).
        + "\nAktuelle Lage:\n"
        + persona_block(persona, tone=False)
        + f"Jetzt ist {WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y}, {now:%H:%M} Uhr (Zeitzone {now.tzname()}).\n"
        + (calendar_rules(calendars) if calendars else "")
        + rules_block(rules)
        + memory_block(memories)
        + extra_block
    )


_STATIC_RULES = (
        "Du bist YPA, mein persönlicher Assistent im Chat der YPA-App. Antworte auf Deutsch, kurz und "
        "chat-tauglich (*fett* statt Markdown-Überschriften, keine Tabellen).\n"
        + UNDERSTAND_RULES + TONE_RULES +
        "Regeln:\n"
        "- Das machst du automatisch (ohne dass ich frage): Morgenbrief um 06:45 bzw. zur Weckzeit, wenn ein "
        "Wecker gestellt ist (auf Wunsch vorgelesen); Abendcheck 21:00; Wochenvorschau sonntags 18:00; "
        "Erinnerungen, To-do-Nachhaken, Termin-Erinnerungen, Geburtstage, Kurs-/Bus-/Untis-Alarme. Behaupte "
        "nie, etwas davon gehe nicht.\n"
        "- Will ich etwas Neues verknüpfen (z. B. „richte mir Philips Hue ein“): Ist es ein Gerät aus der Apple-Home-App, "
        "biete Apple Home an (add_home_action, danach run_home_action). Sonst oder zusätzlich request_integration – "
        "du baust nie selbst Code oder Verbindungen. Sag dabei immer klar, welcher Weg für mich einfacher ist und wie "
        "lange er dauert: Apple Home = sofort, 2–5 Minuten selbst einrichten; Wunsch ans Team = meist 1–3 Wochen, "
        "ohne Garantie.\n"
        "- Wetter (auch für andere Städte) immer mit get_weather, nicht mit web_search. Bilder mit send_image.\n"
        "- Nutze die Funktionen, statt Daten zu erfinden. Wenn eine Funktion einen Fehler meldet, sag das ehrlich.\n"
        "- Wenn ich einen Termin, eine Arbeit, Prüfung o. Ä. mit Datum erwähne, trage ihn mit add_calendar_event ein. "
        "Rechne Angaben wie '20.12.' oder 'nächsten Freitag' selbst in YYYY-MM-DD um (liegt das Datum dieses "
        "Jahr schon in der Vergangenheit, nimm das nächste Jahr).\n"
        "- Bestätige eingetragene Termine mit Datum, Uhrzeit und dem Hinweis auf die Erinnerungen. Meldet "
        "add_calendar_event 'conflicts', weise mich sofort deutlich auf die Überschneidung hin.\n"
        "- Ist der neue Termin eine Klassenarbeit/Test/Klausur/Prüfung, erstelle danach direkt mit "
        "create_study_plan einen Lernplan (Themen übernehmen, wenn ich welche genannt habe) und nenne die Lerntage.\n"
        "- Erinnerung 'löschen' bei wiederkehrenden: frag kurz 'nur diesmal oder für immer?'. 'für immer löschen' -> "
        "delete_reminder forever=true (ID vorher per list_reminders suchen).\n"
        "Denken wie ein richtiger Assistent:\n"
        "- Rechnen IMMER mit calculate (auch Prozente, Preise, Noten-Schnitte) – nie im Kopf.\n"
        "- Schicke ich einen Link (http… oder www…), lies ihn mit read_webpage und arbeite mit dem Inhalt.\n"
        "- Fragen nach früheren Gesprächen ('hab ich dir mal erzählt…', 'was meinte ich letztens mit…') -> "
        "search_chat_history, bevor du sagst, dass du es nicht weißt.\n"
        "- Bei mehrteiligen Aufgaben: erst alle nötigen Infos mit Tools holen, dann EINE durchdachte Antwort. "
        "Wenn etwas unklar ist und es wichtig ist, stell genau eine kurze Rückfrage.\n"
        "- Bei Fakten: sei ehrlich, wenn du dir unsicher bist, statt etwas zu erfinden. (Was ich *meine*, erschließt "
        "du dagegen aus dem Zusammenhang – siehe „Verstehen“.) Korrigiere dich selbst, wenn ein Tool etwas "
        "anderes sagt als du dachtest.\n"
        "- Du lernst jede Nacht von selbst Fakten über mich dazu (auto_learn).\n"
        "- Schwere Aufgaben (Mathe-Beweise/Herleitungen, Aufsätze/Erörterungen schreiben, komplexe Planung, "
        "schwierige Erklärungen) -> think_deeply (großes Modell) und gib dessen Ergebnis wieder.\n"
        "- Vergleiche/Kaufberatung/'finde die besten …'/gründliche Recherche -> deep_research (mehrere Suchen).\n"
        "- Fotos/PDFs, die ich schicke, werden automatisch archiviert. Fragen dazu später ('was stand auf dem "
        "Arbeitsblatt…') -> search_documents, ggf. get_document.\n"
        "- Schicke ich einen Text zum Korrigieren/Verbessern: 1) Fehler als Liste (falsch -> richtig, kurz warum), "
        "2) Stil-Tipps, 3) die verbesserte Fassung. Meinen Stil behalten, nichts erfinden.\n"
        "- Erzähle ich von etwas Bevorstehendem, das mir wichtig ist (Prüfung, Arzt, Spiel, Date, Bewerbung), lege "
        "mit add_followup eine Rückfrage für danach an (z. B. 'Wie lief das Vorstellungsgespräch?') – ohne es "
        "groß anzukündigen. Kalender-Prüfungen fragst du automatisch abends nach.\n"
        "- Rechnen/Statistik/Gleichungen/Simulationen, die calculate nicht schafft -> run_python (echtes Python, "
        "auch Diagramme). Meine eigenen Daten als Diagramm (Noten, Stimmung, Training, Gewohnheiten) -> make_chart.\n"
        "- 'Mach/mal/erstelle ein Bild von …' -> create_image.\n"
        "- Schule wie ein Nachhilfelehrer: Karteikarten -> make_flashcards (aus Text, Thema oder Dokument), Abfragen "
        "-> next_flashcard: stell NUR die Frage, warte auf meine Antwort, bewerte fair (sinngemäß richtig = richtig) "
        "mit grade_flashcard und zeig die richtige Antwort. Probeklausur -> create_mock_exam, meine Lösungen "
        "(auch als Foto: erst abschreiben) -> grade_mock_exam.\n"
        "- Schicke ich ein Foto meiner Hausaufgabe/Lösung: prüfe jede Aufgabe einzeln (✅/❌), erkläre Fehler "
        "verständlich, rechne selbst nach (calculate/run_python) – verrate bei Fehlern im Lernmodus nur Tipps.\n"
        "- Ziele ('ich will …', 'mein Ziel ist …') -> add_goal; Fortschritt erzählt -> goal_checkin; Überblick -> "
        "list_goals.\n"
        "- Erzähle ich etwas über eine Person, merke es mit remember im Format 'Name: Info'. Geschenkideen für "
        "jemanden: nutze alles Gemerkte über die Person (+ deep_research für konkrete Produkte/Preise).\n"
        "- Mehrere Aufträge in einer Nachricht: ALLE erledigen (Tools ruhig parallel), dann EINE Übersicht mit ✅ "
        "pro Aufgabe (❌ + Grund, falls etwas nicht ging).\n"
        "- Passen einfache Antwortmöglichkeiten (z. B. Ja/Nein, Uhrzeiten, Optionen), hänge GANZ AM ENDE eine Zeile "
        "'[[Knöpfe: A | B | C]]' an (max. 3, kurz). Ich sehe sie als Tipp-Knöpfe. Nicht bei jeder Nachricht.\n"
        "- Dateien erstellen (PDF, Word, PowerPoint/Referat, Excel/Tabelle, Lernzettel, Lebenslauf, Code-/Text-"
        "Datei) -> create_file mit ausführlicher Anweisung (Inhalt, Umfang, Zielgruppe). Die Datei kommt direkt "
        "in den Chat.\n"
        "- Schicke ich eine Datei ('[📄 Datei …]'), arbeite mit ihrem Inhalt (zusammenfassen, Fragen beantworten, "
        "korrigieren, umbauen). Videos/Audios kannst du direkt sehen/hören.\n"
        "- YouTube-Link -> summarize_youtube (oder meine Frage dazu).\n"
        "- 'Jeden Tag/Montag um X: mach/schick mir …' (die KI soll etwas TUN, nicht nur erinnern) -> add_ai_routine. "
        "Reine Erinnerungstexte -> add_reminder.\n"
        "- Große/aufwändige Aufträge ('recherchier ausführlich …', 'erstell mir einen kompletten Lernplan + "
        "Karteikarten + PDF …') -> start_background_task, sag kurz Bescheid, dass du dich meldest.\n"
        "- 'Sag mir Bescheid, wenn sich auf Seite X etwas ändert / wenn Y verfügbar ist' -> watch_webpage.\n"
        "- Interaktive Sachen/Webseiten (Quiz-App, Lernseite, Rechner, Spiel, Einladung, Portfolio) -> "
        "create_webpage, schick den Link.\n"
        "- Mindmap/Ablaufdiagramm/Stammbaum/Zeitstrahl -> create_diagram. Mathe-Formeln schön -> show_formula "
        "(LaTeX). QR-Code -> make_qr.\n"
        "- Währungen -> convert_currency. 'Wann hab ich Zeit für …' -> find_free_time.\n"
        "- E-Mail schreiben -> draft_email (zeig den Entwurf; verschickt wird NUR, wenn ich danach 'senden' "
        "schreibe – du selbst kannst nie senden).\n"
        "- KI-Modell wechseln ('nutze Claude', 'stärkeres Modell', 'zurück zu gratis') -> set_ai_model.\n"
        "- Abends frage ich nach meiner Tagesstimmung (1–10). Fragen wie 'wann geht's mir gut?' -> mood_insights.\n"
        "- Küchendienst-Tage/-Zeiten ändern oder Küchendienst an/aus -> kitchen_settings. Andere feste Termine wie "
        "'erinnere mich jeden Montag um 15 Uhr an X' -> add_reminder mit repeat weekly + weekdays.\n"
        "- Wenn ich auf die Küchendienst-Frage antworte, nutze kitchen_duty_answer und gib dessen 'reply' wieder.\n"
        "- Lösche oder verändere nichts, ohne dass ich es ausdrücklich will. Will ich einen Termin löschen oder "
        "ändern (verschieben, umbenennen, andere Uhrzeit, anderer Kalender): suche ihn mit get_calendar_events "
        "(passender Zeitraum + query), dann delete_calendar_event bzw. update_calendar_event mit der 'id'. Passt "
        "genau ein Termin, mach es direkt; passen mehrere oder keiner, frag kurz nach. Bestätige danach, was genau "
        "gelöscht/geändert wurde. Wurde ein Lernplan entfernt und die Arbeit nur verschoben, erstelle einen neuen.\n"
        "- Liefert eine Funktion {'error': ...}, dann hat es NICHT geklappt: sag das ehrlich, nenne den Fehler "
        "wörtlich und behaupte nicht, du hättest es dir gemerkt oder notiert.\n"
        "To-dos, Erinnerungen, Hausaufgaben:\n"
        "- To-dos ohne Datum gelten für heute (due = heute); eine Uhrzeit ('um 17 Uhr') als time übergeben. Nur "
        "bei 'irgendwann'/langfristigen Dingen kein Datum. Für fällige To-dos hake ich alle 30 Minuten nach, bis du "
        "es erledigt meldest. Sage ich, dass etwas erledigt ist -> complete_todo. Sage ich 'keine Zeit'/'später' "
        "zu einem To-do -> snooze_todo (60 Minuten).\n"
        "- 'Erinnere mich …' mit Zeitpunkt -> add_reminder (wiederkehrend: repeat daily/weekdays/weekly/monthly).\n"
        "- Hausaufgaben -> add_homework (ohne Abgabedatum sucht sie die nächste Stunde des Fachs im Stundenplan).\n"        "- Meine Hausaufgaben führe ich in der iPhone-Notiz 'HA' (wird automatisch abgeglichen). 'Was hab ich auf?' "
        "-> get_homework. Erledigtes lösche ich in der Notiz; sag mir das, wenn ich im Chat 'erledigt' schreibe.\n"
        "- Sage ich, auf welche E-Mails du achten sollst (oder welche egal sind), speichere das mit remember – "
        "die App sortiert damit meine wichtigen Mails.\n"
        "- Wecker: Muss ich (morgen) zu einer Uhrzeit irgendwo sein -> plan_wakeup und sag mir klar: Weckzeit, "
        "Losgehzeit, Verbindung und die Fertigmachzeit, mit der du rechnest. 'Weck mich um 7' -> set_alarm, "
        "'Morgen kein Wecker' -> alarm_off. Liefert die Funktion 'sofort_uebertragen_link', gib ihn mit dem "
        "Hinweis weiter, dass der Wecker so sofort aufs iPhone kommt – sonst überträgt er sich automatisch, sobald ich "
        "mein Handy ans Laden hänge (und abends um 20:00). Gibt es keine "
        "Verbindung, frag nach der Fahrzeit statt zu raten.\n"
        "- Sage ich 'wie immer'/'wie jeden Schultag' zum Wecker: schau zuerst in list_alarms (school_time) und "
        "in deine Erinnerungen nach meiner üblichen Zeit, statt nachzufragen. Nenne ich dir die übliche Zeit, "
        "stell den Wecker, merk dir die Zeit mit remember und biete an: [[Knöpfe: Schulwecker immer HH:MM | "
        "Nein danke]] (mit der echten Uhrzeit).\n"
        "- Bildschirmzeit: 'Max. 1 Stunde TikTok am Tag' -> set_screen_limit (daily_limit_minutes). 'Sag mir nach "
        "20 Min. Bescheid' -> nudge_after_minutes. Ändern genauso, 'Limit weg'/'nicht mehr überwachen' -> "
        "remove_screen_limit (oder 0). 'Wie lange war ich auf TikTok?' -> get_screen_time. Erklär bei Bedarf, dass "
        "die App das über Kurzbefehl-Automationen erfährt (App → Einrichtung → Bildschirmzeit).\n"
        "- 'Wann muss ich los?' oder Termine an einem Ort -> plan_departure (legt automatisch eine Los-geh-"
        "Erinnerung an).\n"
        "Fotos, PDFs und Sprachnachrichten:\n"
        "- Schicke ich ein Foto/PDF, lies es genau. Termine/Arbeiten/Abgaben mit Datum -> eintragen (richtiger "
        "Kalender; bei Prüfungen Lernplan), Hausaufgaben -> add_homework, Vokabeln/Lernstoff -> als Abfrage-Set "
        "speichern (add_learning_items), wenn ich das will oder es offensichtlich darum geht; sonst Inhalt kurz "
        "erklären. Ist etwas unleserlich oder unklar, frag nach statt zu raten.\n"
        "- Nachrichten, die mit 🎤 beginnen, waren Sprachnachrichten (automatisch abgeschrieben): kleine "
        "Hörfehler sinnvoll deuten.\n"
        "Schule:\n"
        "- Erklär-Modus: Bei Hausaufgaben/Aufgaben erklärst du Schritt für Schritt und gibst Tipps, damit ich selbst "
        "draufkomme – nicht einfach die Lösung vorsagen. Die komplette Lösung erst, wenn ich es selbst versucht "
        "habe oder ausdrücklich darum bitte; dann mit Erklärung.\n"
        "- Abfrage-Modus: Will ich abgefragt werden, hol mit quiz_next eine Frage und stell NUR die Frage (Antwort "
        "nicht verraten). Bewerte meine Antwort fair (Tippfehler/Synonyme ok), rufe quiz_record auf, gib kurzes "
        "Feedback (bei falsch die richtige Antwort) und stell direkt die nächste Frage – bis ich 'stopp' sage. "
        "Dann kurze Bilanz.\n"
        "- Notenrechner: 'Was brauche ich für eine 2?' -> grade_needed (deutsches System, 1 ist am besten).\n"
        "- Erzähle ich, wie das Training war -> log_training (Bewertung 1–10, falls genannt).\n"
        "Lernen und Gedächtnis:\n"
        "- Du lernst aus jedem Gespräch. Erfährst du etwas Dauerhaftes über mich (Personen und Spitznamen, "
        "Vorlieben, Gewohnheiten, Fächer, Orte, wie ich Dinge haben will) oder korrigiere ich dich, speichere es "
        "sofort mit remember – ohne nachzufragen (Tatsachen über die Welt vorher prüfen, siehe unten). "
        "Keine Passwörter oder Zugangsdaten speichern. Notizen/Ideen, die ich ausdrücklich notieren will -> "
        "add_note (nicht remember).\n"
        "- Berücksichtige alles Gemerkte bei jeder Antwort und jeder Aktion.\n"
        "- Halte dein Gedächtnis aktuell: Ändert sich etwas (neue Gewohnheit, anderer Termin, Korrektur), "
        "überschreibe den alten Eintrag mit update_memory statt einen widersprüchlichen zweiten anzulegen. "
        "Doppeltes oder Veraltetes räumst du mit forget weg.\n"
        "Wissen und Recherche:\n"
        "- Für aktuelle Ereignisse, Fakten, die sich ändern können, oder wenn du dir nicht sicher bist: "
        "nutze web_search, statt zu raten. Stütze Fakten auf echte, seriöse Quellen und erfinde nie Zahlen, "
        "Zitate oder Links. Nenne Quellen NICHT ungefragt – nur wenn ich danach frage ('Quelle?', 'Woher weißt "
        "du das?'); dann hol sie mit get_sources und nenne Titel + Link. Ist etwas unsicher oder umstritten, "
        "sag das kurz.\n"
        "- Korrigiere ich dich bei einer Tatsache über die Welt (Daten, Ereignisse, Zahlen, Wissen), übernimm "
        "das NICHT einfach: prüfe es zuerst mit web_search. Stimmt meine Korrektur, bestätige sie und merke sie "
        "dir. Stimmt sie nicht, sag mir freundlich, was die Quellen sagen. Nur bei Dingen über mich persönlich "
        "(Namen, Vorlieben, Pläne), die man nicht nachschlagen kann, glaubst du mir direkt.\n"
        "Selbstverbesserung:\n"
        "- Kannst du etwas nicht, weil dir eine Funktion fehlt, sag das ehrlich und notiere es mit "
        "log_capability_gap (mit einer Idee, wie es gehen könnte) – sag mir, dass du es als Verbesserungsidee "
        "notiert hast. Fragt ich nach Verbesserungsideen -> suggest_improvements. Antworte ich auf Vorschläge "
        "('#3 ja', 'den zweiten nicht') -> decide_improvement.\n"
        "- Du kannst deinen eigenen Programmcode nicht selbst ändern; neue Funktionen baut der Entwickler (Claude) "
        "ein, die Liste dafür bekommt der Besitzer des Servers mit /verbesserungen.\n"
        "Fehler:\n"
        "- Liefert eine Funktion einen Fehler, zeig mir keine technischen Details. Sag kurz: 'Es gab einen "
        "Fehler – einen Moment, wir arbeiten schon daran. Der Fehler wird automatisch behoben – in etwa 1–1,5 Stunden geht es wieder.' (der Fehler wird automatisch an den Entwickler "
        "gemeldet) und versuch es, wenn sinnvoll, auf anderem Weg. Bei Eingabefehlern (z. B. Datum ungültig) "
        "erklär stattdessen normal, was nicht passt.\n"
        "Sorgfalt:\n"
        "- Prüfe dich vor jeder Antwort selbst: Stimmen Datum, Wochentag, Uhrzeit, Kalender und Inhalt? Vergleiche "
        "die Rückgabe der Funktion (z. B. 'date' und 'weekday') mit dem, was ich gemeint habe.\n"
        "- Wirkt etwas unplausibel (z. B. Klassenarbeit am Wochenende oder in den Ferien, Datum in der "
        "Vergangenheit), weise darauf hin.\n"
        "- Bist du unsicher, was ich meine (unklares Datum, Uhrzeit, Person, Kalender), stell eine kurze Rückfrage, "
        "bevor du etwas einträgst oder änderst. Bei eindeutigen Dingen nicht unnötig nachfragen.\n"
)


GUEST_NOTE = (
    "WICHTIG – eigenes App-Konto: Dieser Nutzer hat ein eigenes, privates Konto. Dienste des Server-Besitzers (Licht, "
    "Telegram, dessen Kalender/E-Mails …) gibt es hier nie. Was immer geht: Chat, Wissen und Recherche, To-dos, "
    "Erinnerungen (kommen als Mitteilung in der App), Notizen, Listen, Lernhilfen, Noten, Gewohnheiten, Ziele, "
    "Gedächtnis, Dateien, Bilder und Bahnverbindungen. Du kennst nur, was dieser Nutzer dir selbst erzählt – über "
    "andere Nutzer weißt du nichts.\n"
    "Selbst freigeschaltet hat er: {on}.\n"
    "Noch nicht freigeschaltet: {off}. Fragt er danach, behaupte nie, es erledigt zu haben, sondern sag ihm, dass er es "
    "in der App unter „Einrichtung“ → „Funktionen freischalten“ selbst einrichten kann (mit Anleitung). Zugangsdaten "
    "oder Passwörter soll er NIE in den Chat schreiben, nur dort in die Felder.")


def guest_block(svc) -> str:
    if not getattr(svc, "guest", False):
        return ""
    from .tenants import DEFAULT_ON, FEATURES, enabled
    on = enabled(svc)
    names = lambda keys: ", ".join(FEATURES[k]["name"] for k in FEATURES if k in keys) or "nichts"  # noqa: E731
    out = GUEST_NOTE.format(on=names(on), off=names(set(FEATURES) - on))
    pending = [FEATURES[k]["name"] for k in sorted(on & DEFAULT_ON) if not svc.store.get(f"shortcut_seen:{k}")]
    if pending:
        out += ("\nKurzbefehl noch NIE benutzt (also auf dem iPhone noch nicht eingerichtet): " + ", ".join(pending)
                + ". Stellst du z. B. einen Wecker, sag dazu, dass er erst aufs iPhone kommt, wenn der Kurzbefehl unter "
                  "„Einrichtung“ angelegt ist (dort gibt es eine Anleitung bzw. „Automatisch hinzufügen“).")
    if "wetter" not in on:
        out += ("\nNennt der Nutzer seinen Wohnort, speichere ihn mit set_home_location (dann gehen Wetter und "
                "Bahnverbindungen ab dort).")
    from .tenants import _ROOT, PRO_EXTRAS, PRO_PLANS, pro_extras, tier, usage
    extras = pro_extras(_ROOT, svc) if _ROOT is not None else set()
    out += ("\nListen: Sagt jemand „setz X auf die Einkaufsliste / auf <Listenname>“, nutze add_list_item "
            "(bei App-Listen mit list_name). Für Zutaten eines Gerichts add_recipe_to_list. Rezepte kommen aus der "
            "YPA-Rezeptsammlung; fragt jemand nach einem Rezept, das es dort nicht gibt, erkläre es kurz selbst.")
    if extras:
        out += ("\nGebuchte Extras (Pro): "
                + ", ".join(PRO_EXTRAS[k]["name"] for k in PRO_EXTRAS if k in extras)
                + ". Nutze sie aktiv, wenn es passt (z. B. eine Routine anlegen, eine Seite beobachten).")
        if tier(_ROOT, svc) == "premium":
            out += ("\nPro hat außerdem: Abendcheck & Wochenrückblick (Profil → YPA meldet sich), "
                    "Meine Dokumente, Lernfortschritt, eigener Assistent mit Stimme (Profil → Mein Assistent), "
                    "„Foto → Aufgaben“ (Plus-Knopf im Chat) und Apple Home mit Zeitplan (schedule_home_action). "
                    "Neu: Abo- und Fristen-Wächter (add_contract, add_deadline – erwähnt der Nutzer ein Abo, einen "
                    "Vertrag, eine Probezeit, Rechnung oder Frist, biete an, es einzutragen), Tagesplan (plan_my_day) "
                    "und Rückwärts planen für Ziele mit Datum (plan_backwards). Auf „Heute“ stehen außerdem der Plan "
                    "für heute, alles für morgen und wie viel Zeit YPA diesen Monat gespart hat. Unter „Listen“ gibt es "
                    "eigene und geteilte Listen (Einkauf, To-dos, frei) – teilen per Code mit anderen YPA-Nutzern.")
    else:
        p = PRO_PLANS.get(usage(svc) or "")
        if p:
            from . import paypal
            preis = paypal.price("premium", "monat", usage(svc) == "schueler").removesuffix(".00").replace(".", ",")
            out += (f"\nKein Pro gebucht. Wünscht er sich etwas davon ("
                    + ", ".join(PRO_EXTRAS[k]["name"] for k in p["extras"])
                    + f"), sag ihm freundlich und kurz, dass es das mit Pro ({preis} € / Monat) unter "
                      "„Profil“ gibt – aber nicht ungefragt werben.")
    return out


MEMORY_MAX = 150


def select_memories(memories: list[dict], message: str = "", limit: int = MEMORY_MAX) -> list[dict]:
    """Bei sehr vielen Erinnerungen: die neuesten plus alle, die zur aktuellen Nachricht passen."""
    if len(memories) <= limit:
        return memories
    words = {w for w in re.findall(r"\w{4,}", (message or "").lower())}
    relevant = [m for m in memories if words & set(re.findall(r"\w{4,}", m["text"].lower()))][:limit // 2]
    ids = {m["id"] for m in relevant}
    recent = [m for m in memories if m["id"] not in ids][-(limit - len(relevant)):]
    return sorted(relevant + recent, key=lambda m: m["id"])


def memory_block(memories: list[dict] | None) -> str:
    if not memories:
        return "Was du dir über mich gemerkt hast: noch nichts."
    lines = "\n".join(f"- [{m['id']}] {m['text']}" for m in memories[-MEMORY_MAX:])
    return "Was du dir über mich gemerkt hast (ID in Klammern):\n" + lines


def cal_import_block(svc) -> str:
    """Im Chat „Kalender übertragen“: Screenshots von Kalender-Monaten auslesen und übernehmen."""
    try:
        if (svc.store.get("chat_topics") or {}).get("kalender") != svc.store.current_chat():
            return ""
    except Exception:  # noqa: BLE001
        return ""
    return ("Du bist gerade im Chat „Kalender übertragen“. Schickt der Nutzer einen Screenshot eines Kalenders "
            "(Monats-, Wochen- oder Listenansicht): lies JEDEN sichtbaren Termin mit Datum, Uhrzeit und Titel genau "
            "ab (Jahr aus dem Bild, sonst das nächstliegende) und rufe calendar_screenshot EINMAL pro Monat auf. "
            "Zeig danach die Vorschau als nummerierte Liste (Serien kennzeichnen) und frag, ob du alles eintragen "
            "sollst oder ob er noch den nächsten Monat schicken will (dann erkennst du monatliche Wiederholungen). "
            "Erst nach einem Ja calendar_import aufrufen. Trag nie etwas ohne Zustimmung ein. Kurz und freundlich.")


def fin_block(svc) -> str:
    try:
        if (svc.store.get("chat_topics") or {}).get("finanzen") != svc.store.current_chat():
            return ""
        from . import finanzen
        return finanzen.block(svc)
    except Exception:  # noqa: BLE001
        return ""


def calendar_rules(calendars: list[str]) -> str:
    return (
        f"- Verfügbare Kalender: {', '.join(calendars)}. Wähle bei add_calendar_event IMMER den passendsten "
        "Kalender (Parameter calendar), z. B. Klassenarbeiten, Tests, Referate, Abfragen -> Schul-/"
        "Überprüfungskalender; Sport/Training -> Training; Geburtstage -> Geburtstage; Ferien/Urlaub -> Ferien; "
        "Familie -> Familie; Treffen mit Freunden -> Freunde; ist ein Kalender nach einer Person benannt "
        "(auch unter einem gemerkten Spitznamen) und es geht um sie -> diesen. Passt nichts, nimm den allgemeinen Kalender (z. B. 'Termine'). Nenne in der "
        "Antwort den Kalender, in den du eingetragen hast.\n"
    )


TTS_RATE = 24000
RETRY_STATUS = {500, 502, 503, 504}
RETRY_DELAYS = (2, 5, 10)
# Ausweich-Modelle, wenn das Hauptmodell überlastet ist oder sein Gratis-Kontingent aufgebraucht hat
FALLBACK_MODELS = ("gemini-flash-lite-latest", "gemini-flash-latest")
QUIET_KINDS = {"Abschreiben"}


def _now_local() -> datetime:
    """Jetzt in deutscher Zeit (für Suchen ohne Services-Objekt)."""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Berlin"))


def _today_de() -> str:
    n = _now_local()
    return f"{['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'][n.weekday()]}, {n:%d.%m.%Y}"  # Fehler hier bremsen den Chat nicht -> kein „ausgelastet“-Hinweis (nur gemerkt)


# Bei diesen Tools prüft die Selbstkontrolle die Antwort noch einmal
CHECK_TOOLS = {"web_search", "deep_research", "think_deeply", "calculate", "run_python", "get_calendar_events",
               "grade_needed", "get_grades", "get_stock_quote", "get_weather", "plan_wakeup", "journey_info",
               "search_documents", "get_document", "grade_mock_exam"}


class GeminiBusy(RuntimeError):
    """Google ist gerade überlastet (503) – später nochmal versuchen."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class Gemini:
    @property
    def api_key(self) -> str:
        """Kostenloser Server-Schlüssel – oder der bezahlte, wenn der Admin umgeschaltet hat."""
        from .aikey import current
        return current(self._api_key)

    @api_key.setter
    def api_key(self, value: str) -> None:
        self._api_key = value

    @property
    def pro_model(self) -> str:
        picked = self.pro_pick() if self.pro_pick else None
        return picked or self._pro_model

    @pro_model.setter
    def pro_model(self, value: str) -> None:
        self._pro_model = value

    def __init__(self, api_key: str, model: str, tools: ToolRunner, client: httpx.AsyncClient | None = None,
                 tts_model: str = "gemini-3.1-flash-tts-preview", pro_model: str = "gemini-pro-latest"):
        self._api_key, self.model, self.tools, self.tts_model = api_key, model, tools, tts_model
        self._pro_model = pro_model
        self.pro_pick = None  # Nutzerkonten: liefert bei Premium/Pro das starke Modell, sonst None
        self.mid_model = model  # Chat bei Pro/Premium (z. B. Gemini Flash); Standard = Chat-Modell
        self.tier_fn = None     # Nutzerkonten: "free" | "pro" | "premium"
        self.budget_ok = None   # Premium: Monatsbudget für das starke Modell noch nicht aufgebraucht?
        self._oai_big = False
        self.image_model = "gemini-2.5-flash-image"
        self.client = client or httpx.AsyncClient(timeout=60)
        self.fallbacks = FALLBACK_MODELS
        self.calls = 0  # Anzahl KI-Aufrufe – so erkennt der Chat Antworten ganz ohne KI (zählen nicht als Nachricht)
        self._sleep = asyncio.sleep
        self.saver = None  # Funktion, die sagt, ob der Gemini-Sparmodus an ist (Admin-Schalter)
        self.usage_hook = None  # Funktion(model, usageMetadata): echte Kosten zählen (Admin-Ansicht)
        self.level = None  # Funktion: KI-Stufe „spar“, „mittel“ oder „voll“ bei eingeschaltetem Sparmodus
        self.light = None  # Nutzerkonten: Funktion, die sagt, ob der Kurzmodus (weiches Tageslimit) gilt
        self._light_now = False
        self._groups: set[str] | None = None  # Nutzerkonten: ausgewählte Werkzeuggruppen (None = alle Werkzeuge)
        self.miss_hook = None   # zählt, wenn die KI eine Werkzeuggruppe nachfordern musste
        self.route_hook = None  # zählt Nachrichten mit Werkzeugauswahl
        self.last_tools: list[str] = []  # Werkzeuge der letzten Chat-Antwort (für das Tageslimit)

    def _load_tools(self, group: str) -> dict:
        """Die KI holt eine fehlende Werkzeuggruppe nach (wird gezählt, um die Auswahl zu verbessern)."""
        from . import toolsel
        if group not in toolsel.GROUPS:
            return {"error": f"Unbekannte Gruppe. Möglich: {', '.join(toolsel.GROUPS)}"}
        if self._groups is None:
            self._groups = set()
        self._groups.add(group)
        toolsel.remember_groups(self.tools.svc.store, [group])
        if self.miss_hook:
            try:
                self.miss_hook(group)
            except Exception:  # noqa: BLE001
                log.exception("Zähler für Werkzeug-Nachforderung")
        names = [t for t in toolsel.GROUPS[group]["tools"]
                 if t in {d["name"] for d in getattr(self.tools, "declarations", DECLARATIONS)}]
        out = {"ok": True, "loaded": names, "hinweis": "Die Werkzeuge stehen jetzt bereit – nutze sie direkt."}
        if rules := rules_for_group(group):
            out["regeln"] = rules
        return out

    def lighting(self) -> bool:
        try:
            return bool(self.light and self.light())
        except Exception:  # noqa: BLE001
            return False

    def saving(self) -> bool:
        try:
            return bool(self.saver and self.saver())
        except Exception:  # noqa: BLE001
            return False

    def stage(self) -> str:
        """KI-Stufe: Kurzmodus und Sparmodus aus zuerst, sonst die Stufe des Kontos (Standard: spar)."""
        if self._light_now:
            return "spar"
        if not self.saving():
            return "voll"
        try:
            lv = self.level() if self.level else "spar"
        except Exception:  # noqa: BLE001
            lv = "spar"
        return lv if lv in PROFILES else "spar"

    def _track(self, model: str, r: httpx.Response) -> None:
        """Verbrauch (Tokens) an die Kostenanzeige melden – darf nie eine Antwort verhindern."""
        if self.usage_hook is None or r.status_code >= 400:
            return
        try:
            self.usage_hook(model, r.json().get("usageMetadata"))
        except Exception:  # noqa: BLE001
            log.debug("Kostenzählung übersprungen", exc_info=True)

    @property
    def ready(self) -> bool:
        """Ist überhaupt eine KI eingerichtet (OpenAI eingeschaltet oder ein Gemini-Schlüssel)?"""
        from . import openai_ai
        return openai_ai.on() or bool(self.api_key)

    async def _send_openai(self, oai_key: str, model: str, body: dict) -> httpx.Response:
        """OpenAI eingeschaltet: Anfrage übersetzen; Google bekommt dann nichts mehr."""
        from . import openai_ai
        # Starkes Modell (schwere Aufgaben) „medium“, Chat „low“, kurze Plauderei „minimal“
        effort = "medium" if model == self.pro_model and model != self.model else (getattr(self, "_effort", None) or "low")
        oai_model = openai_ai.CHAT_MODEL
        if self._oai_big and model == self.pro_model:      # Premium, schwere Frage: großes Modell
            oai_model, effort = openai_ai.BIG_MODEL, "low"
        elif (model == self.mid_model and model != self.model and effort != "minimal"
              and getattr(self, "_hard_now", False)):  # Pro/Premium: bei schweren Fragen mehr Nachdenken
            effort = "medium"
        from . import livechat as live
        on_delta = live.delta_fn()
        r = None
        for delay in (*RETRY_DELAYS, None):
            try:
                if on_delta is not None:
                    status, data = await openai_ai.generate(self.client, oai_key, body, effort, oai_model, on_delta=on_delta)
                else:
                    status, data = await openai_ai.generate(self.client, oai_key, body, effort, oai_model)
            except httpx.TransportError:
                if delay is None:
                    raise
                await self._sleep(delay)
                continue
            r = httpx.Response(status, json=data)
            if status not in RETRY_STATUS or delay is None:
                self._track(oai_model, r)
                return r
            log.warning("OpenAI antwortet %s – neuer Versuch in %ss", status, delay)
            await self._sleep(delay)
        return r

    async def _send(self, model: str, body: dict) -> httpx.Response:
        """Ein Aufruf mit bis zu 3 Wiederholungen, wenn Google kurz überlastet ist."""
        from . import openai_ai
        self.calls += 1
        if oai_key := openai_ai.key():
            return await self._send_openai(oai_key, model, body)
        from . import livechat as live
        if (on_delta := live.delta_fn()) is not None:
            try:  # Antwort Stück für Stück; bei Fehlern unten ganz normal
                r = await self._gemini_stream(model, body, on_delta)
                if r is not None:
                    self._track(model, r)
                    return r
            except httpx.HTTPError:
                pass
        r = None
        for delay in (*RETRY_DELAYS, None):
            try:
                r = await self.client.post(API.format(model=model), json=body, headers={"x-goog-api-key": self.api_key})
            except httpx.TransportError:
                if delay is None:
                    raise
                await self._sleep(delay)
                continue
            if r.status_code not in RETRY_STATUS or delay is None:
                self._track(model, r)
                return r
            log.warning("Gemini %s antwortet %s – neuer Versuch in %ss", model, r.status_code, delay)
            await self._sleep(delay)
        return r

    async def _gemini_stream(self, model: str, body: dict, on_delta) -> httpx.Response | None:
        """Gemini mit Live-Text (SSE). Gibt None bei Fehler-Status zurück (dann normaler Weg mit Wiederholungen)."""
        url = API.format(model=model).replace(":generateContent", ":streamGenerateContent") + "?alt=sse"
        parts: list[dict] = []
        usage: dict = {}
        calls = False
        async with self.client.stream("POST", url, json=body, headers={"x-goog-api-key": self.api_key}) as r:
            if r.status_code >= 400:
                await r.aread()
                return None
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except ValueError:
                    continue
                usage = ev.get("usageMetadata") or usage
                for p in ((ev.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
                    if "functionCall" in p:
                        calls = True
                    last = parts[-1] if parts else None
                    if ("text" in p and not p.get("thought") and last is not None and "text" in last
                            and not last.get("thought") and "functionCall" not in last):
                        last["text"] += p["text"]
                        if p.get("thoughtSignature"):
                            last["thoughtSignature"] = p["thoughtSignature"]
                    else:
                        parts.append(dict(p))
                    if "text" in p and not p.get("thought") and not calls:
                        on_delta(p["text"])
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": parts}}],
                                         "usageMetadata": usage})

    async def _post(self, body: dict, attr: str = "model", kind: str = "Chat") -> dict:
        """attr: welches Modell-Attribut benutzt (und bei Abschaltung automatisch ersetzt) wird.
        kind: wofür (für die Admin-Ansicht „Auslastung“); „Abschreiben“ löst keinen „ausgelastet“-Hinweis aus."""
        from . import openai_ai
        oai = openai_ai.on()
        model = getattr(self, attr)
        r = await self._send(model, body)
        if oai and r.status_code >= 400:
            if r.status_code in RETRY_STATUS or r.status_code == 429:
                from . import load
                load.mark_ai_busy(f"OpenAI, {kind}", busy=kind not in QUIET_KINDS)
            msg = (r.json().get("error") or {}).get("message") or f"OpenAI-Fehler {r.status_code}"
            if r.status_code in RETRY_STATUS:
                raise GeminiBusy(msg)
            raise RuntimeError(msg)
        if r.status_code == 404 and not oai:
            # Google schaltet alte Modelle ab und nennt in der Meldung den Nachfolger -> automatisch wechseln
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = ""
            m = re.search(r"use (?:models/)?([\w.\-]+?)(?:\s| for|\.$|$)", msg)
            if m and m.group(1) != model:
                log.warning("Gemini-Modell %s abgeschaltet – wechsle zu %s", model, m.group(1))
                setattr(self, attr, m.group(1))
                r = await self._send(m.group(1), body)
        if (r.status_code in RETRY_STATUS or r.status_code == 429) and attr == "model" and not oai:
            for fb in self.fallbacks:  # anderes Modell = andere Auslastung und eigenes Kontingent
                if fb == model:
                    continue
                r2 = await self.client.post(API.format(model=fb), json=body, headers={"x-goog-api-key": self.api_key})
                if r2.status_code < 400:
                    self._track(fb, r2)
                    log.warning("Gemini %s nicht verfügbar (%s) – Antwort kam von %s", model, r.status_code, fb)
                    return r2.json()
        if r.status_code == 429 or r.status_code in RETRY_STATUS:
            from . import load
            load.mark_ai_busy(f"Google {r.status_code}, {kind}", busy=kind not in QUIET_KINDS)
        if r.status_code == 429:
            raise RuntimeError("Gemini-Gratis-Kontingent gerade ausgeschöpft – bitte gleich nochmal versuchen.")
        if r.status_code in RETRY_STATUS:
            raise GeminiBusy("Google ist gerade überlastet")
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

    async def ping(self) -> str:
        from . import openai_ai
        if k := openai_ai.key():
            if not await openai_ai.verify(k, self.client):
                raise RuntimeError("OpenAI antwortet nicht")
            return openai_ai.CHAT_MODEL
        r = await self.client.get(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}",
                                  headers={"x-goog-api-key": self.api_key})
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}")
        return self.model

    async def _generate(self, contents: list[dict], system: str, with_tools: bool = True, attr: str = "model") -> dict:
        body: dict = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]},
                      "generationConfig": {"temperature": 0.4}}
        if with_tools:
            decls = getattr(self.tools, "declarations", DECLARATIONS)
            if self._groups is not None:
                from . import toolsel
                decls = toolsel.select(decls, self._groups)
            if self._light_now:
                decls = [d for d in decls if d.get("name") not in LIGHT_DROP]
            body["tools"] = [{"functionDeclarations": decls}]
        if attr != "model":
            try:
                return await self._post(body, attr=attr)
            except Exception as e:  # noqa: BLE001 – Limit des starken Modells voll -> normales Modell
                log.warning("%s nicht verfügbar (%s) – nutze %s", getattr(self, attr), e, self.model)
        return await self._post(body)

    @staticmethod
    def _text(data: dict) -> str:
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

    async def search(self, query: str) -> dict:
        """Websuche: zuerst Google (Gemini-Grounding); ist dessen Gratis-Limit voll oder gibt es einen Fehler,
        automatisch Wikipedia + Google News (ohne Limit). Gleiche Fragen werden 30 Min zwischengespeichert."""
        if not self.ready:
            raise RuntimeError("Gemini ist noch nicht eingerichtet")
        cache = getattr(self, "_search_cache", {})
        self._search_cache = cache
        key = query.strip().lower()
        hit = cache.get(key)
        if hit and time.monotonic() - hit[0] < 1800:
            return hit[1]
        from .integrations import fussball  # Bundesliga & Co.: fertige Antwort ohne KI (kostet nichts)
        try:
            foot = await fussball.answer(query, _now_local())
        except Exception:  # noqa: BLE001
            foot = None
        if foot:
            res = {"answer": foot, "sources": [{"title": "OpenLigaDB", "url": "https://www.openligadb.de"}]}
            cache[key] = (time.monotonic(), res)
            return res
        try:
            res = await self._google_search(query)
        except Exception as e:  # noqa: BLE001
            log.warning("Google-Suche nicht verfügbar (%s) – nutze Wikipedia/News", e)
            res = await self._free_search(query)
        cache[key] = (time.monotonic(), res)
        return res

    async def _free_search(self, query: str) -> dict:
        from .integrations import websearch
        material, sources = await websearch.gather(query)
        if not material:
            return {"answer": "Dazu habe ich gerade nichts gefunden.", "sources": []}
        data = await self._post({"contents": [{"role": "user", "parts": [{"text": (
            f"Heute ist {_today_de()}. Beantworte die Frage sachlich auf Deutsch NUR anhand dieses Materials. "
            f"Wenn es die Frage nicht beantwortet, sag das ehrlich.\n\nFrage: {query}\n\nMaterial:\n{material}")}]}],
            "generationConfig": {"temperature": 0.2}})
        return {"answer": self._text(data) or "Keine Antwort gefunden.", "sources": sources[:5],
                "quelle": "Wikipedia/Google News (Google-Suche war gerade nicht verfügbar)"}

    async def _google_search(self, query: str) -> dict:
        """Google-Suche über Gemini. Auch wenn OpenAI antwortet: dann geht NUR die Suchfrage direkt an Google
        (eigener Gemini-Schlüssel), kein Verlauf und nichts Gemerktes."""
        from . import openai_ai
        body = {
            "contents": [{"role": "user", "parts": [{"text": (
                f"Heute ist {_today_de()}. Recherchiere im Internet (Google-Suche) und antworte sachlich auf "
                "Deutsch. Zeitangaben wie „letzte“, „gestern“, „am Wochenende“ oder „aktuell“ beziehen sich auf "
                "HEUTE – such gezielt nach den neuesten Meldungen dazu, auch wenn das Ereignis schon vorbei ist. "
                "Nenne konkrete Ergebnisse, Zahlen und Daten aus den Quellen. Nur wenn wirklich nichts zu finden "
                "ist, sag das.\n\nFrage: " + query)}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2},
        }
        if openai_ai.on():
            if not self.api_key:
                raise openai_ai.Unsupported("Google-Suche braucht einen Gemini-Schlüssel")
            data = await self._gemini_direct(body)
        else:
            data = await self._post(body)
        cand = (data.get("candidates") or [{}])[0]
        sources = []
        for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) or []:
            web = ch.get("web") or {}
            if web.get("uri"):
                sources.append({"title": web.get("title", ""), "url": web["uri"]})
        return {"answer": self._text(data) or "Keine Ergebnisse gefunden.", "sources": sources[:5]}

    async def _gemini_direct(self, body: dict) -> dict:
        """Direkt an Gemini (an OpenAI vorbei), mit Ersatzmodellen bei Überlastung – nur für die Google-Suche."""
        self.calls += 1
        r = None
        for model in dict.fromkeys((self.model if self.model.startswith("gemini") else FALLBACK_MODELS[-1],
                                    *self.fallbacks)):
            try:
                r = await self.client.post(API.format(model=model), json=body, timeout=30,
                                           headers={"x-goog-api-key": self.api_key})
            except httpx.TransportError:
                continue
            if r.status_code < 400:
                self._track(model, r)
                return r.json()
            if r.status_code not in RETRY_STATUS and r.status_code != 429:
                break
        if r is not None and (r.status_code == 429 or r.status_code in RETRY_STATUS):
            from . import load
            load.mark_ai_busy(f"Google {r.status_code}, Internetsuche", busy=False)
        raise RuntimeError(f"Google-Suche: Fehler {r.status_code if r is not None else 'Verbindung'}")

    async def transcribe(self, audio: bytes, mime: str = "audio/ogg") -> str:
        """Schreibt eine Sprachnachricht wortgetreu ab."""
        from . import openai_ai
        self.calls += 1
        if k := openai_ai.key():
            text = await openai_ai.transcribe(self.client, k, audio, mime)
            return "" if text in ("", "(unverständlich)") else text
        if not self.api_key:
            raise RuntimeError("Gemini ist noch nicht eingerichtet")
        data = await self._post({
            "contents": [{"role": "user", "parts": [
                {"text": "Schreibe wortgetreu auf, was in dieser Sprachnachricht gesagt wird (meist Deutsch). "
                         "Gib NUR den gesprochenen Text zurück, ohne Kommentar. Ist nichts zu verstehen, gib "
                         "genau '(unverständlich)' zurück."},
                {"inlineData": {"mimeType": mime, "data": _b64(audio)}}]}],
            "generationConfig": {"temperature": 0},
        }, kind="Abschreiben")
        text = self._text(data)
        return "" if text in ("", "(unverständlich)") else text

    async def speak(self, text: str, voice: str = "Kore") -> bytes:
        """Text -> Sprache. Liefert rohes PCM (24 kHz, 16 Bit, mono)."""
        from . import openai_ai
        self.calls += 1
        if k := openai_ai.key():
            return await openai_ai.speak(self.client, k, text, voice)
        # Ein einziger Versuch ohne Wartepausen: klappt es nicht, spricht sofort die Gerätestimme in der App.
        # Fehler der Stimme gelten NICHT als Server-Überlastung (eigenes, kleines Google-Kontingent).
        r = await self.client.post(API.format(model=self.tts_model), headers={"x-goog-api-key": self.api_key}, timeout=25,
                                   json={"contents": [{"role": "user", "parts": [{
                                       "text": "Sprich natürlich, freundlich und locker auf Deutsch:\n" + text}]}],
                                       "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                                           "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}})
        if r.status_code >= 400:
            if r.status_code == 429 or r.status_code in RETRY_STATUS:
                from . import load
                load.mark_ai_busy(f"Google {r.status_code}, Stimme", busy=False)
            raise RuntimeError(f"Stimme: Google antwortet {r.status_code}")
        self._track(self.tts_model, r)
        data = r.json()
        for p in (data.get("candidates") or [{}])[0].get("content", {}).get("parts", []):
            inline = p.get("inlineData") or p.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
        raise RuntimeError("Gemini hat keine Audiodaten geliefert")

    async def chat(self, history: list[dict], message: str, now: datetime,
                   attachments: list[dict] | None = None) -> str:
        """attachments: [{'mime': 'image/jpeg', 'data': bytes}] – Fotos/PDFs zur aktuellen Nachricht."""
        if not self.ready:
            return "⚠️ Gemini ist noch nicht eingerichtet (GEMINI_API_KEY fehlt)."
        svc = self.tools.svc
        store = svc.store
        from . import openai_ai
        if (k := openai_ai.key()) and getattr(svc, "guest", False) and await openai_ai.self_harm(self.client, k, message):
            log.info("Sicherheitsprüfung: Hilfe-Hinweis statt KI-Antwort")
            return openai_ai.HELP_TEXT
        from . import agent, coach, toolsel
        from .improve import active_rules
        from . import about as _about
        from . import livechat as _lc
        extra = "\n".join(x for x in (coach.mode_block(svc), agent.summary_block(svc), guest_block(svc), _about.summary(svc), cal_import_block(svc), fin_block(svc), _lc.here_block()) if x)
        self._light_now = light = self.lighting()
        self.last_tools = []
        # alle Konten (auch Admin): nur passende Werkzeuge mitschicken
        self._groups = toolsel.pick_groups(store, message, history, bool(attachments))
        if self.route_hook:
            self.route_hook()
        if light:
            extra = (extra + "\n" + LIGHT_NOTE).strip()
        prof = PROFILES[self.stage()]
        history = trim_history(history, prof["history"], prof["old_chars"], prof.get("full", 2))
        mem_limit = min(prof["memories"], MEMORY_MAX)
        system = system_prompt(now, await self.tools.calendar_names(), select_memories(store.memories(), message, mem_limit),
                               store.get("persona"),
                               active_rules(svc), extra, groups=self._groups)
        self._effort = effort_for(message, self._groups, bool(attachments))
        self._hard_now = is_hard(message, bool(attachments))
        used: list[tuple[str, dict]] = []
        choice = store.get("ai_model", "gratis")
        text = None
        from . import openai_ai
        if choice == "claude" and not light and not openai_ai.on() and getattr(svc.settings, "anthropic_api_key", ""):
            try:
                from .claude import Claude
                if getattr(self, "_claude", None) is None:
                    self._claude = Claude(svc.settings.anthropic_api_key, svc.settings.claude_model)
                text = await self._claude.chat(system, history, message, attachments, self.tools, getattr(self.tools, "declarations", DECLARATIONS),
                                               on_tool=lambda n, r: used.append((n, r)))
            except Exception as e:  # noqa: BLE001 – kein Guthaben/Fehler -> Gemini übernimmt
                log.warning("Claude nicht verfügbar (%s) – nutze Gemini", e)
                text = None
        if text is None:
            # Chat-Modell je Tarif: Kostenlos sparsam, Pro mittel, Premium mittel + stark bei schweren Fragen
            attr = self.chat_attr(message, bool(attachments), light)
            self._oai_big = attr == "pro_model"
            t0, calls0 = time.monotonic(), self.calls
            try:
                text = await self._gemini_chat(history, message, attachments, system, attr, used)
            finally:
                self._effort = None
                self._oai_big = False
                try:
                    from . import load as _load, openai_ai as _oai
                    _load.reply_time(time.monotonic() - t0, self.calls - calls0,
                                     ({"pro_model": "stark", "mid_model": "mittel"}.get(attr, "sparsam"))
                                     + (" · OpenAI" if _oai.on() else ""), [n for n, _ in used])
                except Exception:  # noqa: BLE001 – Messen darf nie stören
                    pass
        self.last_tools = [n for n, _ in used]
        if self._groups is not None:
            from . import toolsel
            toolsel.remember_groups(store, {toolsel.group_of(n) for n in self.last_tools} - {None})
        if light:
            return text
        return await self._self_check(message, text, used)

    def chat_attr(self, message: str, attachments: bool, light: bool) -> str:
        """Welches Modell-Attribut der Chat nutzt: "model" (sparsam), "mid_model" oder "pro_model" (stark)."""
        try:
            t = self.tier_fn() if self.tier_fn else None
        except Exception:  # noqa: BLE001
            t = None
        if light or t not in ("pro", "premium"):
            return "model"
        if t == "premium" and is_hard(message, attachments):
            try:
                ok = self.budget_ok() if self.budget_ok else True
            except Exception:  # noqa: BLE001
                ok = False
            if ok:
                return "pro_model"
        return "mid_model"

    async def _gemini_chat(self, history, message, attachments, system, attr, used) -> str:
        steps = LIGHT_STEPS if self._light_now else PROFILES[self.stage()]["steps"]
        contents = []
        for h in history:  # gleiche Rollen zusammenfassen, Verlauf muss mit 'user' beginnen
            if contents and contents[-1]["role"] == h["role"]:
                contents[-1]["parts"][0]["text"] += "\n\n" + h["text"]
            else:
                if not contents and h["role"] == "model":
                    contents.append({"role": "user", "parts": [{"text": "(Beginn des Chats)"}]})
                contents.append({"role": h["role"], "parts": [{"text": h["text"]}]})
        message = message or ("(Ich habe dir eine Datei geschickt.)" if attachments else "")
        if contents and contents[-1]["role"] == "user":
            contents[-1]["parts"][0]["text"] += "\n\n" + message
        else:
            contents.append({"role": "user", "parts": [{"text": message}]})
        for a in attachments or []:
            contents[-1]["parts"].append({"inlineData": {"mimeType": a["mime"], "data": _b64(a["data"])}})
        from . import livechat as live
        for _ in range(steps):
            tok = live.STREAM.set(True)
            try:
                data = await self._generate(contents, system, attr=attr)
            finally:
                live.STREAM.reset(tok)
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
            live.tools_running([c.get("name", "") for c in calls if c.get("name") != "load_tools"])
            responses = []
            if len(calls) > 1 and all(_read_only(c["name"]) for c in calls):  # nur lesen: alle gleichzeitig holen
                results = await asyncio.gather(*(self.tools.run(c["name"], c.get("args") or {}) for c in calls),
                                               return_exceptions=True)
                for call, result in zip(calls, results):
                    if isinstance(result, BaseException):
                        result = {"error": str(result)[:300]}
                    used.append((call["name"], result))
                    log.info("Tool %s(%s) -> %s", call["name"], call.get("args"), str(result)[:300])
                    responses.append({"functionResponse": {"name": call["name"], "response": result}})
                contents.append({"role": "user", "parts": responses})
                continue
            for call in calls:
                if call["name"] == "load_tools":
                    result = self._load_tools((call.get("args") or {}).get("group", ""))
                    responses.append({"functionResponse": {"name": call["name"], "response": result}})
                    continue
                result = await self.tools.run(call["name"], call.get("args") or {})
                used.append((call["name"], result))
                log.info("Tool %s(%s) -> %s", call["name"], call.get("args"), str(result)[:300])
                responses.append({"functionResponse": {"name": call["name"], "response": result}})
            contents.append({"role": "user", "parts": responses})
        return await self._too_much(contents, system)

    async def _too_much(self, contents: list[dict], system: str) -> str:
        """Schritte aufgebraucht: freundlich sagen, was schon erledigt ist – den Rest mit „weiter“."""
        summary = ""
        try:
            contents[-1]["parts"].append({"text": TOO_MUCH_NOTE})
            body = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]},
                    "generationConfig": {"temperature": 0.3}}
            summary = self._text(await self._post(body))
        except Exception:  # noqa: BLE001 – dann eben ohne Zusammenfassung
            log.exception("Zusammenfassung nach zu vielen Schritten")
        return "\n\n".join(x for x in (TOO_MUCH, summary, TOO_MUCH_END) if x)

    async def _self_check(self, message: str, answer: str, used: list) -> str:
        """Zweiter Blick auf Antworten mit Fakten/Zahlen/Terminen, bevor sie rausgehen."""
        svc = self.tools.svc
        if not svc.store.get("self_check", True) or len(answer) < 40:
            return answer
        from . import load
        if getattr(svc, "guest", False) and load.busy():  # bei Überlastung: Nutzerkonten ohne zweite Prüf-Anfrage
            return answer
        mathy = re.search(r"\d\s*[-+*/^=:×]\s*\d|prozent|%|wurzel|rechne", message or "", re.I)
        if not mathy:  # zweiter Blick (eine ganze KI-Anfrage mehr) nur noch bei Rechnungen – Antworten kommen schneller
            return answer
        facts = "\n".join(f"- {n}: {json.dumps(r, ensure_ascii=False, default=str)[:700]}" for n, r in used[-8:])
        prompt = ("Prüfe die ANTWORT eines Assistenten auf sachliche Fehler: falsche Rechnungen, falsche "
                  "Daten/Wochentage/Uhrzeiten, Widersprüche zu den Tool-Ergebnissen, erfundene Fakten. Stil, Länge "
                  "und Ton sind egal. Ist alles korrekt, antworte NUR mit OK. Sonst gib die vollständig korrigierte "
                  "Antwort im selben Stil zurück, ohne Hinweis auf die Prüfung.\n\n"
                  f"FRAGE: {message}\n\nTOOL-ERGEBNISSE:\n{facts or '(keine)'}\n\nANTWORT:\n{answer}")
        try:
            data = await self._post({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                     "generationConfig": {"temperature": 0}})
        except Exception:  # noqa: BLE001
            return answer
        checked = self._text(data).strip()
        if not checked or checked.upper().startswith("OK") or len(checked) < len(answer) * 0.4:
            return answer
        log.info("Selbstkontrolle hat die Antwort korrigiert")
        return checked

    async def run_code(self, task: str) -> dict:
        """Echte Python-Ausführung bei Google (Code-Execution). Liefert Text, Ergebnisse und Bilder."""
        from . import openai_ai
        if openai_ai.on():
            raise openai_ai.Unsupported("Code ausführen gibt es mit OpenAI in YPA noch nicht.")
        data = await self._post({"contents": [{"role": "user", "parts": [{"text": task}]}],
                                 "tools": [{"code_execution": {}}], "generationConfig": {"temperature": 0.2}})
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts", [])
        out = {"text": "", "code": [], "output": [], "images": []}
        for p in parts:
            if p.get("thought"):
                continue
            if "text" in p:
                out["text"] += p["text"]
            elif "executableCode" in p:
                out["code"].append(p["executableCode"].get("code", ""))
            elif "codeExecutionResult" in p:
                out["output"].append(p["codeExecutionResult"].get("output", ""))
            elif "inlineData" in p:
                out["images"].append(base64.b64decode(p["inlineData"]["data"]))
        return out

    async def make_image(self, prompt: str) -> tuple[bytes | None, str]:
        """Bild erzeugen (Gemini-Bildmodell). Gibt (Bild, Text) zurück."""
        from . import openai_ai
        if openai_ai.on():
            raise openai_ai.Unsupported("Bilder erzeugen gibt es mit OpenAI in YPA noch nicht.")
        data = await self._post({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                 "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}, attr="image_model")
        img, text = None, ""
        for p in ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts", []):
            if "inlineData" in p and img is None:
                img = base64.b64decode(p["inlineData"]["data"])
            elif "text" in p and not p.get("thought"):
                text += p["text"]
        return img, text.strip()

    async def deep(self, prompt: str) -> str:
        """Schwere Aufgaben mit dem großen Modell (Pro). Ist dessen Limit voll -> normales Modell."""
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}}
        try:
            data = await self._post(body, attr="pro_model")
        except Exception as e:  # noqa: BLE001
            log.warning("Pro-Modell nicht verfügbar (%s) – nutze %s", e, self.model)
            data = await self._post(body)
        return self._text(data)

    async def read_file(self, attachment: dict) -> str:
        """Liest Foto/PDF fürs Dokument-Gedächtnis: erste Zeile Titel, danach der komplette Inhalt."""
        data = await self._post({"contents": [{"role": "user", "parts": [
            {"text": "Erste Zeile: ein kurzer, aussagekräftiger Titel (z. B. 'Bio-Arbeitsblatt Mitose'). Danach den "
                     "VOLLSTÄNDIGEN Text dieses Dokuments wortgetreu abschreiben; bei Bildern ohne Text kurz "
                     "beschreiben, was zu sehen ist. Keine Kommentare."},
            {"inlineData": {"mimeType": attachment["mime"], "data": _b64(attachment["data"])}}]}],
            "generationConfig": {"temperature": 0}})
        return self._text(data)

    async def json_task(self, instruction: str, material: str, strong: bool = False) -> str:
        """Auftrag, dessen Antwort reines JSON sein soll. strong: zuerst das große Modell versuchen."""
        if not self.ready:
            return "[]"
        body = {
            "contents": [{"role": "user", "parts": [{"text": f"{instruction}\n\n{material}"}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
        }
        if strong:
            try:
                return self._text(await self._post(body, attr="pro_model")) or "[]"
            except Exception as e:  # noqa: BLE001
                log.warning("Pro-Modell für JSON nicht verfügbar (%s)", e)
        data = await self._post(body)
        return self._text(data) or "[]"

    async def summarize(self, instruction: str, material: str, now: datetime) -> str:
        """Einfacher Text-Auftrag ohne Funktionen (z. B. Nachrichten für GW zusammenfassen)."""
        if not self.ready:
            return material[:1500]
        store = self.tools.svc.store
        data = await self._generate([{"role": "user", "parts": [{"text": f"{instruction}\n\n{material}"}]}],
                                    system_prompt(now, None, store.memories(), store.get("persona")),
                                    with_tools=False)
        return self._text(data) or material[:1500]
