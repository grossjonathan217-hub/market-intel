"""Funktionen, die Gemini aufrufen darf („Function Calling“).

Gemini entscheidet anhand deiner Nachricht, welche Funktion es braucht, z. B.
„Am 20.12. hab ich eine Mathe-Arbeit“ -> add_calendar_event(title="Mathe-Arbeit", date="2026-12-20").
"""
from __future__ import annotations

import inspect
import re
import logging
import uuid

import httpx
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from . import agent, alarm, brain, coach, files, improve, smart, kitchen, lights, links, market, reminders, routines, school, screentime
from .integrations import news
from .integrations.db_transport import format_journeys
from .integrations import weather as wx
from .integrations.icloud_calendar import format_event
from .integrations.stocks import format_quote
from .integrations.untis import format_day, school_span
from .services import Services

log = logging.getLogger(__name__)


def _obj(props: dict, required: list[str] | None = None) -> dict:
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}
B = {"type": "boolean"}

SOURCES_KEY = "research_sources"
GUEST_ONLY = {"set_home_location"}

DECLARATIONS = [
    {"name": "get_calendar_events", "description": "Termine aus dem iCloud-Kalender abrufen (mit ID zum Bearbeiten/"
                                                   "Löschen).",
     "parameters": _obj({"start_date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "days": {**I, "description": "Anzahl Tage ab start_date, Standard 7"},
                         "query": {**S, "description": "nur Termine, deren Titel/Ort das enthält, z. B. 'Mathe'"}})},
    {"name": "delete_calendar_event", "description": "Termin aus dem iCloud-Kalender löschen. ID vorher mit "
                                                     "get_calendar_events suchen.",
     "parameters": _obj({"event_id": S,
                         "whole_series": {**B, "description": "true nur, wenn ich eine ganze Terminserie löschen will"}},
                        ["event_id"])},
    {"name": "update_calendar_event", "description": "Termin ändern: Titel, Datum, Uhrzeit, Ort, Notiz oder Kalender. "
                                                     "Nur die Felder angeben, die sich ändern. ID vorher mit "
                                                     "get_calendar_events suchen.",
     "parameters": _obj({"event_id": S, "title": S, "date": {**S, "description": "YYYY-MM-DD"},
                         "start_time": {**S, "description": "HH:MM"}, "end_time": {**S, "description": "HH:MM"},
                         "all_day": {**B, "description": "true = ganztägig machen"},
                         "location": {**S, "description": "neuer Ort; leerer Text = Ort entfernen"},
                         "notes": S, "calendar": {**S, "description": "in diesen Kalender verschieben"},
                         "whole_series": B}, ["event_id"])},
    {"name": "add_calendar_event",
     "description": "Termin in den iCloud-Kalender eintragen. Bekommt automatisch Erinnerungen 1 Woche und 2 Tage vorher. "
                    "Ohne Uhrzeit wird es ein ganztägiger Termin.",
     "parameters": _obj({"title": S, "date": {**S, "description": "YYYY-MM-DD"},
                         "start_time": {**S, "description": "HH:MM, leer = ganztägig"},
                         "end_time": {**S, "description": "HH:MM, optional"},
                         "location": S, "notes": S,
                         "calendar": {**S, "description": "Name des passenden Kalenders aus der Liste 'Verfügbare "
                                                          "Kalender' im Systemprompt"},
                         "repeat": {**S, "enum": ["weekly", "biweekly", "monthly", "monthly_nth", "yearly"],
                                    "description": "Serie: jede Woche, alle 2 Wochen, jeden Monat am gleichen Tag, "
                                                   "jeden Monat am gleichen Wochentag (z. B. 1. Montag), jährlich"},
                         "repeat_until": {**S, "description": "YYYY-MM-DD, letzte Wiederholung (optional)"}},
                        ["title", "date"])},
    {"name": "calendar_screenshot",
     "description": "Kalender-Screenshot auswerten: ALLE Termine, die auf dem Bild zu sehen sind, für EINEN Monat "
                    "übergeben. Sie werden gesammelt (noch nicht eingetragen); Wiederholungen (wöchentlich/monatlich) "
                    "erkennt das Werkzeug selbst über alle bisher geschickten Monate. Danach Ergebnis zeigen und "
                    "fragen, ob eingetragen werden soll.",
     "parameters": _obj({"month": {**S, "description": "YYYY-MM des Monats auf dem Screenshot"},
                         "events": {"type": "array", "items": _obj({
                             "title": S, "date": {**S, "description": "YYYY-MM-DD"},
                             "time": {**S, "description": "HH:MM Beginn, leer = ganztägig"},
                             "end_time": {**S, "description": "HH:MM, optional"}, "location": S},
                             ["title", "date"])}}, ["month", "events"])},
    {"name": "fin_buchen",
     "description": "Finanzen: einen Beleg (Kassenzettel) oder eine Überweisung buchen, die der Nutzer als Foto/Screenshot "
                    "geschickt hat. art: einkauf, beleg, sonstiges (Ausgabe), sparen (Überweisung auf ein Sparkonto, "
                    "konto = Name), einnahme.",
     "parameters": _obj({"art": {**S, "enum": ["einkauf", "beleg", "sonstiges", "sparen", "einnahme"]},
                         "betrag": {**N, "description": "Betrag in Euro, positiv"}, "text": {**S, "description": "Geschäft/Zweck"},
                         "konto": {**S, "description": "Nur bei sparen: Name des Sparkontos"},
                         "datum": {**S, "description": "YYYY-MM-DD laut Beleg, optional"},
                         "markt": {**S, "description": "Geschäft laut Beleg, z. B. Lidl"},
                         "positionen": {"type": "array", "description": "Einzelne Artikel des Belegs (für Preis-Lernen)",
                                        "items": _obj({"name": S, "preis": N}, ["name", "preis"])}}, ["art", "betrag"])},
    {"name": "fin_regel",
     "description": "Finanzen: regelmäßiges Geld eintragen, das YPA am Zahltag automatisch bucht (z. B. „50 € "
                    "Taschengeld am 1.“, „40 € Nebenjob jeden Freitag“, „Gehalt 900 € am 28.“).",
     "parameters": _obj({"art": {**S, "enum": ["taschengeld", "gehalt", "nebenjob", "sonstiges"]},
                         "betrag": {**N, "description": "Betrag in Euro"},
                         "rhythmus": {**S, "enum": ["monat", "woche"]},
                         "tag": {**I, "description": "monat: Tag im Monat 1–31; woche: 0=Montag … 6=Sonntag"}},
                        ["art", "betrag", "rhythmus", "tag"])},
    {"name": "calendar_import",
     "description": "Die gesammelten Screenshot-Termine jetzt in den Kalender eintragen (nach Zustimmung) – "
                    "oder mit discard=true verwerfen.",
     "parameters": _obj({"skip": {"type": "array", "items": I,
                                  "description": "Nummern aus der Vorschau, die NICHT eingetragen werden sollen"},
                         "discard": B})},
    {"name": "add_todo", "description": "Neues To-do speichern. Ohne Datum = heute. Fällige To-dos werden alle 30 Min "
                                        "erinnert, bis sie als erledigt gemeldet werden.",
     "parameters": _obj({"text": S, "due": {**S, "description": "YYYY-MM-DD; leer = heute"},
                         "time": {**S, "description": "HH:MM, ab wann erinnert wird (optional)"},
                         "longterm": {**B, "description": "true = langfristig/irgendwann, ohne Datum und ohne "
                                                          "Nachhaken"}}, ["text"])},
    {"name": "list_todos", "description": "Offene To-dos auflisten (inkl. Hausaufgaben und Lerneinheiten)."},
    {"name": "complete_todo", "description": "To-do als erledigt markieren (ID aus list_todos).",
     "parameters": _obj({"todo_id": I}, ["todo_id"])},
    {"name": "snooze_todo", "description": "Erinnerung an ein To-do verschieben, z. B. bei 'keine Zeit'. Ohne ID: alle "
                                           "gerade erinnerten To-dos.",
     "parameters": _obj({"todo_id": I, "minutes": {**I, "description": "Standard 60"}})},
    {"name": "add_reminder", "description": "Erinnerung zu einem Zeitpunkt anlegen, auch wiederkehrend.",
     "parameters": _obj({"text": S, "date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "time": {**S, "description": "HH:MM"},
                         "in_minutes": {**I, "description": "Alternativ: in X Minuten"},
                         "repeat": {**S, "enum": ["none", "daily", "weekdays", "weekly", "monthly"]},
                         "weekdays": {**S, "description": "bei weekly, z. B. 'mo,mi' oder 'so'"}}, ["text"])},
    {"name": "list_reminders", "description": "Alle aktiven Erinnerungen auflisten."},
    {"name": "delete_reminder", "description": "Erinnerung löschen (ID aus list_reminders). forever=true wenn ich "
     "'für immer'/'komplett'/'ganz' löschen sage oder es eine einmalige ist: dann endgültig weg. Ohne forever wird "
     "eine wiederkehrende nur EINMAL übersprungen.",
     "parameters": _obj({"reminder_id": I, "forever": B}, ["reminder_id"])},
    {"name": "add_homework", "description": "Hausaufgabe eintragen. Erinnerung am Vortag der Abgabe (alle 30 Min bis "
                                            "erledigt). Ohne due wird die nächste Stunde des Fachs gesucht.",
     "parameters": _obj({"subject": S, "task": S, "due": {**S, "description": "YYYY-MM-DD optional"}},
                        ["subject", "task"])},
    {"name": "get_homework", "description": "Alle offenen Hausaufgaben (mit Abgabetag) und sonstigen To-dos aus meiner "
                                            "Notiz 'HA' anzeigen.",
     "parameters": _obj({"subject": {**S, "description": "optional, nur dieses Fach"}})},
    {"name": "create_study_plan", "description": "Lernplan für eine Arbeit/Prüfung: verteilt Lerneinheiten auf die Tage "
                                                 "davor (als To-dos mit Erinnerung).",
     "parameters": _obj({"exam_title": S, "exam_date": {**S, "description": "YYYY-MM-DD"},
                         "topics": {"type": "array", "items": S, "description": "Themen je Lerneinheit, optional"},
                         "sessions": {**I, "description": "Anzahl Einheiten, Standard bis 4"}},
                        ["exam_title", "exam_date"])},
    {"name": "grade_needed", "description": "Notenrechner: welche Note brauche ich in der nächsten Arbeit für einen "
                                            "Ziel-Schnitt?",
     "parameters": _obj({"subject": S, "target_average": N,
                         "weight": {**N, "description": "Gewicht der nächsten Note, Standard 1"}},
                        ["subject", "target_average"])},
    {"name": "add_learning_items", "description": "Lernkarten (Vokabeln/Fragen) in einem Abfrage-Set speichern.",
     "parameters": _obj({"set_name": {**S, "description": "z. B. 'Englisch Unit 3'"},
                         "items": {"type": "array", "items": _obj({"question": S, "answer": S},
                                                                  ["question", "answer"])}},
                        ["set_name", "items"])},
    {"name": "list_learning_sets", "description": "Gespeicherte Abfrage-Sets mit Lernstand auflisten."},
    {"name": "quiz_next", "description": "Nächste Abfrage-Frage holen (unsichere Karten zuerst).",
     "parameters": _obj({"set_name": S}, ["set_name"])},
    {"name": "quiz_record", "description": "Ergebnis einer Abfrage-Frage speichern.",
     "parameters": _obj({"item_id": I, "correct": B}, ["item_id", "correct"])},
    {"name": "delete_learning_set", "description": "Ein Abfrage-Set löschen.",
     "parameters": _obj({"set_name": S}, ["set_name"])},
    {"name": "get_emails", "description": "Gmail lesen: ungelesene Mails oder Suche im Gmail-Suchformat.",
     "parameters": _obj({"query": {**S, "description": "z. B. 'from:schule newer_than:3d'; leer = ungelesene"},
                         "limit": I})},
    {"name": "read_email", "description": "Eine Mail vollständig lesen (uid aus get_emails).",
     "parameters": _obj({"uid": S}, ["uid"])},
    {"name": "find_connections", "description": "Bus-/Bahnverbindungen (Fahrplan der Deutschen Bahn) suchen.",
     "parameters": _obj({"origin": {**S, "description": "Start-Haltestelle; leer = Heimathaltestelle"},
                         "destination": S,
                         "date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "time": {**S, "description": "HH:MM, Standard jetzt"},
                         "arrive_by": {**B, "description": "true = Ankunftszeit statt Abfahrtszeit"}},
                        ["destination"])},
    {"name": "plan_departure", "description": "Wann muss ich los? Sucht die passende Verbindung, um pünktlich anzukommen, "
                                              "und legt eine Los-geh-Erinnerung an.",
     "parameters": _obj({"destination": S, "arrival_time": {**S, "description": "HH:MM"},
                         "date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "origin": {**S, "description": "leer = Heimathaltestelle"}, "title": S},
                        ["destination", "arrival_time"])},
    {"name": "send_image", "description": "Ein Bild zu einer Person, einem Ort, Tier oder Ding (aus Wikipedia) direkt "
                                          "in den Chat schicken.",
     "parameters": _obj({"query": {**S, "description": "z. B. 'Julius Caesar'"}}, ["query"])},
    {"name": "get_weather", "description": "Wettervorhersage mit Tipps (Schirm, Jacke …).",
     "parameters": _obj({"city": {**S, "description": "leer = Heimatort"}, "days": {**I, "description": "1-7"}})},
    {"name": "set_home_location", "description": "Wohnort (und optional nächste Haltestelle) des Nutzers speichern – "
                                              "für Wetter und Bahnverbindungen. Nutzen, wenn er sagt, wo er wohnt.",
     "parameters": _obj({"city": S, "stop": {**S, "description": "Haltestelle in der Nähe, optional"}}, ["city"])},
    {"name": "add_countdown", "description": "Countdown anlegen (erscheint im Morgenbrief).",
     "parameters": _obj({"title": S, "date": {**S, "description": "YYYY-MM-DD"}}, ["title", "date"])},
    {"name": "list_countdowns", "description": "Countdowns auflisten (inkl. nächste Ferien)."},
    {"name": "delete_countdown", "description": "Countdown löschen.", "parameters": _obj({"countdown_id": I},
                                                                                         ["countdown_id"])},
    {"name": "list_lights", "description": "Govee-Lampen auflisten."},
    {"name": "control_lights", "description": "Govee-Licht steuern: an/aus, Helligkeit, Farbe.",
     "parameters": _obj({"device": {**S, "description": "Lampenname oder leer für alle"},
                         "power": {**B, "description": "true = an, false = aus"},
                         "brightness": {**I, "description": "1-100"},
                         "color": {**S, "description": "z. B. rot, blau, warmweiß oder #RRGGBB"}})},
    {"name": "plan_wakeup", "description": "Wecker planen, wenn ich zu einer Uhrzeit irgendwo sein muss: sucht die "
                                           "Verbindung, rechnet Fertigmachzeit ab, stellt den Wecker und eine "
                                           "Los-geh-Erinnerung.",
     "parameters": _obj({"destination": S, "arrival_time": {**S, "description": "HH:MM"},
                         "date": {**S, "description": "YYYY-MM-DD, Standard morgen"},
                         "origin": {**S, "description": "leer = Heimathaltestelle"},
                         "prep_minutes": {**I, "description": "Fertigmachzeit, leer = gespeicherter Standard"},
                         "travel_minutes": {**I, "description": "nur wenn keine Verbindung gefunden wird: Fahrzeit"},
                         "title": S}, ["destination", "arrival_time"])},
    {"name": "set_alarm", "description": "Wecker für einen Tag auf eine Uhrzeit stellen.",
     "parameters": _obj({"time": {**S, "description": "HH:MM"},
                         "date": {**S, "description": "YYYY-MM-DD; leer = nächster passender Morgen"},
                         "reason": S}, ["time"])},
    {"name": "alarm_off", "description": "Wecker für einen Tag ausschalten (auch den automatischen Schulwecker).",
     "parameters": _obj({"date": {**S, "description": "YYYY-MM-DD, Standard morgen"}})},
    {"name": "set_screen_limit", "description": "Bildschirmzeit für eine App einstellen/ändern: Tageslimit und/oder "
                                                "Stups nach X Minuten am Stück (0 = aus).",
     "parameters": _obj({"app": {**S, "description": "App-Name, z. B. TikTok"},
                         "daily_limit_minutes": {**I, "description": "Minuten pro Tag, 0 = kein Limit"},
                         "nudge_after_minutes": {**I, "description": "Stups nach so vielen Minuten am Stück, 0 = aus"}},
                        ["app"])},
    {"name": "remove_screen_limit", "description": "Bildschirmzeit-Einstellung einer App entfernen (zurück auf Standard).",
     "parameters": _obj({"app": S}, ["app"])},
    {"name": "get_screen_time", "description": "Heutige Bildschirmzeit je App und die eingestellten Limits.",
     "parameters": _obj({"app": {**S, "description": "nur diese App, leer = alle"}})},
    {"name": "list_alarms", "description": "Wecker der nächsten Tage anzeigen.",
     "parameters": _obj({"days": {**I, "description": "Standard 7"}})},
    {"name": "set_alarm_preferences", "description": "Wecker-Einstellungen: Fertigmachzeit morgens, automatischer "
                                                     "Schulwecker an Schultagen und feste Schul-Weckzeit (zur 1. Stunde).",
     "parameters": _obj({"prep_minutes": I, "school_auto": B,
                         "school_time": {**S, "description": "HH:MM feste Weckzeit an Schultagen (zur 1. Stunde); "
                                                              "'aus' = wieder berechnen"},
                         "school_shift": {**B, "description": "bei späterem Schulbeginn später wecken (Standard ja)"}})},
    {"name": "light_scene", "description": "Licht-Szene: lernen, lesen, chillen, film, party, gute nacht.",
     "parameters": _obj({"scene": S, "device": {**S, "description": "Lampe, leer = alle"}}, ["scene"])},
    {"name": "set_wake_light", "description": "Sonnenaufgangs-Wecklicht einstellen (Licht wird vor dem Aufstehen langsam "
                                              "heller). mode 'auto' = an Schultagen erste Stunde minus offset.",
     "parameters": _obj({"enabled": B, "mode": {**S, "enum": ["auto", "fixed"]},
                         "time": {**S, "description": "HH:MM bei mode fixed"},
                         "offset_minutes": {**I, "description": "bei auto: Minuten vor der 1. Stunde, Standard 75"},
                         "duration_minutes": {**I, "description": "Dauer des Hellerwerdens, Standard 20"},
                         "days": {**S, "description": "bei fixed, z. B. 'mo,di,mi,do,fr'"},
                         "device": S}, ["enabled"])},
    {"name": "start_focus_timer", "description": "Pomodoro-Fokus-Timer starten (Lernlicht, Pausen-Nachrichten, "
                                                 "Nicht-stören).",
     "parameters": _obj({"minutes": {**I, "description": "Standard 25"}, "pause": {**I, "description": "Standard 5"},
                         "rounds": {**I, "description": "Standard 4"}, "lights": B})},
    {"name": "stop_focus_timer", "description": "Fokus-Timer beenden.", "parameters": _obj({"reason": S})},
    {"name": "get_timetable", "description": "Untis-Stundenplan abrufen.",
     "parameters": _obj({"date": {**S, "description": "YYYY-MM-DD, Standard heute"},
                         "days": {**I, "description": "Anzahl Tage, Standard 1"}})},
    {"name": "get_grades", "description": "Noten und Durchschnitte anzeigen.",
     "parameters": _obj({"subject": {**S, "description": "Fach, leer = alle"}})},
    {"name": "add_grade", "description": "Neue Note eintragen.",
     "parameters": _obj({"subject": S, "grade": {**N, "description": "z. B. 2 oder 2.5"},
                         "weight": {**N, "description": "Gewichtung, Standard 1 (Schulaufgabe z. B. 2)"},
                         "kind": {**S, "description": "z. B. Schulaufgabe, Ex, mündlich"},
                         "date": {**S, "description": "YYYY-MM-DD"}}, ["subject", "grade"])},
    {"name": "delete_grade", "description": "Falsch eingetragene Note löschen (ID aus get_grades).",
     "parameters": _obj({"grade_id": I}, ["grade_id"])},
    {"name": "kitchen_duty_answer", "description": "Antwort auf Küchendienst-Frage: erledigt ja/nein.",
     "parameters": _obj({"done": B}, ["done"])},
    {"name": "kitchen_settings", "description": "Küchendienst-Erinnerung anzeigen/ändern: an/aus, Tage, Uhrzeit "
     "der ersten Frage, Abend-Erinnerung, Nachhak-Abstand. Ohne Parameter = nur anzeigen.",
     "parameters": _obj({"on": B, "days": {**S, "description": "z.B. 'mo,di'"}, "first_ask": {**S, "description": "HH:MM"},
                         "evening": {**S, "description": "HH:MM"}, "nag_minutes": I})},
    {"name": "get_news", "description": "Aktuelle wichtige Nachrichten (Tagesschau)."},
    {"name": "market_status", "description": "Ist die New Yorker Börse heute/gerade offen?"},
    {"name": "get_stock_quote", "description": "Aktueller Aktien-/Indexkurs.",
     "parameters": _obj({"stock": {**S, "description": "Name oder Kürzel, z. B. Apple oder AAPL"}}, ["stock"])},
    {"name": "add_watch", "description": "Aktie zur Watchlist hinzufügen, optional mit Kursalarm.",
     "parameters": _obj({"stock": S, "above": {**N, "description": "Alarm, wenn Kurs darüber steigt"},
                         "below": {**N, "description": "Alarm, wenn Kurs darunter fällt"}}, ["stock"])},
    {"name": "list_watchlist", "description": "Watchlist mit aktuellen Kursen und Alarmen."},
    {"name": "remove_watch", "description": "Aktie von der Watchlist nehmen.", "parameters": _obj({"stock": S},
                                                                                                  ["stock"])},
    {"name": "get_market_report", "description": "Börsen-Tagesbericht (Indizes, Watchlist, Nachrichten)."},
    {"name": "add_habit", "description": "Gewohnheit anlegen, die getrackt wird (Serien 🔥).",
     "parameters": _obj({"name": S, "remind_time": {**S, "description": "HH:MM tägliche Erinnerung, optional"}},
                        ["name"])},
    {"name": "log_habit", "description": "Gewohnheit als erledigt eintragen.",
     "parameters": _obj({"name": S, "date": {**S, "description": "YYYY-MM-DD, Standard heute"}}, ["name"])},
    {"name": "habit_stats", "description": "Gewohnheiten mit Serien und Wochenbilanz."},
    {"name": "delete_habit", "description": "Gewohnheit löschen.", "parameters": _obj({"name": S}, ["name"])},
    {"name": "log_training", "description": "Training ins Trainings-Tagebuch eintragen.",
     "parameters": _obj({"title": S, "rating": {**I, "description": "1-10"}, "duration_min": I, "notes": S,
                         "date": {**S, "description": "YYYY-MM-DD, Standard heute"}})},
    {"name": "training_stats", "description": "Trainings-Tagebuch: Fortschritt und letzte Einträge.",
     "parameters": _obj({"days": {**I, "description": "Zeitraum, Standard 30"}})},
    {"name": "add_note", "description": "Notiz/Idee speichern.", "parameters": _obj({"text": S}, ["text"])},
    {"name": "search_notes", "description": "Notizen durchsuchen (leer = neueste).", "parameters": _obj({"query": S})},
    {"name": "delete_note", "description": "Notiz löschen.", "parameters": _obj({"note_id": I}, ["note_id"])},
    {"name": "add_list_item", "description": "Etwas auf eine Liste setzen: Einkaufsliste, Wunschliste (optional mit "
                                             "Wunschpreis für Preisalarm) oder eine eigene/geteilte Liste aus der App "
                                             "(list_name, z. B. „Einkauf Familie“, „Klassenfahrt“). Mehrere Sachen mit "
                                             "Komma trennen.",
     "parameters": _obj({"list": {**S, "enum": ["einkauf", "wunsch", "andere"]}, "item": S,
                         "list_name": {**S, "description": "Name einer App-Liste, falls genannt"},
                         "target_price": {**N, "description": "Euro, nur Wunschliste"}}, ["list", "item"])},
    {"name": "get_list", "description": "Einkaufs-, Wunsch- oder eine eigene/geteilte App-Liste anzeigen.",
     "parameters": _obj({"list": {**S, "enum": ["einkauf", "wunsch", "andere"]},
                         "list_name": {**S, "description": "Name einer App-Liste, falls genannt"}}, ["list"])},
    {"name": "lists_overview", "description": "Alle Listen der Person in der App (eigene und geteilte) mit Anzahl offener "
                                              "Einträge und wer mitmacht.",
     "parameters": _obj({"kind": {**S, "description": "Optional: nur einkauf, todo oder frei"}})},
    {"name": "add_recipe_to_list", "description": "Die Zutaten eines Gerichts aus der YPA-Rezeptsammlung auf die "
                                                  "Einkaufsliste setzen (Gewürze/Öl, die man meist hat, weglassen).",
     "parameters": _obj({"dish": S, "list_name": {**S, "description": "Name der Liste, sonst die Einkaufsliste"}},
                        ["dish"])},
    {"name": "remove_list_item", "description": "Eintrag von einer Liste nehmen/abhaken (ID aus get_list).",
     "parameters": _obj({"item_id": I}, ["item_id"])},
    {"name": "set_persona", "description": "Meinen Namen oder Stil als Assistent ändern.",
     "parameters": _obj({"name": S, "style": S})},
    {"name": "set_voice_replies", "description": "Sprachantworten einstellen: aus, auto (nur auf Sprachnachrichten), "
                                                 "immer. Optional Morgenbrief vorlesen und Stimme.",
     "parameters": _obj({"mode": {**S, "enum": ["aus", "auto", "immer"]}, "morning_brief": B,
                         "voice": {**S, "description": "Gemini-Stimme, z. B. Kore, Puck, Charon, Aoede"}})},
    {"name": "suggest_improvements", "description": "Selbstprüfung jetzt: Vorschläge machen, wie ich besser werden kann."},
    {"name": "decide_improvement", "description": "Meine Entscheidung zu einem Verbesserungsvorschlag speichern.",
     "parameters": _obj({"improvement_id": I, "accept": B, "note": S}, ["improvement_id", "accept"])},
    {"name": "list_improvements", "description": "Verbesserungsvorschläge und gelernte Regeln anzeigen.",
     "parameters": _obj({"status": {**S, "enum": ["vorgeschlagen", "angenommen", "abgelehnt", "abgeschaltet"]}})},
    {"name": "switch_off_improvement", "description": "Eine angenommene Verhaltens-Regel wieder abschalten.",
     "parameters": _obj({"improvement_id": I}, ["improvement_id"])},
    {"name": "log_capability_gap", "description": "Notieren, dass ich etwas nicht konnte (fehlende Funktion), als "
                                                  "Verbesserungsidee.",
     "parameters": _obj({"request": S, "idea": S}, ["request"])},
    {"name": "system_status", "description": "Selbsttest: welche Verbindungen funktionieren."},
    {"name": "get_briefing", "description": "Morgenbrief, Abendcheck oder Wochenvorschau jetzt anzeigen.",
     "parameters": _obj({"kind": {**S, "enum": ["morgen", "abend", "woche"]}}, ["kind"])},
    {"name": "web_search", "description": "Im Internet recherchieren (Google). Für aktuelle Infos und um Fakten "
                                          "oder Korrekturen zu überprüfen. Liefert Antwort und Quellen.",
     "parameters": _obj({"query": {**S, "description": "Suchfrage, möglichst konkret"}}, ["query"])},
    {"name": "remember", "description": "Etwas dauerhaft merken: Fakten über mich, Personen, Vorlieben, Gewohnheiten, "
                                        "Korrekturen. Kurz und eindeutig formulieren.",
     "parameters": _obj({"fact": S}, ["fact"])},
    {"name": "forget", "description": "Eine gemerkte Sache löschen (ID aus der Gedächtnis-Liste).",
     "parameters": _obj({"memory_id": I}, ["memory_id"])},
    {"name": "list_memories", "description": "Alles auflisten, was du dir über mich gemerkt hast."},
    {"name": "update_memory", "description": "Eine gemerkte Sache korrigieren/aktualisieren (ID + neuer Text).",
     "parameters": _obj({"memory_id": I, "fact": S}, ["memory_id", "fact"])},
    {"name": "get_sources", "description": "Die Quellen (Titel + Link) der letzten Recherchen – nur wenn ich nach "
                                           "Quellen frage.",
     "parameters": _obj({"query": {**S, "description": "Stichwort der Recherche, leer = die letzte"}})},
    {"name": "calculate", "description": "Exakt rechnen. IMMER nutzen statt im Kopf zu rechnen (Prozent, Wurzel, "
     "Potenzen, sin/cos/log, pi). Beispiel: '(19,99*3)*0.81' oder '15% * 240' oder 'sqrt(2)^3'.",
     "parameters": _obj({"expression": S}, ["expression"])},
    {"name": "read_webpage", "description": "Eine Webseite/einen Link lesen, den ich schicke oder den du kennst "
     "(Artikel, Rezept, Produktseite, Doku). Danach zusammenfassen oder Fragen dazu beantworten.",
     "parameters": _obj({"url": S}, ["url"])},
    {"name": "search_chat_history", "description": "Im kompletten alten Chatverlauf suchen ('was hab ich dir "
     "über X erzählt?', 'wann hatten wir über Y geredet?'). Stichwörter angeben.",
     "parameters": _obj({"query": S}, ["query"])},
    {"name": "think_deeply", "description": "Schwere Aufgabe an das große KI-Modell geben (Beweise, Aufsätze, "
     "komplexe Planung, schwierige Erklärungen). Alle nötigen Infos in 'task' mitgeben.",
     "parameters": _obj({"task": S}, ["task"])},
    {"name": "deep_research", "description": "Gründliche Recherche mit mehreren Websuchen, z. B. Produktvergleich "
     "('beste Kopfhörer bis 100 €'), Pro/Contra, Hintergründe. Liefert ausgewertete Antwort + Quellen.",
     "parameters": _obj({"question": S}, ["question"])},
    {"name": "search_documents", "description": "In meinen geschickten Fotos/PDFs (Arbeitsblätter, Pläne, Briefe) "
     "suchen.", "parameters": _obj({"query": S}, ["query"])},
    {"name": "get_document", "description": "Komplettes archiviertes Dokument lesen (ID aus search_documents).",
     "parameters": _obj({"doc_id": I}, ["doc_id"])},
    {"name": "delete_document", "description": "Archiviertes Dokument löschen.",
     "parameters": _obj({"doc_id": I}, ["doc_id"])},
    {"name": "add_followup", "description": "Später von selbst nachfragen, wie etwas gelaufen ist.",
     "parameters": _obj({"question": {**S, "description": "z. B. 'Wie lief die Mathe-Arbeit?'"},
                         "date": {**S, "description": "YYYY-MM-DD"}, "time": {**S, "description": "HH:MM"}},
                        ["question", "date"])},
    {"name": "log_mood", "description": "Tagesstimmung 1–10 speichern (falls ich sie im Gespräch nenne).",
     "parameters": _obj({"score": I, "note": S}, ["score"])},
    {"name": "mood_insights", "description": "Auswertung meiner Tagesstimmung: Schnitt, Wochentage, mit/ohne "
     "Training, beste/schlechteste Tage. Daraus Muster erklären."},
    {"name": "mood_question_toggle", "description": "Abendliche Stimmungsfrage an/aus.",
     "parameters": _obj({"on": B}, ["on"])},
    {"name": "run_python", "description": "Echten Python-Code ausführen lassen (Statistik, Gleichungssysteme, "
     "Simulationen, Tabellen, Diagramme aus gegebenen Zahlen). Aufgabe genau beschreiben, inkl. aller Daten.",
     "parameters": _obj({"task": S}, ["task"])},
    {"name": "make_chart", "description": "Diagramm aus MEINEN Daten als Bild schicken.",
     "parameters": _obj({"what": {**S, "enum": ["noten", "stimmung", "training", "gewohnheiten"]},
                         "subject": {**S, "description": "bei noten optional ein Fach"}, "days": I}, ["what"])},
    {"name": "create_image", "description": "Ein neues Bild erzeugen (KI-Bild) und schicken.",
     "parameters": _obj({"prompt": {**S, "description": "genaue Bildbeschreibung, gern auf Englisch"}}, ["prompt"])},
    {"name": "set_tutor_mode", "description": "Lernmodus (sokratisch: Tipps statt Lösungen) an/aus.",
     "parameters": _obj({"on": B}, ["on"])},
    {"name": "make_flashcards", "description": "Karteikarten erstellen – aus einem Text, einem Thema oder einem "
     "archivierten Dokument (doc_id).", "parameters": _obj({"deck": {**S, "description": "z. B. 'Bio Mitose'"},
                                                             "text": S, "topic": S, "doc_id": I, "count": I}, ["deck"])},
    {"name": "next_flashcard", "description": "Nächste fällige Karteikarte holen (Frage stellen, Antwort abwarten).",
     "parameters": _obj({"deck": S})},
    {"name": "grade_flashcard", "description": "Meine Antwort auf eine Karteikarte bewerten.",
     "parameters": _obj({"card_id": I, "correct": B}, ["card_id", "correct"])},
    {"name": "list_flashcard_decks", "description": "Karteikarten-Stapel mit fälligen Karten anzeigen."},
    {"name": "create_mock_exam", "description": "Probeklausur erstellen (nutzt meine archivierten Arbeitsblätter).",
     "parameters": _obj({"subject": S, "topic": S, "minutes": I}, ["subject", "topic"])},
    {"name": "grade_mock_exam", "description": "Meine Lösungen der letzten Probeklausur korrigieren und benoten.",
     "parameters": _obj({"answers": S}, ["answers"])},
    {"name": "add_goal", "description": "Neues Ziel anlegen; erstellt einen Etappenplan.",
     "parameters": _obj({"title": S, "deadline": {**S, "description": "YYYY-MM-DD optional"}}, ["title"])},
    {"name": "goal_checkin", "description": "Fortschritt zu einem Ziel eintragen.",
     "parameters": _obj({"goal_id": I, "note": S}, ["goal_id", "note"])},
    {"name": "list_goals", "description": "Meine Ziele mit Plan und letztem Fortschritt."},
    {"name": "close_goal", "description": "Ziel erreicht/abbrechen.", "parameters": _obj({"goal_id": I}, ["goal_id"])},
    {"name": "week_review", "description": "Wochenrückblick jetzt erstellen."},
    {"name": "set_ai_model", "description": "KI-Modell für den Chat: gratis (Gemini Flash), pro (wie gratis – das starke "
     "Modell kommt automatisch bei schweren Aufgaben), claude (Claude, braucht ANTHROPIC_API_KEY + Guthaben).",
     "parameters": _obj({"model": {**S, "enum": ["gratis", "pro", "claude"]}}, ["model"])},
    {"name": "self_check_toggle", "description": "Selbstkontrolle (zweiter Prüfblick bei Fakten/Zahlen) an/aus.",
     "parameters": _obj({"on": B}, ["on"])},
    {"name": "start_call", "description": "Link für ein Live-Sprachgespräch (wie Telefonieren) schicken."},
    {"name": "create_file", "description": "Datei erstellen und in den Chat schicken: pdf, docx (Word), pptx "
     "(PowerPoint), xlsx (Excel) oder Text-/Code-Datei (txt, md, csv, html, py …).",
     "parameters": _obj({"kind": {**S, "enum": ["pdf", "docx", "pptx", "xlsx", "text"]}, "title": S,
                         "instructions": {**S, "description": "ausführlich: Inhalt, Gliederung, Umfang, Stil, Daten"}},
                        ["kind", "title", "instructions"])},
    {"name": "summarize_youtube", "description": "YouTube-Video ansehen und zusammenfassen oder Frage dazu beantworten.",
     "parameters": _obj({"url": S, "question": S}, ["url"])},
    {"name": "add_ai_routine", "description": "Wiederkehrender KI-Auftrag, den du selbst ausführst und mir das "
     "Ergebnis schickst (z. B. 'jeden Morgen 7:00: Wetter, Termine und 3 Nachrichten', 'freitags 15:00: "
     "Kinoprogramm'). Die Ergebnisse kommen automatisch in einen eigenen Chat mit dem Namen der Routine.",
     "parameters": _obj({"prompt": {**S, "description": "was genau zu tun ist"},
                         "name": {**S, "description": "kurzer Name, z. B. 'Börse am Abend' (wird Chat-Name)"},
                                             "time": {**S, "description": "HH:MM"},
                                             "weekdays": {**S, "description": "z. B. 'mo,mi,fr'; leer = täglich"}},
                                            ["prompt", "time"])},
    {"name": "list_ai_routines", "description": "Meine KI-Routinen anzeigen."},
    {"name": "delete_ai_routine", "description": "KI-Routine löschen.", "parameters": _obj({"routine_id": I},
                                                                                           ["routine_id"])},
    {"name": "start_background_task", "description": "Großen Auftrag im Hintergrund erledigen (gründlich, mehrere "
     "Schritte); Ergebnis kommt automatisch, wenn fertig.", "parameters": _obj({"task": S}, ["task"])},
    {"name": "background_tasks_status", "description": "Status meiner Hintergrund-Aufträge."},
    {"name": "watch_webpage", "description": "Webseite beobachten und melden, wenn sie sich ändert oder eine "
     "Bedingung erfüllt ist (z. B. 'Tickets verfügbar', 'Preis unter 50 €').",
     "parameters": _obj({"url": S, "condition": S, "every_minutes": I}, ["url"])},
    {"name": "list_watches", "description": "Beobachtete Webseiten anzeigen."},
    {"name": "delete_watch", "description": "Beobachtung beenden.", "parameters": _obj({"watch_id": I}, ["watch_id"])},
    {"name": "create_webpage", "description": "Eigene Webseite/Mini-App bauen und als Link schicken (Quiz, Lernseite, "
     "Rechner, Spiel, Einladung …).", "parameters": _obj({"title": S, "description": {**S, "description":
                                                          "ausführlich, was die Seite können/zeigen soll"}},
                                                         ["title", "description"])},
    {"name": "list_webpages", "description": "Meine gebauten Webseiten mit Links."},
    {"name": "create_diagram", "description": "Mindmap, Flussdiagramm, Stammbaum, Zeitstrahl o. Ä. als Bild.",
     "parameters": _obj({"description": {**S, "description": "Inhalt und Art des Diagramms, alle Begriffe"}},
                        ["description"])},
    {"name": "show_formula", "description": "Mathe-Formel(n) schön als Bild (LaTeX, eine Formel pro Zeile).",
     "parameters": _obj({"latex": S, "caption": S}, ["latex"])},
    {"name": "make_qr", "description": "QR-Code als Bild (Link, Text, WLAN 'WIFI:T:WPA;S:Name;P:Passwort;;').",
     "parameters": _obj({"content": S}, ["content"])},
    {"name": "convert_currency", "description": "Währung umrechnen (aktueller EZB-Kurs).",
     "parameters": _obj({"amount": N, "from_currency": {**S, "description": "z. B. USD"},
                         "to_currency": {**S, "description": "z. B. EUR"}}, ["amount", "from_currency", "to_currency"])},
    {"name": "find_free_time", "description": "Freie Zeitfenster finden (Kalender + Stundenplan).",
     "parameters": _obj({"start_date": {**S, "description": "YYYY-MM-DD, leer = heute"}, "days": I,
                         "min_minutes": I, "day_start": {**S, "description": "HH:MM"},
                         "day_end": {**S, "description": "HH:MM"}})},
    {"name": "draft_email", "description": "E-Mail-Entwurf über mein Gmail anlegen. Wird erst verschickt, wenn ich "
     "'senden' schreibe.", "parameters": _obj({"to": S, "subject": S, "body": S}, ["to", "subject", "body"])},
    {"name": "home_actions", "description": "Apple-Home-Aktionen auflisten (eigene Kurzbefehle für Licht, Szenen, "
     "Geräte aus der Home-App – z. B. Philips Hue)."},
    {"name": "run_home_action", "description": "Apple-Home-Aktion starten (z. B. „Lernmodus“, „Licht aus“). In der "
     "App erscheint ein Knopf, der den Kurzbefehl startet.", "parameters": _obj({"name": S}, ["name"])},
    {"name": "add_home_action", "description": "Neue Apple-Home-Aktion anlegen (Name + Name des Kurzbefehls, "
     "Standard „YPA <Name>“).", "parameters": _obj({"name": S, "shortcut": S}, ["name"])},
    {"name": "remove_home_action", "description": "Apple-Home-Aktion löschen.", "parameters": _obj({"name": S}, ["name"])},
    {"name": "schedule_home_action", "description": "Apple-Home-Aktion zu einer festen Zeit automatisch starten "
     "(z. B. jeden Tag 16:00 Lernmodus). Liefert die Schritte für die iPhone-Automation.",
     "parameters": _obj({"name": S, "time": {**S, "description": "HH:MM"},
                         "days": {**S, "enum": ["taeglich", "werktags", "wochenende"]}}, ["name", "time"])},
    {"name": "request_integration", "description": "Wunsch für eine neue Verknüpfung mit einem Dienst/Gerät, das YPA "
     "noch nicht kann (z. B. Spotify, Moodle, Saugroboter). Geht ans Entwickler-Team. Antwort enthält, welcher Weg "
     "einfacher ist und wie lange er dauert – das dem Nutzer klar sagen.",
     "parameters": _obj({"name": S, "purpose": {**S, "description": "Wofür, in einem Satz"}}, ["name"])},
    {"name": "auto_learn", "description": "Selbstständiges Dazulernen aus unseren Chats an/aus (lernt jede Nacht "
     "neue dauerhafte Fakten über mich).", "parameters": _obj({"on": B}, ["on"])},
    # --- Premium: Abo- und Fristen-Wächter, Tagesplan, Rückwärts planen ---
    {"name": "add_contract", "description": "Abo, Probe-Abo oder Vertrag im Abo- und Fristen-Wächter speichern. YPA "
     "erinnert rechtzeitig vor dem Ende der Probezeit bzw. vor Ablauf der Kündigungsfrist. Fehlende Angaben "
     "(Enddatum, Kündigungsfrist, Kosten) kurz erfragen, aber nicht erfinden.",
     "parameters": _obj({"name": {**S, "description": "z. B. 'Netflix', 'Handyvertrag', 'Fitnessstudio'"},
                         "kind": {**S, "enum": ["abo", "probe", "vertrag"],
                                  "description": "probe = kostenloser Test, der danach kostet"},
                         "end_date": {**S, "description": "YYYY-MM-DD: Ende der Probe bzw. Vertragsende/nächste "
                                                          "Verlängerung (leer bei monatlich kündbaren Abos)"},
                         "notice_days": {**I, "description": "Kündigungsfrist in Tagen (1 Monat = 30, 3 Monate = 90)"},
                         "cost": {**N, "description": "Betrag in Euro je Zeitraum"},
                         "period": {**S, "enum": ["monat", "quartal", "halbjahr", "jahr"]},
                         "note": S}, ["name", "kind"])},
    {"name": "add_deadline", "description": "Frist speichern (Rechnung zahlbar bis, Widerspruch bis, Antrag/Abgabe "
     "bis …). YPA erinnert 3 Tage vorher und am letzten Tag.",
     "parameters": _obj({"title": {**S, "description": "z. B. 'Rechnung Stadtwerke' oder 'Widerspruch Bescheid'"},
                         "due_date": {**S, "description": "YYYY-MM-DD, letzter Tag der Frist"},
                         "amount": {**N, "description": "Betrag in Euro, falls es eine Zahlung ist"},
                         "note": {**S, "description": "z. B. Absender, Aktenzeichen, Verwendungszweck"}},
                        ["title", "due_date"])},
    {"name": "list_contracts", "description": "Meine Abos, Verträge und Fristen (mit Kündigungsterminen und Kosten "
     "pro Monat) auflisten."},
    {"name": "close_contract", "description": "Abo/Vertrag/Frist als erledigt markieren (gekündigt, bezahlt) oder "
     "ganz löschen.", "parameters": _obj({"ref": {**S, "description": "ID oder Name"}, "delete": B}, ["ref"])},
    {"name": "plan_my_day", "description": "Meinen Tag planen: verteilt die offenen To-dos und Hausaufgaben in die "
     "freien Zeiten zwischen Terminen und Schule (steht auch auf „Heute“)."},
    {"name": "plan_backwards", "description": "Rückwärts planen: ein Ziel mit Datum (Prüfung, Abgabe, Umzug, "
     "Bewerbung, Reise …) in kleine Schritte bis dahin zerlegen. Denk dir sinnvolle, konkrete Schritte aus "
     "(meist 4–10, gleichmäßig verteilt, der letzte kurz vor dem Ziel, nicht in der Vergangenheit) und übergib "
     "sie mit Datum. Jeder Schritt wird ein To-do mit Erinnerung an seinem Tag.",
     "parameters": _obj({"title": {**S, "description": "das Ziel, z. B. 'Mathe-Prüfung' oder 'Umzug'"},
                         "deadline": {**S, "description": "YYYY-MM-DD"},
                         "steps": {"type": "array", "items": _obj({"text": S, "date": {**S, "description":
                                                                                         "YYYY-MM-DD"}},
                                                                  ["text", "date"])}},
                        ["title", "deadline", "steps"])},
]


WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


MAIL_SETUP = "[[setup:email]]"  # App zeigt darunter einen blauen Link zur E-Mail-Einrichtung


def mail_missing(svc) -> dict:
    """Kein Postfach verbunden: kurzer Hinweis, die App hängt den Link zur Einrichtung an."""
    svc.mail_setup_hint = True
    return {"error": "Verbinde dich erst mit deiner E-Mail.",
            "hinweis": "Sag genau das kurz: „Verbinde dich erst mit deiner E-Mail.“ Unter deiner Antwort erscheint "
                       "automatisch ein Link zur Einrichtung – keine Anleitung und keine Befehle nennen."}


class AskUser(ValueError):
    """Eingabe unklar: freundliche Rückfrage statt Programmfehler."""


def _parse_date(value: str | None, default: date, what: str = "An welchem Tag") -> date:
    """YYYY-MM-DD, TT.MM.(JJJJ), heute/morgen/übermorgen – sonst freundliche Rückfrage."""
    if not value or not str(value).strip():
        return default
    v = str(value).strip().lower()
    rel = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2}
    if v in rel:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Berlin")).date() + timedelta(days=rel[v])
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.?(\d{2,4})?", v)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        year = (int(y) + (2000 if len(y) == 2 else 0)) if y else default.year
        try:
            res = date(year, mo, d)
            if not y and default and res < default:
                res = date(year + 1, mo, d)
            return res
        except ValueError:
            pass
    raise AskUser(f"Ich habe das Datum „{value}“ nicht verstanden. {what} genau? (z. B. 12.12. oder morgen) – "
                  "frag bitte freundlich nach.")


