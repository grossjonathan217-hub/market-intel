"""Tests für die Zusatzfunktionen (Erinnerungen, To-do-Nachhaken, Schule, Licht, Wetter, Börse …)."""
import json
import sqlite3
from datetime import date, datetime

import httpx
import pytest

from app import alarm as alarm_mod
from app import jobs, lights, reminders, routines, school, voice
from app.db import Store
from app.integrations import weather as wx
from app.integrations.govee import Govee
from app.integrations.stocks import Stocks
from app.integrations.untis import parse_timetable
from app.integrations.weather import Weather
from app.llm import system_prompt
from app.services import _to_json
from app.status import format_status
from app.telegram import parse_update
from app.tools import DECLARATIONS, ToolRunner

MON = (2026, 12, 7)  # Montag


class Sink:
    """Fängt alles ab, was der Bot verschicken würde."""

    def __init__(self):
        self.texts, self.voices = [], []

    async def send(self, text, chat_id=None):
        self.texts.append(text)
        return True

    async def send_buttons(self, text, buttons):
        self.texts.append(text)
        return True

    async def mark_read(self, _id):
        return None

    def mark_inbound(self, *_a):
        return None

    async def send_voice(self, audio, filename="antwort.ogg", mime="audio/ogg"):
        self.voices.append((audio, mime))
        return True

    async def chat_action(self, _a):
        return None


@pytest.fixture
def out(svc):
    sink = Sink()
    svc.wa = sink
    return sink


@pytest.fixture
def at(svc, monkeypatch, berlin):
    def set_now(*args):
        t = berlin(*args)
        monkeypatch.setattr(svc, "now", lambda: t)
        return t
    return set_now


def test_every_declaration_has_implementation(svc):
    tr = ToolRunner(svc)
    names = [d["name"] for d in DECLARATIONS]
    assert len(names) == len(set(names))
    for n in names:
        assert hasattr(tr, f"t_{n}"), n


# --- To-dos: alle 30 Min nachhaken, "keine Zeit" = 1 Stunde -------------------------
async def test_todo_nags_every_30_min_until_done(svc, out, at):
    tr = ToolRunner(svc)
    at(*MON, 16, 0)
    res = await tr.run("add_todo", {"text": "Buch zurückgeben", "time": "17:00"})
    assert res["first_reminder"].endswith("17:00")
    await reminders.todo_tick(svc, at(*MON, 16, 59))
    assert out.texts == []
    await reminders.todo_tick(svc, at(*MON, 17, 0))
    assert "Buch zurückgeben" in out.texts[-1]
    await reminders.todo_tick(svc, at(*MON, 17, 20))
    assert len(out.texts) == 1
    await reminders.todo_tick(svc, at(*MON, 17, 30))
    assert len(out.texts) == 2
    # "keine Zeit" -> eine Stunde Ruhe
    assert "60 Minuten" in reminders.quick_answer(svc, "Hab gerade keine Zeit", at(*MON, 17, 31))
    await reminders.todo_tick(svc, at(*MON, 18, 0))
    assert len(out.texts) == 2
    await reminders.todo_tick(svc, at(*MON, 18, 31))
    assert len(out.texts) == 3
    # "erledigt" -> abgehakt, keine Erinnerung mehr
    assert "abgehakt" in reminders.quick_answer(svc, "erledigt!", at(*MON, 18, 32))
    await reminders.todo_tick(svc, at(*MON, 19, 30))
    assert len(out.texts) == 3


async def test_todo_without_time_starts_after_30_min_and_quiet_at_night(svc, out, at):
    tr = ToolRunner(svc)
    at(*MON, 21, 40)
    await tr.run("add_todo", {"text": "Sporttasche packen"})
    await reminders.todo_tick(svc, at(*MON, 22, 15))  # nach 22 Uhr: Ruhe
    assert out.texts == []
    await reminders.todo_tick(svc, at(2026, 12, 8, 7, 0))  # morgens geht's weiter (überfällig)
    assert "überfällig" in out.texts[-1]


async def test_longterm_todo_never_nags(svc, out, at):
    at(*MON, 10, 0)
    await ToolRunner(svc).run("add_todo", {"text": "Irgendwann Keller aufräumen", "longterm": True})
    await reminders.todo_tick(svc, at(*MON, 15, 0))
    assert out.texts == []


async def test_todo_quiet_during_school(svc, out, at):
    lessons = parse_timetable([{"date": 20261207, "startTime": 800, "endTime": 1300, "su": [{"name": "M"}]}],
                              svc.settings.tz)
    svc.store.set("untis:2026-12-07", [_to_json(x) for x in lessons])
    at(*MON, 7, 0)
    svc.store.add_todo("Unterschrift", "2026-12-07", None, None, None, "2026-12-07",
                       at(*MON, 9, 0).isoformat())
    await reminders.todo_tick(svc, at(*MON, 10, 0))
    assert out.texts == []
    await reminders.todo_tick(svc, at(*MON, 13, 5))
    assert "Unterschrift" in out.texts[-1]


# --- Erinnerungen -----------------------------------------------------------------
async def test_one_shot_and_weekly_reminder(svc, out, at):
    tr = ToolRunner(svc)
    at(*MON, 10, 0)
    assert (await tr.run("add_reminder", {"text": "Wäsche aufhängen", "in_minutes": 120}))["ok"]
    r = await tr.run("add_reminder", {"text": "Tasche packen", "time": "18:00", "repeat": "weekly", "weekdays": "so"})
    assert r["first"].startswith("Sonntag, 13.12.2026 18:00")
    await reminders.reminders_tick(svc, at(*MON, 12, 0))
    assert out.texts == ["⏰ *Erinnerung:* Wäsche aufhängen"]
    await reminders.reminders_tick(svc, at(*MON, 12, 5))
    assert len(out.texts) == 1
    await reminders.reminders_tick(svc, at(2026, 12, 13, 18, 0))
    assert "Tasche packen" in out.texts[-1]
    nxt = (await tr.run("list_reminders", {}))["reminders"][0]
    assert nxt["next"] == "20.12.2026 18:00" and "wöchentlich" in nxt["repeat"]


