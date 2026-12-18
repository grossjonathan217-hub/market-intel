"""Werkzeugauswahl für Nutzerkonten: Nur passende Werkzeuge gehen an die KI (spart Tokens und Geld).

- Grundausstattung (Alltag) geht immer mit.
- Spezialgruppen kommen dazu, wenn Schlagwörter in der Nachricht oder den letzten Nachrichten stehen
  oder die Gruppe im Gespräch gerade benutzt wurde.
- Fehlt etwas, holt die KI eine Gruppe selbst nach (Werkzeug ``load_tools``); das wird gezählt.
- Reihenfolge ist fest (Grundausstattung zuerst), damit Googles Zwischenspeicher (Caching) greift.
"""
from __future__ import annotations

import re
import time

GROUPS: dict[str, dict] = {
    "schule": {
        "label": "Schule: Stundenplan, Noten, Lernpläne, freie Zeit",
        "tools": ["get_timetable", "get_grades", "add_grade", "delete_grade", "grade_needed", "create_study_plan",
                  "set_tutor_mode", "find_free_time", "add_homework", "get_homework"],
        "kw": r"note|zeugnis|stundenplan|stunden|schule|klausur|klassenarbeit|\btest|prüfung|lernplan|vertretung|"
              r"untis|durchschnitt|frei(e|en)? zeit|zeitfenster|nachhilfe|lernmodus|tutor|hausaufg|\bha\b|\bhü\b|"
              r"aufgabe auf|abgabe",
    },
    "lernen": {
        "label": "Lernen: Lernkarten, Abfragen, Probeklausur, Formeln",
        "tools": ["add_learning_items", "list_learning_sets", "quiz_next", "quiz_record", "delete_learning_set",
                  "make_flashcards", "next_flashcard", "grade_flashcard", "list_flashcard_decks", "create_mock_exam",
                  "grade_mock_exam", "show_formula"],
        "kw": r"lernkart|karteikart|vokabel|abfrag|frag mich|quiz|probeklausur|formel|\blern|üben|wiederhol",
    },
    "countdown": {
        "label": "Countdowns: Tage bis zu einem Ereignis",
        "tools": ["add_countdown", "list_countdowns", "delete_countdown"],
        "kw": r"countdown|runterzähl|zähl.{0,20}runter|wie (lange|viele tage) (noch|bis)|tage bis|noch \d+ tage",
    },
    "gedaechtnis": {
        "label": "Gemerktes verwalten: anzeigen, ändern, vergessen",
        "tools": ["forget", "update_memory", "list_memories"],
        "kw": r"vergiss|vergessen|gemerkt|was weißt du|was du (über mich )?weißt|stimmt nicht mehr|nicht mehr "
              r"(richtig|aktuell)|korrigier|änder.{0,20}(merk|info)",
    },
    "email": {
        "label": "E-Mail: Mails lesen und Entwürfe",
        "tools": ["get_emails", "read_email", "draft_email"],
        "kw": r"mail|gmail|postfach|inbox|posteingang",
    },
    "unterwegs": {
        "label": "Unterwegs und Wecken: Bus/Bahn, Losgehzeit, Wohnort, Weckerplanung",
        "tools": ["find_connections", "plan_departure", "plan_wakeup", "set_home_location", "set_alarm_preferences"],
        "kw": r"\bbus|bahn|\bzug|verbindung|abfahrt|\blos\b|losgehen|haltestelle|fahr|wohn|weck|aufsteh|pünktlich",
    },
    "licht": {
        "label": "Licht und Fokus: Lampen, Szenen, Wecklicht, Fokus-Timer",
        "tools": ["list_lights", "control_lights", "light_scene", "set_wake_light", "start_focus_timer",
                  "stop_focus_timer"],
        "kw": r"licht|lampe|\bhell|dunkel|farbe|szene|fokus|pomodoro|konzentr",
    },
    "verknuepfungen": {
        "label": "Eigene Verknüpfungen: Apple Home (Hue & Co. über Kurzbefehle), neue Dienste wünschen",
        "tools": ["home_actions", "run_home_action", "add_home_action", "remove_home_action", "request_integration",
                  "schedule_home_action"],
        "kw": r"verknüpf|verbind|einricht|hue|philips|homekit|apple home|home-app|smart ?home|ikea|nanoleaf|"
              r"steckdose|heizung|thermostat|spotify|moodle|saug|licht|lampe|szene|zeitplan|automati",
    },
    "bildschirm": {
        "label": "Bildschirmzeit: App-Limits und Nutzung",
        "tools": ["set_screen_limit", "remove_screen_limit", "get_screen_time"],
        "kw": r"bildschirm|screen|handyzeit|tiktok|instagram|snapchat|zock|app.?limit|am handy",
    },
    "boerse": {
        "label": "Börse, Nachrichten und Währungen",
        "tools": ["get_news", "market_status", "get_stock_quote", "add_watch", "list_watchlist", "remove_watch",
                  "get_market_report", "convert_currency"],
        "kw": r"aktie|börse|\bkurs|\bdax|nasdaq|s&p|watchlist|\betf|nachrichten|news|tagesschau|währung|dollar|"
              r"umrechn|bitcoin|krypto",
    },
    "ziele": {
        "label": "Gewohnheiten, Training, Stimmung, Ziele, Wochenrückblick",
        "tools": ["add_habit", "log_habit", "habit_stats", "delete_habit", "log_training", "training_stats",
                  "mood_insights", "mood_question_toggle", "add_goal", "goal_checkin", "list_goals", "close_goal",
                  "week_review"],
        "kw": r"gewohnheit|habit|serie|streak|training|trainier|sport|\bgym|jogg|gelaufen|stimmung|\bziel|"
              r"rückblick|fortschritt",
    },
    "kueche": {
        "label": "Küchendienst",
        "tools": ["kitchen_duty_answer", "kitchen_settings"],
        "kw": r"küche|spülmaschine|abwasch",
    },
    "recherche": {
        "label": "Recherche und Dokumente: gründliche Suche, Links, YouTube, Fotos/PDFs, schwere Aufgaben, Python",
        "tools": ["deep_research", "think_deeply", "read_webpage", "summarize_youtube", "search_documents",
                  "get_document", "delete_document", "run_python", "get_sources"],
        "kw": r"recherch|vergleich|https?://|www\.|\blink|youtube|video|dokument|arbeitsblatt|\bpdf|foto|beweis|quelle|woher weißt|"
              r"aufsatz|erörter|python|statistik|gründlich|ausführlich|zusammenfass",
    },
    "kreativ": {
        "label": "Erstellen: Bilder, Diagramme, QR-Codes, Dateien (PDF/Word/PowerPoint), Webseiten",
        "tools": ["create_image", "send_image", "make_chart", "create_diagram", "make_qr", "create_file",
                  "create_webpage", "list_webpages"],
        "kw": r"bild|zeichne|\bmal\b|diagramm|mindmap|grafik|chart|\bqr|datei|\bpdf|word|powerpoint|pptx|"
              r"präsentation|excel|webseite|website|mini-app|zeig mir wie .* aussieht",
    },
    "auftraege": {
        "label": "Aufträge: KI-Routinen, Hintergrund-Aufgaben, Webseiten beobachten",
        "tools": ["add_ai_routine", "list_ai_routines", "delete_ai_routine", "start_background_task",
                  "background_tasks_status", "watch_webpage", "list_watches", "delete_watch"],
        "kw": r"routine|jeden (tag|morgen|abend|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)|"
              r"regelmäßig|hintergrund|beobacht|überwach|melde dich|sag mir bescheid wenn|auftrag",
    },
    "kalenderimport": {
        "label": "Kalender aus Screenshots übertragen (Termine sammeln, Serien erkennen, eintragen)",
        "tools": ["calendar_screenshot", "calendar_import"],
        "kw": r"screenshot|bildschirmfoto|übertrag|importier|alle termine|kalender.{0,30}(bild|foto)",
    },
    "finanzen": {
        "label": "Finanzen: Beleg/Überweisung aus Foto oder Screenshot buchen",
        "tools": ["fin_buchen", "fin_regel"],
        "kw": r"beleg|kassenzettel|kassenbon|überweisung|sparkonto|gebucht|taschengeld|gehalt|lohn|nebenjob",
    },
    "fristen": {
        "label": "Premium: Abos, Verträge, Fristen (Kündigung, Rechnung), Tag planen, Rückwärts planen",
        "tools": ["add_contract", "add_deadline", "list_contracts", "close_contract", "plan_my_day", "plan_backwards"],
        "kw": r"\babo|vertrag|verträge|kündig|probe|testphase|gratis.?monat|frist|rechnung|zahlbar|mahnung|"
              r"überweis|widerspruch|\bbrief|bescheid|tag (planen|plan)|plan(e)? (mir )?(meinen|den) tag|tagesplan|"
              r"rückwärts|schritt(e|en)? bis|bis zum|deadline|vorbereit|umzug|bewerbung",
    },
    "einstellungen": {
        "label": "Einstellungen: Name/Stil, Sprachantworten, Verbesserungen, Status, KI-Modell, Anruf",
        "tools": ["set_persona", "set_voice_replies", "suggest_improvements", "decide_improvement",
                  "list_improvements", "switch_off_improvement", "system_status", "set_ai_model", "self_check_toggle",
                  "auto_learn", "start_call"],
        "kw": r"einstell|heißt|nenn dich|sprachantwort|vorles|stimme|verbesser|vorschlag|regel|status|"
              r"funktionier|modell|selbstkontrolle|dazulern|anruf|ruf mich|telefon|sprich mit mir|stil",
    },
}
GROUPED = {t for g in GROUPS.values() for t in g["tools"]}
_KW = {name: re.compile(g["kw"], re.I) for name, g in GROUPS.items()}
RECENT_SECONDS = 45 * 60      # eine Gruppe bleibt im Gespräch so lange dabei
HISTORY_LOOK = 3              # so viele letzte Nutzer-Nachrichten werden mit angeschaut