def _parse_time(value: str | None, what: str = "Um wie viel Uhr") -> time | None:
    """HH:MM, H, H.MM, „8 Uhr“, „8:30 Uhr“ – sonst freundliche Rückfrage."""
    if value is None or not str(value).strip():
        return None
    v = str(value).strip().lower().replace("uhr", "").strip()
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?", v)
    if m and int(m.group(1)) < 24 and int(m.group(2) or 0) < 60:
        return time(int(m.group(1)), int(m.group(2) or 0))
    raise AskUser(f"Ich habe die Uhrzeit „{value}“ nicht verstanden. {what} genau? (z. B. 8:00) – "
                  "frag bitte freundlich nach.")


def grade_report(rows: list[dict]) -> dict:
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_subject[r["subject"]].append(r)
    subjects = {}
    for subj, items in sorted(by_subject.items()):
        wsum = sum(i["weight"] for i in items)
        avg = sum(i["grade"] * i["weight"] for i in items) / wsum if wsum else None
        subjects[subj] = {
            "average": round(avg, 2) if avg is not None else None,
            "grades": [{"id": i["id"], "grade": i["grade"], "weight": i["weight"], "kind": i["kind"], "date": i["date"]}
                       for i in items],
        }
    avgs = [v["average"] for v in subjects.values() if v["average"] is not None]
    return {"subjects": subjects, "overall_average": round(sum(avgs) / len(avgs), 2) if avgs else None}