def test_next_occurrence(settings):
    tz = settings.tz
    assert reminders.next_occurrence(datetime(2026, 1, 31, 9, tzinfo=tz), "monthly").day == 28
    assert reminders.next_occurrence(datetime(2026, 12, 11, 9, tzinfo=tz), "weekdays").weekday() == 0
    assert reminders.parse_weekdays("Mo, Mittwoch, so") == [0, 2, 6]


# --- Schule -----------------------------------------------------------------------
def test_study_plan_spreads_sessions(svc, at):
    at(2026, 12, 4, 12)
    res = school.create_study_plan(svc, "Mathe-Arbeit", "2026-12-14", ["Brüche", "Gleichungen", "Textaufgaben"])
    days = [s["date"] for s in res["sessions"]]
    assert days[0] == "2026-12-07" and days[-1] == "2026-12-13" and len(days) == 3
    todos = svc.store.open_todos()
    assert all(t["kind"] == "lernen" and t["due_time"] == "16:00" for t in todos)
    assert "error" in school.create_study_plan(svc, "Mathe-Arbeit", "2026-12-14")  # nicht doppelt


async def test_homework_reminds_day_before(svc, at):
    at(*MON, 14)
    tr = ToolRunner(svc)
    assert "error" in await tr.run("add_homework", {"subject": "Mathe", "task": "S. 45"})  # ohne Untis/Datum
    res = await tr.run("add_homework", {"subject": "Mathe", "task": "S. 45 Nr. 3", "due": "2026-12-10"})
    assert res["reminder_from"] == "2026-12-09"


async def test_grade_needed(svc):
    tr = ToolRunner(svc)
    await tr.run("add_grade", {"subject": "Mathe", "grade": 3})
    await tr.run("add_grade", {"subject": "Mathe", "grade": 3})
    res = await tr.run("grade_needed", {"subject": "Mathe", "target_average": 2.5})
    assert res["needed_grade"] == 1.5


async def test_quiz_prefers_wrong_cards(svc):
    tr = ToolRunner(svc)
    await tr.run("add_learning_items", {"set_name": "Englisch", "items": [
        {"question": "Hund", "answer": "dog"}, {"question": "Katze", "answer": "cat"}]})
    q1 = await tr.run("quiz_next", {"set_name": "englisch"})
    await tr.run("quiz_record", {"item_id": q1["item_id"], "correct": False})
    q2 = await tr.run("quiz_next", {"set_name": "Englisch"})
    assert q2["item_id"] != q1["item_id"]  # nicht zweimal hintereinander
    await tr.run("quiz_record", {"item_id": q2["item_id"], "correct": True})
    q3 = await tr.run("quiz_next", {"set_name": "Englisch"})
    assert q3["item_id"] == q1["item_id"]  # die falsche kommt wieder
    sets = (await tr.run("list_learning_sets", {}))["sets"]
    assert sets[0]["cards"] == 2


def test_untis_changes(settings, berlin):
    base = {"date": 20261208, "startTime": 800, "endTime": 845, "su": [{"name": "M"}], "ro": [{"name": "101"}]}
    old = parse_timetable([base, {**base, "startTime": 850, "endTime": 935, "su": [{"name": "D"}]}], settings.tz)
    new = parse_timetable([{**base, "code": "cancelled"},
                           {**base, "startTime": 850, "endTime": 935, "su": [{"name": "D"}], "ro": [{"name": "204"}]}],
                          settings.tz)
    ch = school.lesson_changes(old, new, berlin(*MON, 18))
    assert any("M* fällt aus" in c for c in ch) and any("101 → 204" in c for c in ch)


async def test_calendar_conflict_detected(svc, berlin):
    svc.calendar.events = [{"uid": "t", "summary": "Training", "start": berlin(2026, 12, 9, 17),
                            "end": berlin(2026, 12, 9, 19), "all_day": False, "location": None,
                            "calendar": "Training"}]
    res = await ToolRunner(svc).run("add_calendar_event", {"title": "Kino", "date": "2026-12-09",
                                                           "start_time": "18:00"})
    assert "Training" in res["conflicts"][0]