LOAD_TOOL = {
    "name": "load_tools",
    "description": "Weitere Werkzeuge holen, wenn für die Bitte ein passendes Werkzeug fehlt. Danach stehen sie "
                   "sofort bereit. Gruppen: " + "; ".join(f"{k} = {g['label']}" for k, g in GROUPS.items()) + ".",
    "parameters": {"type": "object", "properties": {
        "group": {"type": "string", "enum": list(GROUPS), "description": "Welche Gruppe gebraucht wird"}},
        "required": ["group"]},
}


def group_of(tool: str) -> str | None:
    for name, g in GROUPS.items():
        if tool in g["tools"]:
            return name
    return None


def pick_groups(store, message: str, history: list[dict] | None, attachments: bool = False) -> set[str]:
    """Gruppen für diese Nachricht: Schlagwörter (Nachricht + letzte Nachrichten) + kürzlich benutzte."""
    texts = [message or ""]
    texts += [h.get("text", "") for h in (history or []) if h.get("role") == "user"][-HISTORY_LOOK:]
    text = "\n".join(texts)
    picked = {name for name, rx in _KW.items() if rx.search(text)}
    if attachments:
        picked |= {"recherche", "lernen", "schule", "fristen", "kalenderimport"}
    try:
        if (store.get("chat_topics") or {}).get("finanzen") == store.current_chat():
            picked.add("finanzen")
    except Exception:  # noqa: BLE001
        pass
    try:  # im Chat „Kalender übertragen“ immer dabei
        cur = store.current_chat()
        if (store.get("chat_topics") or {}).get("kalender") == cur:
            picked.add("kalenderimport")
    except Exception:  # noqa: BLE001
        pass
    now = time.time()
    recent = store.get("tool_groups_recent") or {}
    picked |= {g for g, ts in recent.items() if g in GROUPS and now - ts < RECENT_SECONDS}
    return picked


def remember_groups(store, groups) -> None:
    groups = [g for g in groups if g in GROUPS]
    if not groups:
        return
    now = time.time()
    recent = {g: ts for g, ts in (store.get("tool_groups_recent") or {}).items() if now - ts < RECENT_SECONDS}
    recent.update({g: now for g in groups})
    store.set("tool_groups_recent", recent)


def select(decls: list[dict], groups: set[str]) -> list[dict]:
    """Grundausstattung zuerst (feste Reihenfolge), dann die Gruppen in fester Reihenfolge, zuletzt load_tools."""
    by_name = {d["name"]: d for d in decls}
    out = [d for d in decls if d["name"] not in GROUPED]
    for name, g in GROUPS.items():
        if name in groups:
            out += [by_name[t] for t in g["tools"] if t in by_name]
    if len(out) < len(decls):
        out.append(LOAD_TOOL)
    return out