def _known_args(fn, args: dict) -> dict:
    """Nur Argumente durchreichen, die das Werkzeug kennt – die KI erfindet manchmal zusätzliche (z. B. „due“)."""
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return args
    dropped = set(args) - set(params)
    if dropped:
        log.info("Unbekannte Argumente ignoriert für %s: %s", getattr(fn, "__name__", fn), sorted(dropped))
    return {k: v for k, v in args.items() if k in params}

class ToolRunner:
    def __init__(self, svc: Services):
        self.svc = svc

    @property
    def declarations(self) -> list[dict]:
        """Gastkonten sehen nur Funktionen, die ohne die Dienste des Besitzers auskommen."""
        if getattr(self.svc, "guest", False):
            from .tenants import guest_denied
            deny = guest_denied(self.svc)
            return [d for d in DECLARATIONS if d["name"] not in deny]
        return [d for d in DECLARATIONS if d["name"] not in GUEST_ONLY]

    async def calendar_names(self) -> list[str]:
        """Kalendernamen aus iCloud, 6 Stunden zwischengespeichert."""
        store = self.svc.store
        cached = store.get("icloud_calendars")
        now = self.svc.now().timestamp()
        if cached and now - cached.get("ts", 0) < 6 * 3600:
            return cached["names"]
        try:
            names = await self.svc.calendar.calendar_names()
        except Exception:  # noqa: BLE001
            log.exception("Kalenderliste nicht abrufbar")
            return cached["names"] if cached else []
        store.set("icloud_calendars", {"ts": now, "names": names})
        return names

    def _log_sources(self, name: str, args: dict, sources: list) -> None:
        """Quellen merken, damit ich sie auf Nachfrage nennen kann (letzte 15 Recherchen)."""
        q = str(args.get("query") or args.get("question") or args.get("url") or name)[:200]
        entry = {"query": q, "ts": self.svc.now().isoformat(timespec="minutes"),
                 "sources": [s for s in sources if isinstance(s, dict) and s.get("url")][:8]}
        log_ = (self.svc.store.get(SOURCES_KEY) or [])[-14:] + [entry]
        self.svc.store.set(SOURCES_KEY, log_)

    async def run(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if name in ("add_calendar_event", "update_calendar_event", "delete_calendar_event"):
            from .webapp import calendar_changed
            calendar_changed(self.svc)
        if getattr(self.svc, "guest", False):
            from .tenants import guest_denied
            if name in guest_denied(self.svc):
                from .tenants import PREMIUM_TOOLS
                if name in PREMIUM_TOOLS:
                    return {"error": "Das ist eine Premium-Funktion (Abo- und Fristen-Wächter, Tagesplan, Rückwärts "
                                     "planen). Sag freundlich, dass es sie mit Premium gibt – in der App auf „Heute“ "
                                     "oder im Profil."}
                return {"error": "Diese Funktion ist in diesem Konto (noch) nicht freigeschaltet. Freischalten geht "
                                 "in der App unter „Einrichtung“ → „Funktionen freischalten“."}
        if fn is None:
            return {"error": f"Unbekannte Funktion {name}"}
        try:
            res = await fn(**_known_args(fn, args or {}))
            if isinstance(res, dict) and res.get("sources"):
                self._log_sources(name, args or {}, res["sources"])
            from .planner import log_tool
            log_tool(self.svc, name, res)  # „YPA hat dir X Minuten gespart“ (Premium-Anzeige)
            return res
        except AskUser as e:  # unklare Eingabe: kein Programmfehler, die KI fragt nach
            return {"error": str(e), "rueckfrage": True}
        except Exception as e:  # noqa: BLE001 – Fehler an Gemini zurückgeben, damit es dir erklärt wird
            log.exception("Tool %s fehlgeschlagen", name)
            improve.log_tool_error(self.svc, name, str(e))
            return {"error": str(e)}

    # --- Kalender ---------------------------------------------------------
    async def t_get_calendar_events(self, start_date: str | None = None, days: int = 7,
                                    query: str | None = None) -> dict:
        now = self.svc.now()
        start_d = _parse_date(start_date, now.date())
        start = datetime.combine(start_d, time(0), self.svc.settings.tz)
        events = await self.svc.calendar.list_events(start, start + timedelta(days=int(days or 7)))
        if query:
            q = query.lower()
            events = [e for e in events if q in f"{e['summary']} {e.get('location') or ''}".lower()]
        out = []
        for e in events:
            item = {"id": e["uid"], "text": format_event(e), "calendar": e.get("calendar")}
            if e.get("recurring"):
                item["serie"] = True
            out.append(item)
        return {"events": out}

    async def _find_event(self, uid: str) -> dict | None:
        """Sucht den Termin (für Infos wie Titel/Datum) im Bereich -30 bis +400 Tage."""
        now = self.svc.now()
        try:
            events = await self.svc.calendar.list_events(now - timedelta(days=30), now + timedelta(days=400))
        except Exception:  # noqa: BLE001
            return None
        return next((e for e in events if e["uid"] == uid), None)

    def _drop_study_plan(self, ev: dict | None) -> int:
        if not ev:
            return 0
        tag = f"{ev['summary']} ({ev['start']:%d.%m.})"
        return self.svc.store.execute("DELETE FROM todos WHERE kind = 'lernen' AND done = 0 AND subject = ?", (tag,))

    async def t_delete_calendar_event(self, event_id: str, whole_series: bool = False) -> dict:
        ev = await self._find_event(event_id)
        if ev and ev.get("recurring") and not whole_series:
            return {"error": "Das ist ein Serientermin – löschen würde die ganze Serie entfernen. Frag mich, ob "
                             "ich wirklich die ganze Serie löschen soll (dann whole_series=true)."}
        cal = await self.svc.calendar.delete_event(event_id)
        res = {"ok": True, "deleted": format_event(ev) if ev else event_id, "calendar": cal}
        if n := self._drop_study_plan(ev):
            res["study_plan_removed"] = f"{n} Lerneinheiten gelöscht"
        return res

    async def t_update_calendar_event(self, event_id: str, title: str | None = None, date: str | None = None,
                                      start_time: str | None = None, end_time: str | None = None,
                                      all_day: bool | None = None, location: str | None = None,
                                      notes: str | None = None, calendar: str | None = None,
                                      whole_series: bool = False) -> dict:
        from .integrations.icloud_calendar import _KEEP
        ev = await self._find_event(event_id)
        if ev and ev.get("recurring") and not whole_series:
            return {"error": "Das ist ein Serientermin – eine Änderung gilt für die ganze Serie. Frag mich, ob das "
                             "so gewollt ist (dann whole_series=true)."}
        tz = self.svc.settings.tz
        changes: dict = {"summary": title}
        st, et = _parse_time(start_time), _parse_time(end_time)
        if date or st or et or all_day:
            if date:
                d = _parse_date(date, self.svc.now().date())
            elif ev:
                d = ev["start"].date()
            else:
                return {"error": "Ich kenne das alte Datum nicht – bitte das Datum mit angeben."}
            if all_day:
                changes["start"] = d
            elif st:
                changes["start"] = datetime.combine(d, st, tz)
            elif ev and not ev["all_day"]:
                changes["start"] = datetime.combine(d, ev["start"].time(), tz)  # Uhrzeit bleibt
            else:
                changes["start"] = d
            if et and isinstance(changes["start"], datetime):
                end = datetime.combine(d, et, tz)
                changes["end"] = end if end > changes["start"] else end + timedelta(days=1)
        changes["location"] = location if location is not None else _KEEP
        changes["description"] = notes if notes is not None else _KEEP
        cal = await self.svc.calendar.update_event(event_id, changes, calendar)
        res = {"ok": True, "calendar": cal, "before": format_event(ev) if ev else None}
        if "start" in changes:
            s0 = changes["start"]
            d0 = s0.date() if isinstance(s0, datetime) else s0
            res["new_date"] = d0.isoformat()
            res["weekday"] = WEEKDAYS_DE[d0.weekday()]
            res["time"] = f"{s0:%H:%M}" if isinstance(s0, datetime) else "ganztägig"
            if ev and d0 != ev["start"].date() and (n := self._drop_study_plan(ev)):
                res["study_plan_removed"] = f"{n} alte Lerneinheiten gelöscht – neuen Lernplan erstellen"
        if title:
            res["title"] = title
        return res

    async def t_add_calendar_event(self, title: str, date: str, start_time: str | None = None,
                                   end_time: str | None = None, location: str | None = None,
                                   notes: str | None = None, calendar: str | None = None,
                                   repeat: str | None = None, repeat_until: str | None = None) -> dict:
        d = _parse_date(date, self.svc.now().date())
        st, et = _parse_time(start_time), _parse_time(end_time)
        tz = self.svc.settings.tz
        if st:
            start = datetime.combine(d, st, tz)
            end = datetime.combine(d, et, tz) if et else start + timedelta(hours=1)
            if end <= start:
                end += timedelta(days=1)
        else:
            start, end = d, None
        conflicts = await self._conflicts(d, start, end) if st else []
        uid = f"{uuid.uuid4()}@assistent"
        extra = {}
        if repeat:
            from .integrations.local_calendar import FREQS
            if repeat not in FREQS:
                return {"error": "repeat muss weekly, biweekly, monthly, monthly_nth oder yearly sein"}
            extra = {"repeat": repeat, "until": _parse_date(repeat_until, d) if repeat_until else None}
        cal_name = await self.svc.calendar.add_event(title, start, end, location, notes, calendar=calendar, uid=uid,
                                                     **extra)
        res = {"ok": True, "id": uid, "calendar": cal_name, "date": d.isoformat(), "weekday": WEEKDAYS_DE[d.weekday()],
               "time": start_time or "ganztägig", "reminders": "1 Woche und 2 Tage vorher"}
        if repeat:
            from .integrations.local_calendar import REPEAT_DE
            res["repeat"] = REPEAT_DE[repeat]
        if conflicts:
            res["conflicts"] = conflicts
        return res

    async def t_calendar_screenshot(self, month: str, events: list[dict]) -> dict:
        """Termine eines Monats (aus einem Screenshot) sammeln und Serien über alle Monate erkennen."""
        from .integrations.local_calendar import IMPORT_KEY, REPEAT_DE, detect_series
        if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
            return {"error": "month bitte als YYYY-MM"}
        today = self.svc.now().date()
        clean = []
        for e in (events or [])[:150]:
            if not isinstance(e, dict) or not str(e.get("title") or "").strip():
                continue
            try:
                d = _parse_date(str(e.get("date") or ""), today)
            except Exception:  # noqa: BLE001
                continue
            try:
                st, et = _parse_time(e.get("time")), _parse_time(e.get("end_time"))
            except Exception:  # noqa: BLE001 – unlesbare Uhrzeit: ganztägig
                st = et = None
            clean.append({"title": str(e["title"]).strip()[:120], "date": d.isoformat(),
                          "time": st.strftime("%H:%M") if st else "", "end_time": et.strftime("%H:%M") if et else "",
                          "location": str(e.get("location") or "").strip()[:100]})
        st = self.svc.store.get(IMPORT_KEY) or {"months": {}}
        st["months"][month] = clean  # gleicher Monat nochmal = ersetzen
        self.svc.store.set(IMPORT_KEY, st)
        months = sorted(st["months"])
        found = detect_series([i for m in months for i in st["months"][m]], months)
        preview = []
        for n, it in enumerate(found, 1):
            dd = date.fromisoformat(it["date"])
            when = f"{WEEKDAYS_DE[dd.weekday()][:2]} {dd:%d.%m.}" + (f" {it['time']}" if it["time"] else "")
            if it.get("repeat"):
                when = f"ab {when}, {REPEAT_DE[it['repeat']]}"
            preview.append(f"{n}. {it['title']} – {when}")
        res = {"ok": True, "months_seen": months, "count": len(found), "preview": preview,
               "series": sum(1 for i in found if i.get("repeat")),
               "hint": "Zeig die Vorschau als nummerierte Liste und frag: alles eintragen (calendar_import), einzelne "
                       "Nummern weglassen oder erst noch einen Monat schicken? Serien gelten unbegrenzt."}
        if len(months) < 2:
            res["tip"] = ("Monatliche Wiederholungen sind erst mit einem zweiten Monat sicher – biete an, noch den "
                          "nächsten Monat als Screenshot zu schicken.")
        return res

    async def t_fin_buchen(self, art: str, betrag: float, text: str = "", konto: str | None = None,
                           datum: str | None = None, markt: str | None = None,
                           positionen: list[dict] | None = None) -> dict:
        from . import finanzen
        try:
            tx = finanzen.buchen(self.svc, art, betrag, text or markt or "", konto, datum, auto=True, quelle="chat")
            gelernt = finanzen.lerne(self.svc, markt or text or "", positionen, datum) if positionen else 0
        except (ValueError, LookupError) as e:
            raise AskUser(str(e).strip("'\"")) from None
        return {"ok": True, "gebucht": tx, "preise_gelernt": gelernt, "kontostand_euro": finanzen.load(self.svc)["konto"] / 100}

    async def t_fin_regel(self, art: str, betrag: float, rhythmus: str = "monat", tag: int = 1) -> dict:
        from . import finanzen
        try:
            r = finanzen.set_regel(self.svc, art, betrag, rhythmus, tag)
        except (ValueError, LookupError) as e:
            raise AskUser(str(e).strip("'\"")) from None
        return {"ok": True, "eingetragen": f"{r['name']} {r['betrag'] / 100:.2f} € {finanzen.regel_text(r)}",
                "hinweis": "Wird am Zahltag automatisch auf den Kontostand gebucht."}

    async def t_calendar_import(self, skip: list[int] | None = None, discard: bool = False) -> dict:
        from .integrations.local_calendar import IMPORT_KEY, LocalCalendar, detect_series, to_start
        st = self.svc.store.get(IMPORT_KEY) or {}
        if discard:
            self.svc.store.set(IMPORT_KEY, None)
            return {"ok": True, "discarded": True}
        months = sorted((st.get("months") or {}))
        if not months:
            return {"error": "Es sind keine Screenshot-Termine gesammelt."}
        found = detect_series([i for m in months for i in st["months"][m]], months)
        skip_set = {int(x) for x in (skip or []) if str(x).lstrip("-").isdigit()}
        tz, cal = self.svc.settings.tz, self.svc.calendar
        have = set()
        try:  # schon vorhandene Termine nicht doppelt eintragen
            a = datetime.combine(date.fromisoformat(found[0]["date"]), time(0), tz)
            for e in await cal.list_events(a, a + timedelta(days=70)):
                have.add((e["summary"].strip().lower(), e["start"].date().isoformat(),
                          "" if e["all_day"] else f"{e['start']:%H:%M}"))
        except Exception:  # noqa: BLE001
            pass
        added, dup = 0, 0
        new = []
        for n, it in enumerate(found, 1):
            if n in skip_set:
                continue
            if (it["title"].lower(), it["date"], it["time"]) in have:
                dup += 1
                continue
            start, end = to_start(it, tz)
            if isinstance(cal, LocalCalendar):
                new.append(cal.make(it["title"], start, end, it.get("location"), None, None, it.get("repeat"),
                                    None, it.get("exdates")))
            else:
                await cal.add_event(it["title"], start, end, it.get("location") or None, None,
                                    repeat=it.get("repeat"))
            added += 1
        if new:
            cal.add_many(new)
        self.svc.store.set(IMPORT_KEY, None)
        from .webapp import calendar_changed
        calendar_changed(self.svc)
        return {"ok": True, "added": added, "already_there": dup,
                "series": sum(1 for n, i in enumerate(found, 1) if i.get("repeat") and n not in skip_set)}

    async def _conflicts(self, d, start: datetime, end: datetime) -> list[str]:
        """Überschneidungen mit anderen Terminen oder der Schulzeit."""
        out = []
        try:
            day0 = datetime.combine(d, time(0), self.svc.settings.tz)
            for e in await self.svc.calendar.list_events(day0, day0 + timedelta(days=1)):
                if not e["all_day"] and e["start"] < end and e["end"] > start:
                    out.append(format_event(e) + (f" [{e['calendar']}]" if e.get("calendar") else ""))
        except Exception:  # noqa: BLE001
            log.exception("Konfliktprüfung (Kalender) fehlgeschlagen")
        try:
            lessons = await self.svc.lessons(d)
            span = school_span(lessons) if lessons else None
            if span and span[0] < end and span[1] > start:
                out.append(f"Schule ({span[0]:%H:%M}–{span[1]:%H:%M} laut Stundenplan)")
        except Exception:  # noqa: BLE001
            pass
        return out

    # --- To-dos -----------------------------------------------------------
    async def t_add_todo(self, text: str, due: str | None = None, time: str | None = None,
                         longterm: bool = False) -> dict:
        if longterm and not due:
            return {"ok": True, "id": self.svc.store.add_todo(text), "reminders": "keine (langfristig)"}
        due = due or self.svc.now().date().isoformat()
        tm = f"{_parse_time(time):%H:%M}" if time else None
        nag = reminders.initial_nag(self.svc, due, tm, due)
        tid = self.svc.store.add_todo(text, due, tm, None, None, due, nag)
        return {"ok": True, "id": tid, "due": due, "first_reminder": f"{datetime.fromisoformat(nag):%d.%m. %H:%M}",
                "then": f"alle {self.svc.settings.todo_nag_minutes} Min, bis erledigt"}

    async def t_snooze_todo(self, todo_id: int | None = None, minutes: int | None = None) -> dict:
        ids = reminders.snooze_todos(self.svc, [int(todo_id)] if todo_id else None, minutes)
        return {"ok": bool(ids), "snoozed_ids": ids,
                "minutes": int(minutes or self.svc.settings.todo_snooze_minutes)}

    # --- Erinnerungen -------------------------------------------------------
    async def t_add_reminder(self, text: str, date: str | None = None, time: str | None = None,
                             in_minutes: int | None = None, repeat: str = "none",
                             weekdays: str | None = None) -> dict:
        now = self.svc.now()
        if in_minutes:
            due = now + timedelta(minutes=int(in_minutes))
        else:
            t = _parse_time(time)
            if t is None:
                return {"error": "Bitte eine Uhrzeit (oder 'in X Minuten') angeben."}
            due = datetime.combine(_parse_date(date, now.date()), t, self.svc.settings.tz)
            if due <= now and not date and (repeat or "none") == "none":
                due += timedelta(days=1)
        days = reminders.parse_weekdays(weekdays)
        if due <= now and (repeat or "none") == "none":
            return {"error": "Der Zeitpunkt liegt in der Vergangenheit."}
        rid = reminders.add_reminder(self.svc, text, due, repeat or "none", days)
        first = self.svc.store.query("SELECT due_at FROM reminders WHERE id = ?", (rid,))[0]["due_at"]
        dt = datetime.fromisoformat(first)
        return {"ok": True, "id": rid, "first": f"{WEEKDAYS_DE[dt.weekday()]}, {dt:%d.%m.%Y %H:%M}",
                "repeat": reminders.REPEAT_DE.get(repeat or "none")}

    async def t_list_reminders(self) -> dict:
        return {"reminders": reminders.list_reminders(self.svc)}

    async def t_delete_reminder(self, reminder_id: int, forever: bool = False) -> dict:
        return reminders.delete_reminder(self.svc, reminder_id, bool(forever))

    # --- Schule -------------------------------------------------------------
    async def t_add_homework(self, subject: str, task: str, due: str | None = None) -> dict:
        return await school.add_homework(self.svc, subject, task, due)

    async def t_get_homework(self, subject: str | None = None) -> dict:
        from . import homework
        text = homework.overview(self.svc)
        if subject:
            text = "\n".join(line for line in text.splitlines() if subject.lower() in line.lower() or line.startswith("📝"))
        return {"overview": text}

    async def t_create_study_plan(self, exam_title: str, exam_date: str, topics: list[str] | None = None,
                                  sessions: int | None = None) -> dict:
        exam_date = _parse_date(exam_date, self.svc.now().date(), "Wann ist die Arbeit").isoformat()
        times = await school.study_times(self.svc, exam_date)
        return school.create_study_plan(self.svc, exam_title, exam_date, topics, int(sessions) if sessions else None,
                                        times)

    async def t_grade_needed(self, subject: str, target_average: float, weight: float = 1) -> dict:
        rows = self.svc.store.grades(subject)
        if not rows:
            return {"error": f"Für {subject} sind noch keine Noten eingetragen."}
        return school.grade_needed(rows, float(target_average), float(weight or 1))

    async def t_add_learning_items(self, set_name: str, items: list[dict]) -> dict:
        n = 0
        for it in items or []:
            q, a = str(it.get("question", "")).strip(), str(it.get("answer", "")).strip()
            if q and a:
                self.svc.store.insert("INSERT INTO learn_items(set_name, question, answer) VALUES(?, ?, ?)",
                                      (set_name.strip(), q, a))
                n += 1
        return {"ok": n > 0, "added": n, "set": set_name}

    async def t_list_learning_sets(self) -> dict:
        rows = self.svc.store.query(
            "SELECT set_name, COUNT(*) AS cards, SUM(right_count > wrong_count) AS sicher "
            "FROM learn_items GROUP BY lower(set_name) ORDER BY set_name")
        return {"sets": rows}

    async def t_quiz_next(self, set_name: str) -> dict:
        item = school.quiz_pick(self.svc, set_name)
        if not item:
            return {"error": f"Kein Abfrage-Set '{set_name}' gefunden."}
        return {"item_id": item["id"], "question": item["question"], "answer_NICHT_VERRATEN": item["answer"],
                "right": item["right_count"], "wrong": item["wrong_count"]}

    async def t_quiz_record(self, item_id: int, correct: bool) -> dict:
        col = "right_count" if correct else "wrong_count"
        from .premium import log_study
        log_study(self.svc)
        return {"ok": bool(self.svc.store.execute(f"UPDATE learn_items SET {col} = {col} + 1 WHERE id = ?",
                                                  (int(item_id),)))}

    async def t_delete_learning_set(self, set_name: str) -> dict:
        n = self.svc.store.execute("DELETE FROM learn_items WHERE lower(set_name) = lower(?)", (set_name.strip(),))
        return {"ok": n > 0, "deleted_cards": n}

    async def t_list_todos(self) -> dict:
        return {"todos": self.svc.store.open_todos()}

    async def t_complete_todo(self, todo_id: int) -> dict:
        return {"ok": self.svc.store.complete_todo(int(todo_id))}

    # --- Eigene Verknüpfungen (Apple Home, Wünsche) -----------------------------
    def _root(self):
        from . import tenants
        return tenants._ROOT if getattr(self.svc, "guest", False) else self.svc

    def _home_ok(self) -> dict | None:
        if links.home_level(self._root(), self.svc):
            return None
        return {"error": "Apple Home ist in diesem Konto noch nicht freigeschaltet (gibt es mit Premium). Sag das "
                         "freundlich – keine Anleitung."}

    async def t_home_actions(self) -> dict:
        return self._home_ok() or {"aktionen": links.home_actions(self.svc),
                                   "hinweis": "Neue Aktionen: Einrichtung → Meine Verknüpfungen → Apple Home."}

    async def t_run_home_action(self, name: str) -> dict:
        if err := self._home_ok():
            return err
        a = links.find_action(self.svc, name)
        if not a:
            names = [x["name"] for x in links.home_actions(self.svc)]
            return {"error": f"Die Apple-Home-Aktion „{name}“ gibt es noch nicht.", "vorhanden": names,
                    "hinweis": "Biete an, sie anzulegen (add_home_action)."}
        runs = getattr(self.svc, "home_runs", None)
        if runs is None:
            runs = self.svc.home_runs = []
        if a not in runs:
            runs.append(a)
        return {"ok": True, "aktion": a["name"], "hinweis": "Unter deiner Antwort erscheint ein Knopf „▶ "
                f"{a['name']}“ – sag kurz, dass ein Tipp darauf die Aktion startet. Keine Links nennen."}

    async def t_add_home_action(self, name: str, shortcut: str | None = None) -> dict:
        if err := self._home_ok():
            return err
        if links.home_level(self._root(), self.svc) == "licht" and not links.is_light(name, shortcut):
            return {"error": links.LIGHT_ONLY, "hinweis": "Sag das freundlich und nenne Privat-Pro (10 €/Monat)."}
        return links.add_home_action(self.svc, name, shortcut)

    async def t_remove_home_action(self, name: str) -> dict:
        return self._home_ok() or links.remove_home_action(self.svc, name)

    async def t_schedule_home_action(self, name: str, time: str, days: str | None = None) -> dict:
        if err := self._home_ok():
            return err
        if links.home_level(self._root(), self.svc) == "licht":
            return {"error": links.LIGHT_ONLY, "hinweis": "Sag das freundlich und nenne Privat-Pro (10 €/Monat)."}
        return links.schedule_home_action(self.svc, name, time, days or "taeglich")

    async def t_request_integration(self, name: str, purpose: str | None = None) -> dict:
        return links.wish(self._root(), self.svc, name, purpose or "")

    # --- Gmail ------------------------------------------------------------
    async def t_get_emails(self, query: str | None = None, limit: int = 8) -> dict:
        if not self.svc.gmail.configured:
            return mail_missing(self.svc)
        limit = min(int(limit or 8), 20)
        mails = await (self.svc.gmail.search(query, limit) if query else self.svc.gmail.unread(limit))
        return {"emails": mails}

    async def t_read_email(self, uid: str) -> dict:
        if not self.svc.gmail.configured:
            return mail_missing(self.svc)
        mail = await self.svc.gmail.read(str(uid))
        return {"email": mail} if mail else {"error": "Mail nicht gefunden"}

    # --- Verbindungen -----------------------------------------------------
    async def t_find_connections(self, destination: str, origin: str | None = None, date: str | None = None,
                                 time: str | None = None, arrive_by: bool = False) -> dict:
        origin = origin or self.svc.settings.home_stop
        if not origin:
            return {"error": "Bitte Start-Haltestelle nennen (oder HOME_STOP einrichten)."}
        now = self.svc.now()
        when = None
        if date or time:
            d = _parse_date(date, now.date())
            t = _parse_time(time) or now.time().replace(second=0, microsecond=0)
            when = datetime.combine(d, t, self.svc.settings.tz)
        journeys = await self.svc.transit.journeys(origin, destination, when, bool(arrive_by))
        return {"connections": format_journeys(journeys)}

    async def t_plan_departure(self, destination: str, arrival_time: str, date: str | None = None,
                               origin: str | None = None, title: str | None = None) -> dict:
        d = _parse_date(date, self.svc.now().date())
        t = _parse_time(arrival_time, "Um wie viel Uhr musst du dort sein")
        if t is None:
            raise AskUser("Es fehlt die Ankunftszeit – frag freundlich, um wie viel Uhr ich dort sein muss.")
        arrival = datetime.combine(d, t, self.svc.settings.tz)
        return await routines.plan_departure(self.svc, destination, arrival, origin, title)

    # --- Wetter & Countdowns -------------------------------------------------
    async def t_send_image(self, query: str) -> dict:
        if not hasattr(self.svc.wa, "send_photo"):
            return {"error": "Bilder schicken geht nur über Telegram."}
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "assistent/1.0"}) as c:
            for lang in ("de", "en"):
                r = await c.get(f"https://{lang}.wikipedia.org/w/api.php", params={
                    "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 1,
                    "prop": "pageimages|info", "piprop": "original", "inprop": "url"})
                pages = list((r.json().get("query") or {}).get("pages", {}).values())
                if pages and pages[0].get("original", {}).get("source"):
                    p = pages[0]
                    ok = await self.svc.wa.send_photo(p["original"]["source"], f"{p['title']} (Wikipedia)")
                    return {"ok": ok, "sent": p["title"], "hinweis": "Bild ist schon im Chat – nicht nochmal "
                                                                     "beschreiben, nur kurz kommentieren."}
        return {"error": f"Kein Bild zu '{query}' gefunden."}

    async def t_set_home_location(self, city: str, stop: str | None = None) -> dict:
        if not getattr(self.svc, "guest", False):
            return {"error": "Beim Besitzer steht der Heimatort in der Server-Einrichtung (HOME_CITY)."}
        loc = await self.svc.weather.locate(city)
        f = self.svc.store.get("features") or {}
        f["wetter"] = {"since": self.svc.now().isoformat(timespec="minutes"), "city": loc.get("name") or city,
                       "stop": (stop or "").strip()[:120]}
        self.svc.store.set("features", f)
        self.svc.weather.city = f["wetter"]["city"]
        for k, v in (("home_city", f["wetter"]["city"]), ("home_stop", f["wetter"]["stop"])):
            object.__setattr__(self.svc.settings, k, v)
        return {"ok": True, "city": f["wetter"]["city"], "stop": f["wetter"]["stop"],
                "hinweis": "Gespeichert – Wetter und Bahnverbindungen gehen jetzt ab dort."}

    async def t_get_weather(self, city: str | None = None, days: int = 3) -> dict:
        if not city and not self.svc.weather.configured:
            return {"error": "Kein Heimatort eingerichtet (HOME_CITY) – nenn mir eine Stadt."}
        place, fc = await self.svc.weather.forecast(city, int(days or 3))
        labels = ["Heute", "Morgen"]
        return {"place": place, "forecast": [
            wx.format_day(d, labels[i] if i < 2 else f"{WEEKDAYS_DE[d['date'].weekday()]} {d['date']:%d.%m.}")
            for i, d in enumerate(fc)]}

    async def t_add_countdown(self, title: str, date: str) -> dict:
        cid = self.svc.store.insert("INSERT INTO countdowns(title, date) VALUES(?, ?)",
                                    (title, _parse_date(date, self.svc.now().date()).isoformat()))
        days = (_parse_date(date, self.svc.now().date()) - self.svc.now().date()).days
        return {"ok": True, "id": cid, "days_left": days}

    async def t_list_countdowns(self) -> dict:
        return {"countdowns": self.svc.store.query("SELECT id, title, date FROM countdowns ORDER BY date"),
                "overview": await routines.countdown_lines(self.svc, self.svc.now().date())}

    async def t_delete_countdown(self, countdown_id: int) -> dict:
        return {"ok": bool(self.svc.store.execute("DELETE FROM countdowns WHERE id = ?", (int(countdown_id),)))}

    # --- Wecker -------------------------------------------------------------
    def _alarm_day(self, date_str: str | None, hhmm: str | None = None):
        now = self.svc.now()
        if date_str:
            return _parse_date(date_str, now.date())
        if hhmm and _parse_time(hhmm) > now.time() and now.hour < 4:
            return now.date()  # nach Mitternacht: „um 7“ meint heute früh
        return now.date() + timedelta(days=1)

    async def t_plan_wakeup(self, destination: str, arrival_time: str, date: str | None = None,
                            origin: str | None = None, prep_minutes: int | None = None,
                            travel_minutes: int | None = None, title: str | None = None) -> dict:
        d = self._alarm_day(date)
        t = _parse_time(arrival_time, "Um wie viel Uhr musst du dort sein")
        if t is None:
            raise AskUser("Es fehlt die Ankunftszeit – frag freundlich, um wie viel Uhr ich dort sein muss.")
        arrival = datetime.combine(d, t, self.svc.settings.tz)
        return await alarm.plan_wakeup(self.svc, destination, arrival, origin, prep_minutes, travel_minutes, title)

    async def t_set_alarm(self, time: str, date: str | None = None, reason: str | None = None) -> dict:
        hhmm = f"{_parse_time(time):%H:%M}"
        d = self._alarm_day(date, hhmm)
        alarm.set_alarm(self.svc, d, hhmm, reason)
        return {"ok": True, "day": f"{WEEKDAYS_DE[d.weekday()]}, {d:%d.%m.}", "time": hhmm, **alarm.sync_hint(self.svc)}

    async def t_alarm_off(self, date: str | None = None) -> dict:
        d = self._alarm_day(date)
        alarm.alarm_off(self.svc, d)
        return {"ok": True, "day": f"{WEEKDAYS_DE[d.weekday()]}, {d:%d.%m.}", "alarm": "aus", **alarm.sync_hint(self.svc)}

    async def t_set_screen_limit(self, app: str, daily_limit_minutes: int | None = None,
                                 nudge_after_minutes: int | None = None) -> dict:
        cfg = screentime.set_limit(self.svc, app, daily_limit_minutes, nudge_after_minutes)
        res = {"ok": True, "app": cfg["name"], "tageslimit_min": cfg["limit"], "stups_nach_min": cfg["nudge"]}
        if not self.svc.store.get("shortcut_seen:screen"):
            res["hinweis"] = ("Noch keine Meldung vom iPhone: Die Automationen 'App wird geöffnet/geschlossen' "
                              "müssen eingerichtet sein (App → Einrichtung → Bildschirmzeit).")
        return res

    async def t_remove_screen_limit(self, app: str) -> dict:
        return {"ok": screentime.remove_limit(self.svc, app), "app": app}

    async def t_get_screen_time(self, app: str | None = None) -> dict:
        apps = screentime.overview(self.svc)
        if app:
            apps = [a for a in apps if a["app"].lower() == app.strip().lower()] or apps
        return {"apps": apps,
                "hinweis": "Gezählt wird nur, was die iPhone-Automationen melden (nicht Apples Bildschirmzeit)."}

    async def t_list_alarms(self, days: int = 7) -> dict:
        return {"alarms": await alarm.overview(self.svc, int(days or 7)), "settings": alarm.prefs(self.svc)}

    async def t_set_alarm_preferences(self, prep_minutes: int | None = None, school_auto: bool | None = None,
                                      school_time: str | None = None, school_shift: bool | None = None) -> dict:
        if school_time:
            st = None if school_time.strip().lower() in ("aus", "off", "") else school_time.strip().replace(".", ":")
            if st:
                h, m = (st.split(":") + ["0"])[:2]
                st = f"{int(h):02d}:{int(m):02d}"
            await alarm.set_school_time(self.svc, st, True if school_shift is None else bool(school_shift))
            self.svc.store.set(alarm.FROZEN, {})
        p = alarm.prefs(self.svc)
        if prep_minutes:
            p["prep_min"] = max(5, min(240, int(prep_minutes)))
            p["prep_asked"] = True
            self.svc.store.set(alarm.FROZEN, {})  # nächsten Schulwecker mit der neuen Zeit planen
        if school_auto is not None:
            p["school_auto"] = bool(school_auto)
        self.svc.store.set(alarm.PREF_KEY, p)
        res = {"ok": True, "settings": p}
        if p["school_auto"]:
            nxt = await alarm.alarm_for(self.svc, self.svc.now().date() + timedelta(days=1))
            res["morgen"] = nxt["time"] if nxt else "kein Schulwecker (keine Schule oder Untis fehlt)"
        return res

    # --- Licht ------------------------------------------------------------
    async def t_light_scene(self, scene: str, device: str | None = None) -> dict:
        return await lights.apply_scene(self.svc, scene, device)

    async def t_set_wake_light(self, enabled: bool, mode: str | None = None, time: str | None = None,
                               offset_minutes: int | None = None, duration_minutes: int | None = None,
                               days: str | None = None, device: str | None = None) -> dict:
        cfg = lights.wake_config(self.svc)
        cfg["enabled"] = bool(enabled)
        if mode:
            cfg["mode"] = mode
        if time:
            cfg["time"] = f"{_parse_time(time):%H:%M}"
            if not mode:
                cfg["mode"] = "fixed"
        if offset_minutes:
            cfg["offset"] = int(offset_minutes)
        if duration_minutes:
            cfg["duration"] = max(5, min(60, int(duration_minutes)))
        if days:
            cfg["days"] = reminders.parse_weekdays(days) or cfg["days"]
        if device is not None:
            cfg["device"] = device or None
        self.svc.store.set(lights.WAKE_KEY, cfg)
        res = {"ok": True, "config": cfg}
        if not self.svc.govee.configured:
            res["hinweis"] = "Govee ist noch nicht eingerichtet – das Wecklicht startet, sobald GOVEE_API_KEY da ist."
        nxt = await lights.wake_time(self.svc, self.svc.now().date() + timedelta(days=1))
        if nxt:
            res["next_wake_tomorrow"] = f"{nxt:%H:%M}"
        return res

    async def t_start_focus_timer(self, minutes: int = 25, pause: int = 5, rounds: int = 4,
                                  lights: bool = True) -> dict:
        from . import lights as lights_mod
        return await lights_mod.start_pomodoro(self.svc, minutes or 25, pause or 5, rounds or 4,
                                               lights and self.svc.govee.configured)

    async def t_stop_focus_timer(self, reason: str | None = None) -> dict:
        return lights.stop_pomodoro(self.svc)

    async def t_list_lights(self) -> dict:
        if not self.svc.govee.configured:
            return {"error": "Govee ist noch nicht eingerichtet (GOVEE_API_KEY)"}
        return {"lights": [d.get("deviceName") for d in await self.svc.govee.devices(refresh=True)]}

    async def t_control_lights(self, device: str | None = None, power: bool | None = None,
                               brightness: int | None = None, color: str | None = None) -> dict:
        if not self.svc.govee.configured:
            return {"error": "Govee ist noch nicht eingerichtet (GOVEE_API_KEY)"}
        if (color or brightness) and power is None:
            power = True
        names = await self.svc.govee.control(device, power, brightness, color)
        return {"ok": True, "lights": names}

    # --- Stundenplan ------------------------------------------------------
    async def t_get_timetable(self, date: str | None = None, days: int = 1) -> dict:
        start = _parse_date(date, self.svc.now().date())
        out = {}
        for i in range(max(1, min(int(days or 1), 7))):
            d = start + timedelta(days=i)
            lessons = await self.svc.lessons(d, use_cache=False)
            if lessons is None:
                if not self.svc.untis.configured:
                    return {"error": "Untis ist noch nicht eingerichtet (./deploy/einrichten.sh untis)"}
                err = self.svc.untis_error
                hint = ("Login abgelehnt: vermutlich wurde das Untis-Passwort geändert. Der Nutzer muss "
                        "'./deploy/einrichten.sh untis' auf dem Server erneut ausführen und das neue Passwort eingeben."
                        if re.search(r"bad credentials|-8504|authenti|passw", err, re.I) else
                        "Untis ist eingerichtet, aber gerade nicht erreichbar.")
                return {"error": f"{hint} (Fehler: {err})"}
            out[d.isoformat()] = format_day(lessons)
        return {"timetable": out}

    # --- Noten ------------------------------------------------------------
    async def t_get_grades(self, subject: str | None = None) -> dict:
        return grade_report(self.svc.store.grades(subject))

    async def t_add_grade(self, subject: str, grade: float, weight: float = 1, kind: str | None = None,
                          date: str | None = None) -> dict:
        g = float(grade)
        if not 1 <= g <= 6:
            return {"error": "Note muss zwischen 1 und 6 liegen"}
        gid = self.svc.store.add_grade(subject, g, float(weight or 1), kind, date or self.svc.now().date().isoformat())
        report = grade_report(self.svc.store.grades(subject))
        return {"ok": True, "id": gid, "new_average": report["subjects"].get(subject.strip(), {}).get("average")}

    async def t_delete_grade(self, grade_id: int) -> dict:
        return {"ok": self.svc.store.delete_grade(int(grade_id))}

    # --- Sonstiges --------------------------------------------------------
    async def t_kitchen_settings(self, on: bool | None = None, days: str | None = None, first_ask: str | None = None,
                                 evening: str | None = None, nag_minutes: int | None = None) -> dict:
        return kitchen.configure(self.svc, on, reminders.parse_weekdays(days) if days else None, first_ask, evening,
                                 nag_minutes)

    async def t_kitchen_duty_answer(self, done: bool) -> dict:
        return {"reply": kitchen.answer(self.svc, self.svc.now(), bool(done))}

    async def t_get_news(self) -> dict:
        return {"headlines": await news.headlines()}

    async def t_web_search(self, query: str) -> dict:
        if self.svc.llm is None:
            return {"error": "Websuche nicht verfügbar"}
        return await self.svc.llm.search(query)

    async def t_remember(self, fact: str) -> dict:
        return {"ok": True, "id": self.svc.store.add_memory(fact)}

    async def t_forget(self, memory_id: int) -> dict:
        return {"ok": self.svc.store.delete_memory(int(memory_id))}

    async def t_update_memory(self, memory_id: int, fact: str) -> dict:
        return {"ok": self.svc.store.update_memory(int(memory_id), fact)}

    async def t_get_sources(self, query: str | None = None) -> dict:
        log_ = self.svc.store.get(SOURCES_KEY) or []
        if not log_:
            return {"sources": [], "hinweis": "Zu den letzten Antworten habe ich keine Recherche gemacht."}
        if query:
            q = query.lower()
            hits = [e for e in log_ if q in e["query"].lower()]
            if hits:
                return {"recherchen": hits[-3:]}
        return {"recherchen": log_[-2:]}

    async def t_list_memories(self) -> dict:
        return {"memories": self.svc.store.memories()}

    async def t_calculate(self, expression: str) -> dict:
        try:
            return {"expression": expression, "result": brain.calc(expression)}
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError) as e:
            return {"error": f"Kann ich nicht rechnen: {e}"}

    async def t_read_webpage(self, url: str) -> dict:
        res = await brain.read_url(url)
        if isinstance(res, dict) and not res.get("error") and "sources" not in res:
            res["sources"] = [{"title": res.get("title") or url, "url": url}]
        return res

    async def t_search_chat_history(self, query: str) -> dict:
        found = brain.search_history(self.svc, query)
        return {"treffer": found} if found else {"treffer": [], "hinweis": "Nichts dazu im Chatverlauf gefunden."}

    async def t_think_deeply(self, task: str) -> dict:
        return {"ergebnis": await self.svc.llm.deep(task)}

    async def t_deep_research(self, question: str) -> dict:
        return await smart.research(self.svc, question)

    async def t_search_documents(self, query: str) -> dict:
        found = smart.search_documents(self.svc, query)
        return {"treffer": found} if found else {"treffer": [], "hinweis": "Kein passendes Dokument gefunden."}

    async def t_get_document(self, doc_id: int) -> dict:
        d = smart.get_document(self.svc, doc_id)
        return d or {"error": "Dokument nicht gefunden"}

    async def t_delete_document(self, doc_id: int) -> dict:
        smart.ensure(self.svc)
        return {"ok": bool(self.svc.store.execute("DELETE FROM documents WHERE id = ?", (int(doc_id),)))}

    async def t_add_followup(self, question: str, date: str, time: str | None = None) -> dict:
        now = self.svc.now()
        t = _parse_time(time) or datetime.strptime("18:30", "%H:%M").time()
        due = datetime.combine(_parse_date(date, now.date()), t, self.svc.settings.tz)
        if due <= now:
            due = now + timedelta(hours=2)
        smart.add_followup(self.svc, question, due)
        return {"ok": True, "wann": f"{due:%d.%m. %H:%M}"}

    async def t_log_mood(self, score: int, note: str | None = None) -> dict:
        res = smart.log_mood(self.svc, score, note)
        warn = coach.mood_warning(self.svc)
        if warn:
            res["fuersorge"] = warn + " (Diesen Gedanken behutsam in deine Antwort einbauen.)"
        return res

    async def t_mood_insights(self) -> dict:
        return smart.mood_insights(self.svc)

    async def t_mood_question_toggle(self, on: bool) -> dict:
        self.svc.store.set("mood_on", bool(on))
        return {"ok": True, "stimmungsfrage": bool(on)}

    async def _photo(self, data: bytes, caption: str) -> bool:
        if hasattr(self.svc.wa, "send_photo_bytes"):
            return await self.svc.wa.send_photo_bytes(data, caption)
        return False

    async def t_run_python(self, task: str) -> dict:
        res = await self.svc.llm.run_code(task + "\n\nRechne mit Python. Bei Diagrammen matplotlib verwenden.")
        sent = 0
        for img in res["images"][:3]:
            sent += await self._photo(img, "📈 Ergebnis")
        return {"ergebnis": res["text"][:4000], "ausgabe": [o[:2000] for o in res["output"]],
                "bilder_geschickt": sent}

    async def t_make_chart(self, what: str, subject: str | None = None, days: int | None = None) -> dict:
        png = coach.chart_png(self.svc, what, subject, int(days or 60))
        if png is None:
            return {"error": f"Noch keine Daten für '{what}' vorhanden."}
        ok = await self._photo(png, f"📈 {what.capitalize()}" + (f" – {subject}" if subject else ""))
        return {"ok": ok, "hinweis": "Diagramm ist im Chat – kurz kommentieren, was man sieht."}

    async def t_create_image(self, prompt: str) -> dict:
        try:
            img, text = await self.svc.llm.make_image(prompt)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Bild-Erstellung gerade nicht möglich ({e}). Das Bildmodell hat evtl. kein "
                             "Gratis-Kontingent."}
        if not img:
            return {"error": "Kein Bild erhalten." + (f" Modell sagt: {text}" if text else "")}
        ok = await self._photo(img, "🎨")
        return {"ok": ok, "hinweis": "Bild ist im Chat – nur kurz kommentieren."}

    async def t_set_tutor_mode(self, on: bool) -> dict:
        self.svc.store.set("tutor_mode", bool(on))
        return {"ok": True, "lernmodus": bool(on)}

    async def t_make_flashcards(self, deck: str, text: str | None = None, topic: str | None = None,
                                doc_id: int | None = None, count: int | None = None) -> dict:
        material = text or ""
        if doc_id:
            material += "\n" + ((smart.get_document(self.svc, doc_id) or {}).get("text") or "")
        if topic and not material.strip():
            docs = smart.search_documents(self.svc, topic)
            material = "\n\n".join((smart.get_document(self.svc, d["id"]) or {}).get("text", "") for d in docs[:3])
            material = material or f"Thema: {topic} (Schulstoff, Lehrplan)"
        if not material.strip():
            return {"error": "Gib mir Text, ein Thema oder ein Dokument."}
        return await coach.make_flashcards(self.svc, deck, material, int(count or 12))

    async def t_next_flashcard(self, deck: str | None = None) -> dict:
        return coach.next_card(self.svc, deck)

    async def t_grade_flashcard(self, card_id: int, correct: bool) -> dict:
        return coach.grade_card(self.svc, card_id, bool(correct))

    async def t_list_flashcard_decks(self) -> dict:
        return {"stapel": coach.decks(self.svc)}

    async def t_create_mock_exam(self, subject: str, topic: str, minutes: int | None = None) -> dict:
        return await coach.create_mock_exam(self.svc, subject, topic, int(minutes or 45))

    async def t_grade_mock_exam(self, answers: str) -> dict:
        return await coach.grade_mock_exam(self.svc, answers)

    async def t_add_goal(self, title: str, deadline: str | None = None) -> dict:
        return await coach.add_goal(self.svc, title, deadline)

    async def t_goal_checkin(self, goal_id: int, note: str) -> dict:
        return coach.goal_checkin(self.svc, goal_id, note)

    async def t_list_goals(self) -> dict:
        return {"ziele": coach.list_goals(self.svc)}

    async def t_close_goal(self, goal_id: int) -> dict:
        return coach.close_goal(self.svc, goal_id)

    async def t_week_review(self) -> dict:
        return {"rueckblick": await coach.week_review(self.svc)}

    async def t_set_ai_model(self, model: str) -> dict:
        if model == "claude" and not self.svc.settings.anthropic_api_key:
            return {"error": "Für Claude fehlt der Schlüssel. Auf dem Server: ./deploy/einrichten.sh claude "
                             "(braucht Guthaben auf platform.claude.com)."}
        self.svc.store.set("ai_model", model)
        names = {"gratis": "Gemini Flash (gratis)", "pro": "Gemini Flash – das starke Modell wird automatisch "
                 "für schwere Aufgaben genutzt", "claude": f"Claude ({self.svc.settings.claude_model}) – kostet Guthaben, "
                 "bei Problemen automatisch Gemini"}
        return {"ok": True, "modell": names.get(model, model)}

    async def t_self_check_toggle(self, on: bool) -> dict:
        self.svc.store.set("self_check", bool(on))
        return {"ok": True, "selbstkontrolle": bool(on)}

    async def t_start_call(self) -> dict:
        s = self.svc.settings
        if not s.focus_token:
            return {"error": "Für Anrufe fehlt FOCUS_TOKEN (wird mit einrichten.sh angelegt)."}
        return {"link": f"{s.base_url}/anruf?token={s.focus_token}",
                "hinweis": "Link schicken: im Safari öffnen, Mikrofon erlauben, auf den Knopf tippen. Nicht teilen!"}

    async def _doc(self, data: bytes, filename: str, mime: str, caption: str = "") -> bool:
        if hasattr(self.svc.wa, "send_document"):
            return await self.svc.wa.send_document(data, filename, mime, caption)
        return False

    async def t_create_file(self, kind: str, title: str, instructions: str) -> dict:
        kind = kind if kind in ("pdf", "docx", "pptx", "xlsx", "text") else "text"
        mems = "\n".join(f"- {m['text']}" for m in self.svc.store.memories()[-40:])
        raw = await self.svc.llm.json_task(
            f"Erstelle den INHALT für eine Datei ({kind}) – vollständig, fachlich korrekt, gut gegliedert, auf "
            f"Deutsch (außer anders gewünscht). Titel: {title}. Gib NUR JSON in genau diesem Format zurück: "
            f"{files.spec_for(kind)}", f"Anweisung: {instructions}\n\nWas du über mich weißt:\n{mems}", strong=True)
        spec = files.parse_json(raw)
        if not isinstance(spec, dict) or not spec:
            return {"error": "Inhalt konnte nicht erzeugt werden – bitte nochmal."}
        data, name, mime = files.render(kind, spec, title)
        ok = await self._doc(data, name, mime, f"📎 {title}")
        return {"ok": ok, "datei": name, "groesse_kb": len(data) // 1024,
                "hinweis": "Datei ist im Chat – kurz sagen, was drin ist, nicht den Inhalt wiederholen."}

    async def t_summarize_youtube(self, url: str, question: str | None = None) -> dict:
        return {"antwort": await agent.youtube(self.svc, url, question)}

    async def t_add_ai_routine(self, prompt: str, time: str, weekdays: str | None = None,
                               name: str | None = None) -> dict:
        return agent.add_routine(self.svc, prompt, time, reminders.parse_weekdays(weekdays) if weekdays else None,
                                 name)

    async def t_list_ai_routines(self) -> dict:
        return {"routinen": agent.list_routines(self.svc)}

    async def t_delete_ai_routine(self, routine_id: int) -> dict:
        return agent.delete_routine(self.svc, routine_id)

    async def t_start_background_task(self, task: str) -> dict:
        return agent.start_background(self.svc, task)

    async def t_background_tasks_status(self) -> dict:
        return {"auftraege": agent.background_status(self.svc)}

    async def t_watch_webpage(self, url: str, condition: str | None = None, every_minutes: int | None = None) -> dict:
        try:
            page = await brain.read_url(url)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Seite nicht erreichbar: {e}"}
        res = agent.add_watch(self.svc, page.get("url", url), condition, int(every_minutes or 60))
        res["seitentitel"] = page.get("title")
        return res

    async def t_list_watches(self) -> dict:
        return {"beobachtungen": agent.list_watches(self.svc)}

    async def t_delete_watch(self, watch_id: int) -> dict:
        return agent.delete_watch(self.svc, watch_id)

    async def t_create_webpage(self, title: str, description: str) -> dict:
        return await agent.create_page(self.svc, title, description)

    async def t_list_webpages(self) -> dict:
        return {"seiten": agent.list_pages(self.svc)}

    async def t_create_diagram(self, description: str) -> dict:
        try:
            png = await agent.make_diagram(self.svc, description)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Diagramm fehlgeschlagen: {e}"}
        ok = await self._photo(png, "🧠 Diagramm")
        return {"ok": ok, "hinweis": "Diagramm ist im Chat – nur kurz kommentieren."}

    async def t_show_formula(self, latex: str, caption: str | None = None) -> dict:
        try:
            png = agent.formula_png(latex)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Formel nicht darstellbar: {e}"}
        return {"ok": await self._photo(png, caption or "")}

    async def t_make_qr(self, content: str) -> dict:
        return {"ok": await self._photo(agent.qr_png(content), "📱 QR-Code")}

    async def t_convert_currency(self, amount: float, from_currency: str, to_currency: str) -> dict:
        return await agent.convert_currency(float(amount), from_currency, to_currency)

    async def t_find_free_time(self, start_date: str | None = None, days: int | None = None,
                               min_minutes: int | None = None, day_start: str | None = None,
                               day_end: str | None = None) -> dict:
        now = self.svc.now()
        slots = await agent.free_slots(self.svc, _parse_date(start_date, now.date()), int(days or 7),
                                       int(min_minutes or 60), day_start or "08:00", day_end or "21:00")
        return {"freie_zeiten": slots[:25]}

    async def t_draft_email(self, to: str, subject: str, body: str) -> dict:
        return agent.draft_email(self.svc, to, subject, body)

    # --- Premium: Abo- und Fristen-Wächter, Tagesplan, Rückwärts planen ---------
    async def t_add_contract(self, name: str, kind: str, end_date: str | None = None, notice_days: int | None = None,
                             cost: float | None = None, period: str | None = None, note: str | None = None) -> dict:
        from . import planner
        try:
            v = planner.add_item(self.svc, kind, name, end_date, notice_days, cost, period or ("monat" if cost else None),
                                 note)
        except ValueError as e:
            raise AskUser(str(e)) from None
        return {"ok": True, "gespeichert": v, "hinweis": "Erinnerung kommt automatisch rechtzeitig vorher."
                if v["handeln_bis"] else "Ohne Enddatum: steht in der Übersicht, aber ohne Kündigungs-Erinnerung."}

    async def t_add_deadline(self, title: str, due_date: str, amount: float | None = None,
                             note: str | None = None) -> dict:
        from . import planner
        try:
            v = planner.add_item(self.svc, "frist", title, due_date, 0, amount, None, note)
        except ValueError as e:
            raise AskUser(str(e)) from None
        return {"ok": True, "gespeichert": v, "erinnerung": "3 Tage vorher und am letzten Tag"}

    async def t_list_contracts(self) -> dict:
        from . import planner
        s = planner.summary(self.svc)
        return {"eintraege": s["liste"], "kosten_pro_monat_euro": s["pro_monat"]}

    async def t_close_contract(self, ref: str, delete: bool = False) -> dict:
        from . import planner
        it = planner.find_item(self.svc, ref)
        if not it:
            raise AskUser(f"Ich finde „{ref}“ nicht in deinen Abos und Fristen.")
        ok = planner.delete_item(self.svc, it["id"]) if delete else planner.set_done(self.svc, it["id"])
        return {"ok": ok, "name": it["name"], "aktion": "gelöscht" if delete else "als erledigt markiert"}

    async def t_plan_my_day(self) -> dict:
        from . import planner
        from .webapp import today_data
        now = self.svc.now()
        d = await today_data(self.svc)
        plan = planner.build_plan(d["days"][0], self.svc.store.open_todos(), now)
        return {"plan": planner.plan_text(plan), "bloecke": plan["bloecke"],
                "passt_nicht_mehr": plan["spaeter"]}

    async def t_plan_backwards(self, title: str, deadline: str, steps: list | None = None) -> dict:
        from . import planner
        try:
            return planner.plan_backwards(self.svc, title, deadline, steps or [])
        except ValueError as e:
            raise AskUser(str(e)) from None

    async def t_auto_learn(self, on: bool) -> dict:
        self.svc.store.set("auto_learn", bool(on))
        return {"ok": True, "auto_learn": bool(on)}

    async def t_market_status(self) -> dict:
        return {"status": market.status(self.svc.now())}

    # --- Börse ----------------------------------------------------------------
    async def t_get_stock_quote(self, stock: str) -> dict:
        sym = await self.svc.stocks.resolve(stock)
        q = await self.svc.stocks.quote(sym)
        return {**q, "text": format_quote(q)}

    async def t_add_watch(self, stock: str, above: float | None = None, below: float | None = None) -> dict:
        sym = await self.svc.stocks.resolve(stock)
        q = await self.svc.stocks.quote(sym)
        store = self.svc.store
        if store.query("SELECT 1 FROM watchlist WHERE symbol = ?", (sym,)):
            store.execute("UPDATE watchlist SET above = COALESCE(?, above), below = COALESCE(?, below) "
                          "WHERE symbol = ?", (above, below, sym))
        else:
            store.insert("INSERT INTO watchlist(symbol, name, above, below, created) VALUES(?, ?, ?, ?, ?)",
                         (sym, q["name"], above, below, datetime.now().isoformat()))
        return {"ok": True, "symbol": sym, "name": q["name"], "price": q["price"], "currency": q["currency"],
                "alarm_above": above, "alarm_below": below}

    async def t_list_watchlist(self) -> dict:
        out = []
        for w in self.svc.store.query("SELECT * FROM watchlist ORDER BY symbol"):
            try:
                text = format_quote(await self.svc.stocks.quote(w["symbol"]))
            except Exception as e:  # noqa: BLE001
                text = f"{w['symbol']}: Kurs nicht abrufbar ({e})"
            alarms = [f"über {w['above']}" for _ in [0] if w["above"] is not None] + \
                     [f"unter {w['below']}" for _ in [0] if w["below"] is not None]
            out.append(text + (f" – Alarm {' / '.join(alarms)}" if alarms else ""))
        return {"watchlist": out}

    async def t_remove_watch(self, stock: str) -> dict:
        n = self.svc.store.execute("DELETE FROM watchlist WHERE symbol = ? OR lower(name) LIKE lower(?)",
                                   (stock.strip().upper(), f"%{stock.strip()}%"))
        return {"ok": n > 0}

    async def t_get_market_report(self) -> dict:
        return {"report": await routines.market_report(self.svc)}

    # --- Gewohnheiten & Training -------------------------------------------------
    def _habit(self, name: str) -> dict | None:
        rows = self.svc.store.query("SELECT * FROM habits WHERE lower(name) = lower(?)", (name.strip(),)) or \
            self.svc.store.query("SELECT * FROM habits WHERE lower(name) LIKE lower(?)", (f"%{name.strip()}%",))
        return rows[0] if rows else None

    async def t_add_habit(self, name: str, remind_time: str | None = None) -> dict:
        rt = f"{_parse_time(remind_time):%H:%M}" if remind_time else None
        if h := self._habit(name):
            self.svc.store.execute("UPDATE habits SET remind_time = ? WHERE id = ?", (rt, h["id"]))
            return {"ok": True, "id": h["id"], "updated": True}
        hid = self.svc.store.insert("INSERT INTO habits(name, remind_time, created) VALUES(?, ?, ?)",
                                    (name.strip(), rt, datetime.now().isoformat()))
        return {"ok": True, "id": hid, "remind_time": rt}

    async def t_log_habit(self, name: str, date: str | None = None) -> dict:
        h = self._habit(name)
        if not h:
            return {"error": f"Gewohnheit '{name}' gibt es noch nicht – soll ich sie anlegen?"}
        d = _parse_date(date, self.svc.now().date())
        self.svc.store.execute("INSERT OR IGNORE INTO habit_log(habit_id, date) VALUES(?, ?)", (h["id"], d.isoformat()))
        return {"ok": True, "habit": h["name"], "streak": reminders.habit_streak(self.svc, h["id"], self.svc.now().date())}

    async def t_habit_stats(self) -> dict:
        return {"habits": reminders.habits_overview(self.svc, self.svc.now().date())}

    async def t_delete_habit(self, name: str) -> dict:
        h = self._habit(name)
        if not h:
            return {"ok": False}
        self.svc.store.execute("DELETE FROM habit_log WHERE habit_id = ?", (h["id"],))
        self.svc.store.execute("DELETE FROM habits WHERE id = ?", (h["id"],))
        return {"ok": True}

    async def t_log_training(self, title: str | None = None, rating: int | None = None,
                             duration_min: int | None = None, notes: str | None = None,
                             date: str | None = None) -> dict:
        d = _parse_date(date, self.svc.now().date())
        r = max(1, min(10, int(rating))) if rating else None
        tid = self.svc.store.insert(
            "INSERT INTO trainings(date, title, rating, duration_min, notes) VALUES(?, ?, ?, ?, ?)",
            (d.isoformat(), title or "Training", r, int(duration_min) if duration_min else None, notes))
        return {"ok": True, "id": tid, **(await self.t_training_stats(30))["summary"]}

    async def t_training_stats(self, days: int = 30) -> dict:
        since = (self.svc.now().date() - timedelta(days=int(days or 30))).isoformat()
        rows = self.svc.store.query("SELECT * FROM trainings WHERE date >= ? ORDER BY date", (since,))
        ratings = [r["rating"] for r in rows if r["rating"]]
        half = len(ratings) // 2
        trend = None
        if half >= 2:
            a, b = sum(ratings[:half]) / half, sum(ratings[half:]) / (len(ratings) - half)
            trend = "besser" if b > a + 0.3 else "schlechter" if b < a - 0.3 else "gleich"
        return {"summary": {"trainings": len(rows), "avg_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
                            "minutes_total": sum(r["duration_min"] or 0 for r in rows), "trend": trend,
                            "days": int(days or 30)},
                "last": rows[-5:]}

    # --- Notizen & Listen -----------------------------------------------------------
    async def t_add_note(self, text: str) -> dict:
        return {"ok": True, "id": self.svc.store.insert("INSERT INTO notes(text, created) VALUES(?, ?)",
                                                        (text.strip(), self.svc.now().isoformat()))}

    async def t_search_notes(self, query: str | None = None) -> dict:
        store = self.svc.store
        words = [w for w in (query or "").lower().split() if len(w) > 2]
        hits = []
        if words:
            for n in store.query("SELECT id, text, created FROM notes ORDER BY id DESC"):
                if any(w in n["text"].lower() for w in words):
                    hits.append(n)
        if hits:
            return {"notes": hits[:30]}
        return {"notes": store.query("SELECT id, text, created FROM notes ORDER BY id DESC LIMIT 50"),
                "hinweis": "Kein wörtlicher Treffer – das sind die neuesten Notizen, prüfe sie inhaltlich."}

    async def t_delete_note(self, note_id: int) -> dict:
        return {"ok": bool(self.svc.store.execute("DELETE FROM notes WHERE id = ?", (int(note_id),)))}

    def _shared(self, list: str | None, list_name: str | None):
        """(root, ich, App-Liste) – nur wenn es passende eigene/geteilte Listen gibt."""
        from . import lists as L
        from .tenants import _ROOT, folder_of_svc
        root = _ROOT if getattr(self.svc, "guest", False) else self.svc
        if root is None or (list or "") == "wunsch":
            return None, None, None
        me = folder_of_svc(self.svc)
        L.ensure(root)
        found = L.find_list(root, me, list_name, None if list_name else ("einkauf" if (list or "einkauf") == "einkauf"
                                                                          else None))
        return root, me, found

    async def t_add_list_item(self, list: str, item: str, target_price: float | None = None,
                              list_name: str | None = None) -> dict:
        root, me, found = self._shared(list, list_name)
        if found:
            from . import lists as L
            parts = [p.strip() for p in re.split(r",|\bund\b|\n", item or "") if p.strip()]
            ids = L.add_items(root, found["id"], me, parts or [item])
            if ids:
                what = f"„{parts[0][:40]}“" if len(ids) == 1 else f"{len(ids)} Sachen"
                L.notify(root, found["id"], me, "aenderung", f"{L.actor(root, me)} hat {what} hinzugefügt.")
            others = [m for m in L.members(root, found["id"]) if m != me]
            return {"ok": True, "liste": found["name"], "hinzugefuegt": len(ids),
                    "geteilt_mit": [L.member_name(root, m) for m in others]}
        if list_name and list != "wunsch":
            return {"ok": False, "hinweis": f"Eine Liste „{list_name}“ gibt es nicht. Neue Listen legt man in der App "
                                            "unter „Listen“ an."}
        name = "wunsch" if "wunsch" in (list or "").lower() else "einkauf"
        iid = self.svc.store.insert(
            "INSERT INTO list_items(list_name, text, target_price, created) VALUES(?, ?, ?, ?)",
            (name, item.strip(), float(target_price) if target_price and name == "wunsch" else None,
             datetime.now().isoformat()))
        res = {"ok": True, "id": iid, "list": name}
        if name == "wunsch" and target_price:
            res["preisalarm"] = "Ich prüfe täglich per Google-Suche, ob der Preis darunter liegt."
        return res

    async def t_get_list(self, list: str, list_name: str | None = None) -> dict:
        root, me, found = self._shared(list, list_name)
        if found:
            from . import lists as L
            d = L.detail(root, found["id"], me)
            return {"liste": d["name"], "offen": [{"text": i["text"], "zustaendig": i["zustaendig"], "bis": i["due"]}
                                                  for i in d["items"] if not i["done"]],
                    "erledigt": d["done"], "mitglieder": [m["name"] for m in d["members"]]}
        name = "wunsch" if "wunsch" in (list or "").lower() else "einkauf"
        return {"list": name, "items": self.svc.store.query(
            "SELECT id, text, target_price, last_price FROM list_items WHERE list_name = ? AND done = 0 ORDER BY id",
            (name,))}

    async def t_lists_overview(self, kind: str = "") -> dict:
        root, me, _ = self._shared("andere", None)
        if root is None:
            return {"listen": []}
        from . import lists as L
        return {"listen": [{"name": x["name"], "art": L.KINDS[x["kind"]][1], "offen": x["open"],
                            "mit": [m["name"] for m in x["members"]]} for x in L.overview(root, me)
                           if not kind or x["kind"] == kind],
                "hinweis": "Neue Listen legt man in der App unter „Listen“ an (Premium oder Privat-Pro)."}

    async def t_add_recipe_to_list(self, dish: str, list_name: str | None = None) -> dict:
        from . import rezepte
        r = rezepte.find(dish)
        if not r:
            return {"ok": False, "hinweis": f"Für „{dish}“ habe ich kein Rezept in der Sammlung.",
                    "chefkoch_suche": rezepte.chefkoch_link(dish)}
        items = rezepte.shopping_items(r)
        root, me, found = self._shared("einkauf", list_name)
        if found:
            from . import lists as L
            ids = L.add_items(root, found["id"], me, items, r["name"])
            if ids:
                L.notify(root, found["id"], me, "aenderung",
                         f"{L.actor(root, me)} hat {len(ids)} Sachen für {r['name']} hinzugefügt.")
            return {"ok": True, "liste": found["name"], "zutaten": items, "neu": len(ids)}
        for it in items:
            self.svc.store.insert("INSERT INTO list_items(list_name, text, created) VALUES('einkauf', ?, ?)",
                                  (it, datetime.now().isoformat()))
        return {"ok": True, "liste": "Einkaufsliste", "zutaten": items}

    async def t_remove_list_item(self, item_id: int) -> dict:
        return {"ok": bool(self.svc.store.execute("UPDATE list_items SET done = 1 WHERE id = ?", (int(item_id),)))}

    # --- Persönlichkeit, Sprache, Status ----------------------------------------------
    async def t_set_persona(self, name: str | None = None, style: str | None = None) -> dict:
        p = self.svc.store.get("persona") or {}
        if name is not None:
            p["name"] = name.strip()
        if style:
            p["style"] = style.strip()
        self.svc.store.set("persona", p)
        return {"ok": True, "persona": p}

    async def t_set_voice_replies(self, mode: str | None = None, morning_brief: bool | None = None,
                                  voice: str | None = None) -> dict:
        from . import voice as voice_mod  # Parameter „voice“ verdeckt sonst das Modul
        v = dict(voice_mod.settings(self.svc))
        if mode in voice_mod.MODES:
            v["mode"] = mode
        if morning_brief is not None:
            v["morning"] = bool(morning_brief)
        if voice:
            v["voice"] = voice.strip()
        self.svc.store.set("voice", v)
        return {"ok": True, "voice": v}

    # --- Selbstverbesserung ------------------------------------------------------
    async def t_suggest_improvements(self) -> dict:
        new = await improve.review(self.svc)
        if not new:
            return {"proposals": [], "hinweis": "Gerade keine sinnvollen neuen Vorschläge."}
        return {"proposals": new, "text": improve.format_proposals(new)}

    async def t_decide_improvement(self, improvement_id: int, accept: bool, note: str | None = None) -> dict:
        return improve.decide(self.svc, int(improvement_id), bool(accept), note)

    async def t_list_improvements(self, status: str | None = None) -> dict:
        return {"improvements": [{k: r[k] for k in ("id", "kind", "title", "detail", "status")}
                                 for r in improve.items(self.svc, status)]}

    async def t_switch_off_improvement(self, improvement_id: int) -> dict:
        return improve.switch_off(self.svc, int(improvement_id))

    async def t_log_capability_gap(self, request: str, idea: str | None = None) -> dict:
        improve.log_gap(self.svc, request, idea)
        return {"ok": True}

    async def t_system_status(self) -> dict:
        from .status import check_all, format_status
        return {"status": format_status(await check_all(self.svc))}

    async def t_get_briefing(self, kind: str) -> dict:
        from .jobs import morning_brief
        if self.svc.guest:  # Nutzerkonten: nur aus den eigenen Diensten
            from .pro import guest_brief
            return {"text": await guest_brief(self.svc)}
        if kind == "abend":
            return {"text": await routines.evening_brief(self.svc)}
        if kind == "woche":
            return {"text": await routines.weekly_preview(self.svc)}
        return {"text": await morning_brief(self.svc)}