# --- Licht ------------------------------------------------------------------------
def _govee(sent):
    def handler(req):
        if req.url.path.endswith("/user/devices"):
            return httpx.Response(200, json={"data": [{"sku": "H1", "device": "AA", "deviceName": "Zimmer",
                                                       "type": "devices.types.light"}]})
        if req.url.path.endswith("/device/scenes"):
            return httpx.Response(200, json={"payload": {"capabilities": [{
                "type": "devices.capabilities.dynamic_scene", "instance": "lightScene",
                "parameters": {"options": [{"name": "Sunrise", "value": 1}, {"name": "Party", "value": 7}]}}]}})
        sent.append(json.loads(req.content)["payload"]["capability"])
        return httpx.Response(200, json={"code": 200})
    return Govee("k", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_scenes(svc, at):
    sent = []
    svc.govee = _govee(sent)
    at(*MON, 22, 0)
    res = await ToolRunner(svc).run("light_scene", {"scene": "Lernmodus"})
    assert res["ok"] and {"instance": "colorTemperatureK", "type": "devices.capabilities.color_setting",
                          "value": 6000} in sent
    sent.clear()
    await ToolRunner(svc).run("light_scene", {"scene": "party"})
    assert sent[-1]["value"] == 7  # eingebaute Party-Szene
    await ToolRunner(svc).run("light_scene", {"scene": "gute nacht"})
    sent.clear()
    await lights.goodnight_tick(svc, at(*MON, 22, 16))
    assert sent[-1]["value"] == 0  # nach 15 Min aus


async def test_wake_light_ramps_up(svc, at):
    sent = []
    svc.govee = _govee(sent)
    at(*MON, 5)
    await ToolRunner(svc).run("set_wake_light", {"enabled": True, "time": "06:30", "duration_minutes": 20})
    await lights.wake_tick(svc, at(*MON, 6, 9))
    assert sent == []
    await lights.wake_tick(svc, at(*MON, 6, 20))
    b1 = [c["value"] for c in sent if c["instance"] == "brightness"][-1]
    await lights.wake_tick(svc, at(*MON, 6, 30))
    b2 = [c["value"] for c in sent if c["instance"] == "brightness"][-1]
    assert 40 <= b1 <= 60 and b2 == 100
    n = len(sent)
    await lights.wake_tick(svc, at(2026, 12, 12, 6, 20))  # Samstag: aus
    assert len(sent) == n


async def test_pomodoro_cycle(svc, out, at):
    at(*MON, 15, 0)
    await ToolRunner(svc).run("start_focus_timer", {"minutes": 25, "pause": 5, "rounds": 2})
    assert (await jobs.focus_state(svc, at(*MON, 15, 10)))["dnd"] is True
    await lights.pomodoro_tick(svc, at(*MON, 15, 25))
    assert "Pause" in out.texts[-1]
    await lights.pomodoro_tick(svc, at(*MON, 15, 30))
    assert "Runde 2/2" in out.texts[-1]
    await lights.pomodoro_tick(svc, at(*MON, 15, 55))
    assert "fertig" in out.texts[-1] and lights.pomodoro_state(svc) is None


# --- Wetter -------------------------------------------------------------------------
async def test_weather_forecast_and_tips():
    def handler(req):
        if "geocoding" in req.url.host:
            return httpx.Response(200, json={"results": [{"latitude": 48.4, "longitude": 10.9, "name": "Augsburg"}]})
        return httpx.Response(200, json={"daily": {
            "time": ["2026-12-07"], "weather_code": [63], "temperature_2m_max": [4.2], "temperature_2m_min": [-1.0],
            "precipitation_probability_max": [80], "precipitation_sum": [5.0], "wind_speed_10m_max": [20],
            "uv_index_max": [1], "sunrise": ["x"], "sunset": ["y"]}})

    w = Weather("Augsburg", "Europe/Berlin", Store(":memory:"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    place, days = await w.forecast()
    text = wx.format_day(days[0], "Heute")
    assert place == "Augsburg" and "Schirm" in text and "Glätte" in text and "Jacke" in text


# --- Börse --------------------------------------------------------------------------
def _stocks(price):
    def handler(req):
        if "search" in req.url.path:
            return httpx.Response(200, json={"quotes": [{"symbol": "AAPL"}]})
        return httpx.Response(200, json={"chart": {"result": [{"meta": {
            "regularMarketPrice": price["v"], "chartPreviousClose": 200, "currency": "USD", "shortName": "Apple"},
            "indicators": {"quote": [{"close": [200, price["v"]]}]}}]}})
    return Stocks(httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_watchlist_price_alert_fires_once(svc, out):
    price = {"v": 210.0}
    svc.stocks = _stocks(price)
    tr = ToolRunner(svc)
    res = await tr.run("add_watch", {"stock": "Apple", "below": 200})
    assert res["symbol"] == "AAPL"
    await routines.job_price_alerts(svc)
    assert out.texts == []
    price["v"] = 195.5
    await routines.job_price_alerts(svc)
    assert "unter 200" in out.texts[-1]
    await routines.job_price_alerts(svc)
    assert len(out.texts) == 1
    assert "Apple" in (await tr.run("list_watchlist", {}))["watchlist"][0]


def test_parse_price():
    assert routines.parse_price("49.99\nAmazon") == 49.99
    assert routines.parse_price("1.299,00 € bei X") == 1299.0
    assert routines.parse_price("Preis: 89,90 Euro") == 89.9


# --- Briefings ------------------------------------------------------------------------
async def test_evening_brief(svc, at, berlin):
    at(*MON, 21)
    lessons = parse_timetable([{"date": 20261208, "startTime": 755, "endTime": 1300,
                                "su": [{"name": "M", "longname": "Mathe"}]}], svc.settings.tz)

    async def fake_lessons(day, use_cache=True):
        return lessons if day == date(2026, 12, 8) else []
    svc.lessons = fake_lessons
    svc.calendar.events = [{"uid": "x", "summary": "Englisch-Test", "start": berlin(2026, 12, 8, 0),
                            "end": berlin(2026, 12, 9, 0), "all_day": True, "location": None,
                            "calendar": "Schulische Überprüfungen"}]
    await ToolRunner(svc).run("add_homework", {"subject": "Mathe", "task": "S. 45", "due": "2026-12-08"})
    text = await routines.evening_brief(svc)
    assert "Schule 07:55" in text and "Mathe" in text and "S. 45" in text and "Englisch-Test" in text


async def test_weekly_preview_and_countdown(svc, at, berlin):
    at(2026, 12, 6, 18)
    svc.calendar.events = [
        {"uid": "1", "summary": "Mathe-Arbeit", "start": berlin(2026, 12, 9, 0), "end": berlin(2026, 12, 10, 0),
         "all_day": True, "location": None, "calendar": "Schulische Überprüfungen"},
        {"uid": "2", "summary": "Weihnachtsferien", "start": berlin(2026, 12, 23, 0),
         "end": berlin(2026, 12, 24, 0), "all_day": True, "location": None, "calendar": "Ferien"}]
    text = await routines.weekly_preview(svc)
    assert "📝 Mathe-Arbeit" in text and "Mittwoch 09.12." in text
    cds = await routines.countdown_lines(svc, date(2026, 12, 6))
    assert cds == ["⏳ Noch 17 Tage bis Weihnachtsferien"]


async def test_birthday_ideas_three_days_before(svc, out, at, berlin):
    class LLM:
        async def summarize(self, instruction, material, now):
            return "1. Buch" if "Geschenk" in instruction else "Alles Gute!"
    svc.llm = LLM()
    svc.calendar.events = [{"uid": "b", "summary": "Geburtstag Joey", "start": berlin(2026, 12, 10, 0),
                            "end": berlin(2026, 12, 11, 0), "all_day": True, "location": None,
                            "calendar": "Geburtstage"}]
    await routines.job_birthdays(svc, at(*MON, 9))
    await routines.job_birthdays(svc, at(*MON, 9))
    assert len(out.texts) == 1 and "Joey" in out.texts[0] and "Buch" in out.texts[0]
    await routines.job_birthdays(svc, at(2026, 12, 10, 9))
    assert "Heute" in out.texts[-1] and "Alles Gute" in out.texts[-1]


async def test_training_followup_once(svc, out, at, berlin):
    svc.calendar.events = [{"uid": "t", "summary": "Fußballtraining", "start": berlin(*MON, 17),
                            "end": berlin(*MON, 18, 30), "all_day": False, "location": None, "calendar": "Training"}]
    await routines.job_training_followup(svc, at(*MON, 19, 0))
    await routines.job_training_followup(svc, at(*MON, 19, 10))
    assert len(out.texts) == 1 and "Fußballtraining" in out.texts[0]
    res = await ToolRunner(svc).run("log_training", {"rating": 8, "notes": "Ausdauer", "duration_min": 90})
    assert res["trainings"] == 1 and res["avg_rating"] == 8


async def test_bus_alert_on_delay(svc, out, at, berlin):
    svc.settings.home_stop, svc.settings.school_stop = "Rathaus", "Gymnasium"
    lessons = parse_timetable([{"date": 20261207, "startTime": 800, "endTime": 1300, "su": [{"name": "M"}]}],
                              svc.settings.tz)
    svc.store.set("untis:2026-12-07", [_to_json(x) for x in lessons])
    delay = {"v": 0}

    def journey(dep, arr, line):
        return {"legs": [{"origin": {"name": "Rathaus"}, "destination": {"name": "Gymnasium"},
                          "plannedDeparture": dep, "departure": dep, "plannedArrival": arr, "arrival": arr,
                          "departureDelay": delay["v"] if line == "Bus 5" else 0, "line": {"name": line}}]}

    async def journeys(origin, dest, when=None, arrive_by=False, results=3):
        return [journey("2026-12-07T07:00:00+01:00", "2026-12-07T07:30:00+01:00", "Bus 3"),
                journey("2026-12-07T07:15:00+01:00", "2026-12-07T07:45:00+01:00", "Bus 5")]
    svc.transit.journeys = journeys
    await routines.job_bus_watch(svc, at(*MON, 6, 40))
    plan = svc.store.get("bus:2026-12-07")
    assert plan["line"] == "Bus 5" and out.texts == []  # späteste pünktliche Verbindung, pünktlich
    delay["v"] = 300
    await routines.job_bus_watch(svc, at(*MON, 6, 45))
    assert "5 Min Verspätung" in out.texts[-1] and "Bus 3" in out.texts[-1]
    await routines.job_bus_watch(svc, at(*MON, 6, 50))
    assert len(out.texts) == 1


# --- Gewohnheiten, Notizen, Listen ---------------------------------------------------------
async def test_habit_streak_and_reminder(svc, out, at):
    tr = ToolRunner(svc)
    at(*MON, 8)
    await tr.run("add_habit", {"name": "Lesen", "remind_time": "20:00"})
    for d in ("2026-12-05", "2026-12-06"):
        await tr.run("log_habit", {"name": "lesen", "date": d})
    await reminders.habit_tick(svc, at(*MON, 20, 0))
    assert "2 Tage" in out.texts[-1]
    res = await tr.run("log_habit", {"name": "Lesen"})
    assert res["streak"] == 3


async def test_notes_and_lists(svc):
    tr = ToolRunner(svc)
    await tr.run("add_note", {"text": "Filmidee: Zeitreise im Schulbus"})
    await tr.run("add_note", {"text": "Geschenk für Mama: Schal"})
    assert len((await tr.run("search_notes", {"query": "film"}))["notes"]) == 1
    assert "hinweis" in await tr.run("search_notes", {"query": "Kino"})
    await tr.run("add_list_item", {"list": "einkauf", "item": "Milch"})
    w = await tr.run("add_list_item", {"list": "wunsch", "item": "Kopfhörer", "target_price": 80})
    assert "preisalarm" in w
    items = (await tr.run("get_list", {"list": "einkauf"}))["items"]
    await tr.run("remove_list_item", {"item_id": items[0]["id"]})
    assert (await tr.run("get_list", {"list": "einkauf"}))["items"] == []


async def test_wishlist_price_alert(svc, out):
    class LLM:
        async def search(self, q):
            return {"answer": "74.99\nShop X", "sources": [{"url": "https://shop.example"}]}
    svc.llm = LLM()
    await ToolRunner(svc).run("add_list_item", {"list": "wunsch", "item": "Kopfhörer", "target_price": 80})
    await routines.job_wishlist_prices(svc)
    await routines.job_wishlist_prices(svc)
    assert len(out.texts) == 1 and "74.99" in out.texts[0]


# --- Persönlichkeit, Sprache, Status, Medien ---------------------------------------------------
async def test_persona_in_prompt(svc):
    p = system_prompt(svc.now())
    assert "sachlich" in p and "locker" in p
    await ToolRunner(svc).run("set_persona", {"name": "Max"})
    assert "Du heißt Max" in system_prompt(svc.now(), persona=svc.store.get("persona"))


def test_voice_modes_and_text_cleanup(svc):
    assert voice.wants_voice(svc, True) and not voice.wants_voice(svc, False)
    svc.store.set("voice", {"mode": "immer"})
    assert voice.wants_voice(svc, False)
    assert voice.speakable("☀️ *Guten Morgen!* https://x.de") == "Guten Morgen!"
    assert voice.pcm_to_wav(b"\0\0" * 10)[:4] == b"RIFF"


def test_parse_update_media():
    v = parse_update({"update_id": 1, "message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5},
                                                  "voice": {"file_id": "F1", "mime_type": "audio/ogg"}}})
    assert v["type"] == "voice" and v["file_id"] == "F1"
    p = parse_update({"update_id": 2, "message": {"chat": {"id": 5}, "caption": "Klausurplan",
                                                  "photo": [{"file_id": "small"}, {"file_id": "big"}]}})
    assert p["type"] == "photo" and p["file_id"] == "big" and p["text"] == "Klausurplan"


async def test_voice_message_is_transcribed_and_answered_by_voice(svc, out):
    from app.main import Assistant

    class LLM:
        def __init__(self):
            self.seen = None

        async def transcribe(self, data, mime):
            return "Wie wird das Wetter?"

        async def chat(self, history, message, now):
            self.seen = message
            return "Sonnig ☀️"

        async def speak(self, text, voice_name):
            return b"\0\0" * 100

    async def download(file_id):
        return b"OGG"
    svc.llm = LLM()
    out.download = download
    await Assistant(svc).process({"id": "1", "type": "voice", "file_id": "F", "mime": "audio/ogg", "text": None})
    assert svc.llm.seen == "🎤 Wie wird das Wetter?"
    assert out.texts == ["Sonnig ☀️"] and len(out.voices) == 1


async def test_photo_goes_to_gemini_as_image(svc, out):
    seen = {}

    def handler(req):
        seen["parts"] = json.loads(req.content)["contents"][-1]["parts"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Hab's gelesen"}]}}]})

    from app.llm import Gemini
    from app.main import Assistant
    svc.llm = Gemini("k", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def download(file_id):
        return b"\xff\xd8JPEG"
    out.download = download
    await Assistant(svc).process({"id": "2", "type": "photo", "file_id": "F", "mime": "image/jpeg",
                                  "text": "Trag die Termine ein"})
    assert seen["parts"][0]["text"].endswith("Trag die Termine ein")
    assert seen["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"
    assert svc.store.history(5)[0]["text"].startswith("[📸 Foto gesendet]")


def test_status_format():
    text = format_status([{"name": "Gemini", "ok": True, "detail": "m"},
                          {"name": "Untis", "ok": False, "detail": "401"},
                          {"name": "Gmail", "ok": None, "detail": "nicht eingerichtet"}])
    assert "✅ Gemini" in text and "❌ Untis: 401" in text and "⚪ Gmail" in text and "1 Verbindung" in text


async def test_status_command(svc):
    from app.main import Assistant

    class LLM:
        api_key = "k"

        async def ping(self):
            return "gemini-x"
    svc.llm = LLM()
    text = await Assistant(svc).handle("/status")
    assert "Selbsttest" in text and "✅ Gemini (KI): gemini-x" in text


def test_arrived_endpoint(svc, out):
    from fastapi.testclient import TestClient
    from app.main import create_app
    svc.store.add_todo("Müll rausbringen", svc.now().date().isoformat())
    with TestClient(create_app(svc, start_scheduler=False)) as c:
        assert c.get("/api/arrived", params={"token": "falsch"}).status_code == 403
        assert c.get("/api/arrived", params={"token": "focus-secret"}).text == "ok"
    assert "Willkommen" in out.texts[-1] and "Müll" in out.texts[-1]


def test_old_database_is_migrated(tmp_path):
    path = tmp_path / "alt.sqlite3"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due TEXT, "
                "done INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL)")
    con.execute("INSERT INTO todos(text, created) VALUES('alt', 'x')")
    con.commit()
    con.close()
    store = Store(str(path))
    assert store.open_todos()[0]["text"] == "alt"
    store.add_todo("neu", "2026-12-07", "17:00")
    assert store.open_todos()[0]["due_time"] == "17:00"


# --- Termine löschen und bearbeiten ---------------------------------------------------------
def test_edit_event_ical_keeps_duration_and_alarms(settings):
    from icalendar import Calendar
    from app.integrations.icloud_calendar import _KEEP, build_event_ical, edit_event_ical
    tz = settings.tz
    ical = build_event_ical("Training", datetime(2026, 12, 9, 17, tzinfo=tz), datetime(2026, 12, 9, 18, 30, tzinfo=tz),
                            "Halle", uid="abc")
    new = edit_event_ical(ical, summary="Fußball", start=datetime(2026, 12, 10, 16, tzinfo=tz),
                          location=_KEEP, description=_KEEP)
    ev = Calendar.from_ical(new).walk("VEVENT")[0]
    assert str(ev["summary"]) == "Fußball" and str(ev["uid"]) == "abc" and str(ev["location"]) == "Halle"
    assert ev["dtend"].dt == datetime(2026, 12, 10, 17, 30, tzinfo=tz)  # 1,5 h Dauer bleibt
    assert len(list(ev.walk("VALARM"))) == 2
    allday = edit_event_ical(ical, start=date(2026, 12, 11), location="")
    ev2 = Calendar.from_ical(allday).walk("VEVENT")[0]
    assert ev2["dtstart"].dt == date(2026, 12, 11) and "location" not in ev2


async def test_delete_exam_also_removes_study_plan(svc, at, berlin):
    at(2026, 12, 5, 1)
    tr = ToolRunner(svc)
    svc.calendar.events = [{"uid": "m1", "summary": "Mathe-Arbeit", "start": berlin(2026, 12, 20),
                            "end": berlin(2026, 12, 21), "all_day": True, "location": None,
                            "calendar": "Schulische Überprüfungen"}]
    school.create_study_plan(svc, "Mathe-Arbeit", "2026-12-20")
    assert svc.store.open_todos()
    found = (await tr.run("get_calendar_events", {"start_date": "2026-12-20", "days": 1, "query": "mathe"}))["events"]
    assert found[0]["id"] == "m1"
    res = await tr.run("delete_calendar_event", {"event_id": "m1"})
    assert res["ok"] and "Mathe-Arbeit" in res["deleted"] and "Lerneinheiten" in res["study_plan_removed"]
    assert svc.calendar.events == [] and svc.store.open_todos() == []


async def test_update_event_keeps_time_when_only_date_changes(svc, at, berlin):
    at(2026, 12, 5, 1)
    svc.calendar.events = [{"uid": "z1", "summary": "Zahnarzt", "start": berlin(2026, 12, 9, 14, 30),
                            "end": berlin(2026, 12, 9, 15), "all_day": False, "location": None, "calendar": "Termine"}]
    res = await ToolRunner(svc).run("update_calendar_event", {"event_id": "z1", "date": "2026-12-11"})
    assert res["time"] == "14:30" and res["weekday"] == "Freitag"
    assert svc.calendar.events[0]["start"] == berlin(2026, 12, 11, 14, 30)


async def test_recurring_event_needs_confirmation(svc, at, berlin):
    at(2026, 12, 5, 1)
    svc.calendar.events = [{"uid": "r1", "summary": "Training", "start": berlin(2026, 12, 9, 17),
                            "end": berlin(2026, 12, 9, 18), "all_day": False, "location": None,
                            "calendar": "Training", "recurring": True}]
    tr = ToolRunner(svc)
    assert "Serie" in (await tr.run("delete_calendar_event", {"event_id": "r1"}))["error"]
    assert (await tr.run("delete_calendar_event", {"event_id": "r1", "whole_series": True}))["ok"]


# --- Wecker ------------------------------------------------------------------------------------
async def test_plan_wakeup_from_arrival(svc, at):
    svc.settings.home_stop = "Rathaus"
    svc.settings.domain = "bot.example"

    async def journeys(origin, dest, when=None, arrive_by=False, results=3):
        return [{"legs": [{"origin": {"name": "Rathaus"}, "destination": {"name": "Hbf"},
                           "plannedDeparture": "2026-12-06T09:20:00+01:00", "departure": "2026-12-06T09:20:00+01:00",
                           "plannedArrival": "2026-12-06T09:50:00+01:00", "arrival": "2026-12-06T09:50:00+01:00",
                           "line": {"name": "Bus 7"}}]}]
    svc.transit.journeys = journeys
    at(2026, 12, 5, 20)
    res = await ToolRunner(svc).run("plan_wakeup", {"destination": "Hauptbahnhof", "arrival_time": "10:00"})
    assert res["leave_at"] == "09:20" and res["wake_time"] == "08:20" and res["prep_minutes"] == 60
    assert res["sofort_uebertragen_link"] == "https://bot.example/wecker"
    assert (await alarm_mod.next_alarm(svc))[0].strftime("%H:%M") == "08:20"
    assert reminders.list_reminders(svc)[0]["next"] == "06.12.2026 09:10"  # Los-geh-Erinnerung


async def test_alarm_without_connection_asks_for_travel_time(svc, at):
    at(2026, 12, 5, 20)
    tr = ToolRunner(svc)
    assert "Fahrzeit" in (await tr.run("plan_wakeup", {"destination": "Oma", "arrival_time": "10:00"}))["error"] \
        or "travel_minutes" in (await tr.run("plan_wakeup", {"destination": "Oma", "arrival_time": "10:00"}))["error"]
    await tr.run("set_alarm_preferences", {"prep_minutes": 45})
    res = await tr.run("plan_wakeup", {"destination": "Oma", "arrival_time": "10:00", "travel_minutes": 30})
    assert res["wake_time"] == "08:40"  # 10:00 − 30 − 5 Puffer − 45


def test_alarm_api_and_off(svc, at):
    from fastapi.testclient import TestClient
    from app.main import create_app
    at(2026, 12, 5, 21)
    alarm_mod.set_alarm(svc, date(2026, 12, 6), "07:15")
    with TestClient(create_app(svc, start_scheduler=False)) as c:
        assert c.get("/api/alarm", params={"token": "x"}).status_code == 403
        assert c.get("/api/alarm", params={"token": "focus-secret"}).text == "07:15"
        alarm_mod.alarm_off(svc, date(2026, 12, 6))
        assert c.get("/api/alarm", params={"token": "focus-secret"}).text == "aus"
        r = c.get("/wecker", follow_redirects=False)
        assert r.headers["location"] == "shortcuts://run-shortcut?name=Wecker-Sync"


async def test_school_auto_alarm_and_off_override(svc, at):
    lessons = parse_timetable([{"date": 20261207, "startTime": 800, "endTime": 1300, "su": [{"name": "M"}]}],
                              svc.settings.tz)
    svc.store.set("untis:2026-12-07", [_to_json(x) for x in lessons])
    at(2026, 12, 6, 20)
    tr = ToolRunner(svc)
    res = await tr.run("set_alarm_preferences", {"school_auto": True, "prep_minutes": 50})
    assert res["morgen"] == "06:40"  # 8:00 − 30 (ohne Busdaten) − 50
    await tr.run("alarm_off", {})
    assert (await tr.run("list_alarms", {"days": 2}))["alarms"][1]["alarm"] == "aus"


async def test_shortcut_links_command(svc):
    from app.main import Assistant
    svc.settings.domain = "bot.example"
    text = await Assistant(svc).handle("/kurzbefehle")
    assert "https://bot.example/api/alarm?token=focus-secret" in text


# --- Selbstverbesserung --------------------------------------------------------------------------
async def test_self_review_proposals_and_decisions(svc, out, at):
    from app import improve
    from app.main import Assistant
    seen = {}

    class LLM:
        async def json_task(self, instruction, material):
            seen["material"] = material
            return json.dumps([
                {"kind": "verhalten", "title": "Hausaufgaben früher erinnern", "detail": "Du vergisst sie oft.",
                 "rule": "Erinnere an Hausaufgaben schon um 15 Uhr."},
                {"kind": "funktion", "title": "Spotify steuern", "detail": "Du hast zweimal danach gefragt."}])
    svc.llm = LLM()
    at(*MON, 19)
    svc.store.add_message("user", "Spiel Musik auf Spotify")
    improve.log_gap(svc, "Musik auf Spotify abspielen", "Spotify-API anbinden")
    await improve.job_review(svc)
    assert "Spotify steuern" in out.texts[-1] and "#1" in out.texts[-1]
    assert "Musik auf Spotify" in seen["material"]
    reply = await Assistant(svc).handle("#1 ja, #2 nein")
    assert "feste Regel" in reply and "nicht noch einmal" in reply
    assert improve.active_rules(svc) == ["Erinnere an Hausaufgaben schon um 15 Uhr."]
    assert "Erinnere an Hausaufgaben schon um 15 Uhr." in system_prompt(svc.now(), rules=improve.active_rules(svc))
    # abgelehnte Vorschläge landen als 'abgelehnt' im Material der nächsten Prüfung
    await improve.review(svc)
    assert "abgelehnt] Spotify steuern" in seen["material"]
    assert "Spotify" in improve.developer_list(svc)
    assert improve.switch_off(svc, 1)["ok"] and improve.active_rules(svc) == []


async def test_tool_exception_is_logged_for_review(svc):
    async def boom(**_):
        raise RuntimeError("Untis 500")
    tr = ToolRunner(svc)
    tr.t_get_timetable = boom
    await tr.run("get_timetable", {})
    assert svc.store.get("tool_errors")[-1]["error"] == "Untis 500"


def test_update_note_read_once(svc, tmp_path):
    from app import improve
    svc.settings.data_dir = str(tmp_path)
    (tmp_path / "update_note.txt").write_text("Wecker planen\nTermine löschen\n", encoding="utf-8")
    note = improve.read_update_note(svc)
    assert "aktualisiert" in note and "• Termine löschen" in note
    assert improve.read_update_note(svc) is None


async def test_status_shows_missing_setup(svc, at, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import Assistant, create_app
    svc.settings.data_dir = str(tmp_path)
    at(*MON, 20)
    (tmp_path / "last_update_check.txt").write_text("2026-12-07T04:30+01:00")
    with TestClient(create_app(svc, start_scheduler=False)) as c:
        c.get("/api/alarm", params={"token": "focus-secret"})

    class LLM:
        api_key = "k"

        async def ping(self):
            return "m"
    svc.llm = LLM()
    text = await Assistant(svc).handle("/status")
    assert "Einrichtung" in text and "⬜ Untis-Stundenplan → _In der App: Einrichtung → Meine Dienste_" in text
    assert "Wecker-Sync" not in text.split("Fehlt noch")[1]  # Kurzbefehl hat sich gemeldet
    assert "Automatische Updates" not in text.split("Fehlt noch")[1]
    assert "⬜ iPhone: Zuhause angekommen" in text


# --- Google überlastet ------------------------------------------------------------------------
async def test_gemini_retries_then_falls_back(svc):
    from app.llm import Gemini
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if "hauptmodell" in req.url.path:
            return httpx.Response(503, json={"error": {"message": "high demand"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Hallo!"}]}}]})

    g = Gemini("k", "hauptmodell", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def no_sleep(_):
        return None
    g._sleep = no_sleep
    assert await g.chat([], "hi", svc.now()) == "Hallo!"
    assert sum("hauptmodell" in c for c in calls) == 4  # 1 + 3 Wiederholungen
    assert "gemini-flash-lite-latest" in calls[-1] and g.model == "hauptmodell"


async def test_busy_answer_is_retried_automatically(svc, out, monkeypatch):
    import asyncio
    from app import main as main_mod
    from app.llm import GeminiBusy
    from app.main import BUSY, Assistant
    state = {"n": 0}

    class LLM:
        async def chat(self, history, message, now):
            state["n"] += 1
            if state["n"] == 1:
                raise GeminiBusy("busy")
            assert not any(h["text"] == BUSY for h in history)
            return "Jetzt klappt's!"
    svc.llm = LLM()
    real_sleep = asyncio.sleep
    monkeypatch.setattr(main_mod.asyncio, "sleep", lambda _s: real_sleep(0))
    a = Assistant(svc)
    await a.process({"id": "1", "type": "text", "text": "Was kannst du neues?"})
    assert out.texts == [BUSY]
    for _ in range(20):
        await real_sleep(0)
    assert out.texts[-1] == "Jetzt klappt's!"


def test_prompt_has_human_tone_for_personal_talk(svc):
    p = system_prompt(svc.now())
    assert "wie ein echter Mensch" in p and "keine Assistenten-Floskeln" in p and "Richtigkeit vor Lockerheit" in p


async def test_morning_brief_comes_at_alarm_time(svc, out, at):
    alarm_mod.set_alarm(svc, date(2026, 12, 6), "09:30")
    at(2026, 12, 6, 6, 45)
    await jobs.job_morning(svc)
    assert out.texts == []  # wartet auf den Wecker
    await jobs.morning_at_alarm(svc, at(2026, 12, 6, 9, 29))
    assert out.texts == []
    await jobs.morning_at_alarm(svc, at(2026, 12, 6, 9, 30))
    await jobs.morning_at_alarm(svc, at(2026, 12, 6, 9, 31))
    assert len(out.texts) == 1 and "Guten Morgen" in out.texts[0]
    at(2026, 12, 7, 6, 45)
    await jobs.job_morning(svc)  # ohne Wecker: normal um 06:45
    assert len(out.texts) == 2


def test_motis_to_journeys():
    from app.integrations.db_transport import motis_to_journeys
    data = {"itineraries": [{"legs": [
        {"mode": "WALK", "from": {"name": "Start"}, "to": {"name": "Hbf"},
         "startTime": "2026-12-07T06:50:00Z", "endTime": "2026-12-07T06:55:00Z"},
        {"mode": "BUS", "displayName": "Bus 12", "from": {"name": "Hbf", "track": "3"}, "to": {"name": "Schule"},
         "startTime": "2026-12-07T07:03:00Z", "scheduledStartTime": "2026-12-07T07:00:00Z",
         "endTime": "2026-12-07T07:20:00Z"}]}]}
    j = motis_to_journeys(data)
    legs = j[0]["legs"]
    assert legs[0]["walking"] and legs[0]["line"] is None
    assert legs[1]["line"]["name"] == "Bus 12" and legs[1]["departureDelay"] == 180
    assert legs[1]["departurePlatform"] == "3"


def test_transit_falls_back():
    import asyncio
    from app.integrations.db_transport import Transit

    class FB:
        async def find_stop(self, q):
            return {"id": "x", "name": q}

        async def journeys(self, *a, **k):
            return [{"legs": []}]

    t = Transit("https://example.invalid", fallback=FB())

    async def boom(*a, **k):
        raise OSError("Name or service not known")
    t._db_find_stop = boom
    t._db_journeys = boom
    assert asyncio.run(t.find_stop("Schule"))["name"] == "Schule"
    assert asyncio.run(t.journeys("a", "b")) == [{"legs": []}]


def test_kitchen_settings_via_chat(svc, berlin):
    from app import kitchen
    assert kitchen.is_kitchen_day(svc, berlin(2026, 12, 7))  # Montag (Standard mo,di)
    r = kitchen.configure(svc, days=reminders.parse_weekdays("mi,do"), first_ask="16:30")
    assert r["tage"] == "Mi, Do" and r["erste_frage"] == "16:30"
    assert not kitchen.is_kitchen_day(svc, berlin(2026, 12, 7))
    assert kitchen.is_kitchen_day(svc, berlin(2026, 12, 9))
    kitchen.configure(svc, on=False)
    assert not kitchen.is_kitchen_day(svc, berlin(2026, 12, 9))


def test_weekly_reminder_monday_15(svc, berlin):
    due = berlin(2026, 12, 8, 15)  # Dienstag -> nächster Montag
    rid = reminders.add_reminder(svc, "Müll rausbringen", due, "weekly", reminders.parse_weekdays("montag"))
    row = svc.store.query("SELECT due_at FROM reminders WHERE id = ?", (rid,))[0]
    d = datetime.fromisoformat(row["due_at"])
    assert d.weekday() == 0 and d.hour == 15


def test_delete_reminder_forever(svc, berlin):
    rid = reminders.add_reminder(svc, "Müll rausbringen", berlin(2026, 12, 7, 15), "weekly", [0])
    r = reminders.delete_reminder(svc, rid)  # nur einmal überspringen
    assert r["skipped_once"] and svc.store.query("SELECT 1 FROM reminders WHERE id = ?", (rid,))
    now = berlin(2026, 12, 7, 12)
    assert "für immer gelöscht" in reminders.quick_answer(svc, "Müll Erinnerung für immer löschen", now)
    assert not svc.store.query("SELECT 1 FROM reminders WHERE id = ?", (rid,))
    reminders.add_reminder(svc, "Tabletten", berlin(2026, 12, 7, 7), "daily")
    assert "Tabletten" in reminders.quick_answer(svc, "für immer löschen", now)
    assert reminders.quick_answer(svc, "hallo", now) is None


def test_brain_calc():
    from app import brain
    assert brain.calc("19,99*3") == 59.97
    assert brain.calc("15% * 240") == 36
    assert brain.calc("sqrt(16) + 2^3") == 12
    with pytest.raises(ValueError):
        brain.calc("__import__('os').system('ls')")


def test_brain_html_and_history(svc):
    import asyncio
    from app import brain
    title, text = brain.html_to_text("<html><title>Rezept</title><script>x()</script><p>Mehl &amp; Zucker</p></html>")
    assert title == "Rezept" and "Mehl & Zucker" in text and "x()" not in text
    svc.store.add_message("user", "Meine Schwester Lena hat im Mai Geburtstag")
    svc.store.add_message("user", "Egal")
    assert "Lena" in brain.search_history(svc, "schwester lena")[0]["text"]

    class LLM:
        async def json_task(self, instr, material):
            assert "Lena" in material
            return '["Seine Schwester heißt Lena"]'
    svc.llm = LLM()
    assert asyncio.run(brain.learn(svc, svc.now())) == ["Seine Schwester heißt Lena"]
    assert any("Lena" in m["text"] for m in svc.store.memories())


def test_smart_documents(svc):
    import asyncio
    from app import smart

    class LLM:
        async def read_file(self, att):
            return "Bio-Arbeitsblatt Mitose\nProphase: Chromosomen kondensieren. Metaphase: Äquatorialebene."
    svc.llm = LLM()
    did = asyncio.run(smart.archive_document(svc, {"mime": "image/jpeg", "data": b"x"}, "für Bio"))
    hits = smart.search_documents(svc, "Mitose Metaphase")
    assert hits[0]["id"] == did and hits[0]["titel"] == "Bio-Arbeitsblatt Mitose"
    assert "Äquatorialebene" in smart.get_document(svc, did)["text"]


def test_smart_followups(svc, recorder, berlin):
    import asyncio
    from app import smart
    from conftest import open_window
    open_window(svc)
    smart.add_followup(svc, "Wie lief die Mathe-Arbeit?", berlin(2026, 12, 7, 18, 30))
    asyncio.run(smart.followup_tick(svc, berlin(2026, 12, 7, 18, 0)))
    assert not recorder.texts()
    asyncio.run(smart.followup_tick(svc, berlin(2026, 12, 7, 18, 31)))
    assert "Mathe-Arbeit" in recorder.texts()[-1]
    asyncio.run(smart.followup_tick(svc, berlin(2026, 12, 7, 18, 40)))
    assert len(recorder.texts()) == 1


def test_smart_mood(svc, berlin):
    from app import smart
    now = berlin(2026, 12, 7, 21, 5)
    assert smart.mood_quick(svc, "7", now) is None  # nicht gefragt
    svc.store.set("mood_asked", berlin(2026, 12, 7, 21, 0).isoformat())
    assert "Notiert" in smart.mood_quick(svc, "8/10", now)
    smart.log_mood(svc, 4, "müde", date(2026, 12, 6))
    ins = smart.mood_insights(svc)
    assert ins["tage_erfasst"] == 2 and ins["nach_wochentag"]["Mo"] == 8


def test_smart_research(svc):
    import asyncio
    from app import smart

    class LLM:
        async def json_task(self, i, m):
            return '["kopfhörer test 2026", "kopfhörer unter 100 euro"]'

        async def search(self, q):
            return {"answer": f"Ergebnis zu {q}", "sources": [{"title": q, "url": "u"}]}

        async def deep(self, prompt):
            assert "Ergebnis zu kopfhörer test 2026" in prompt
            return "👉 Empfehlung: X"
    svc.llm = LLM()
    res = asyncio.run(smart.research(svc, "beste Kopfhörer bis 100 €"))
    assert res["answer"].startswith("👉") and len(res["sources"]) == 2


def test_icloud_unauthorized_retries_then_skips_reminders(svc, monkeypatch):
    """Issue #2: iCloud lehnt die Anmeldung kurz ab → einmal neu verbinden; bleibt es dabei, kein Absturz."""
    import asyncio
    import sys
    import types
    from zoneinfo import ZoneInfo

    from app import jobs
    from app.integrations.icloud_calendar import CalendarAuthError, ICloudCalendar

    class AuthorizationError(Exception):
        pass

    calls = {"n": 0, "fail": 1}

    class Principal:
        def calendars(self):
            return []

    class DAVClient:
        def __init__(self, **kw):
            pass

        def principal(self):
            calls["n"] += 1
            if calls["n"] <= calls["fail"]:
                raise AuthorizationError("AuthorizationError at 'https://caldav.icloud.com', reason Unauthorized")
            return Principal()

    monkeypatch.setitem(sys.modules, "caldav", types.SimpleNamespace(DAVClient=DAVClient))
    cal = ICloudCalendar("u", "p", "", ZoneInfo("Europe/Berlin"))
    assert cal._calendars() == [] and calls["n"] == 2  # einmal abgelehnt, zweiter Versuch klappt

    calls.update(n=0, fail=99)
    with pytest.raises(CalendarAuthError):
        cal._calendars()

    svc.calendar = cal
    svc.settings.event_reminder_minutes = 30
    asyncio.run(jobs.job_event_reminders(svc))  # darf nicht abstürzen
