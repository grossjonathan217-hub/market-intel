import hashlib
import hmac
import json
from datetime import date, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from icalendar import Calendar

from app import jobs, kitchen, market
from app.integrations.db_transport import format_journeys
from app.integrations.govee import Govee, parse_color
from app.integrations.icloud_calendar import build_event_ical, parse_events
from app.integrations.news import parse_rss
from app.integrations.untis import parse_timetable, school_span
from app.llm import Gemini
from app.main import create_app
from app.tools import ToolRunner, grade_report
from app.whatsapp import _template_safe, parse_incoming, verify_signature

from conftest import open_window

# 2026-12-07 ist ein Montag
MON = (2026, 12, 7)


# --- WhatsApp -------------------------------------------------------------
def test_signature():
    body = b'{"a":1}'
    sig = "sha256=" + hmac.new(b"geheim", body, hashlib.sha256).hexdigest()
    assert verify_signature("geheim", body, sig)
    assert not verify_signature("geheim", body, "sha256=falsch")
    assert not verify_signature("geheim", body, None)


def test_parse_incoming_text_and_button():
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"id": "1", "from": "49176", "type": "text", "text": {"body": "Hallo"}},
        {"id": "2", "from": "49176", "type": "interactive",
         "interactive": {"type": "button_reply", "button_reply": {"id": "b0", "title": "Ja, erledigt"}}},
    ]}}]}]}
    msgs = parse_incoming(payload)
    assert [m["text"] for m in msgs] == ["Hallo", "Ja, erledigt"]


def test_template_param_is_flattened():
    out = _template_safe("Zeile 1\n\nZeile 2\t\t   x")
    assert "\n" not in out and "\t" not in out and "  " not in out


async def test_send_uses_template_outside_window_and_text_inside(svc, recorder):
    await svc.wa.send("Hallo")
    assert recorder.bodies[-1]["type"] == "template"
    open_window(svc)
    await svc.wa.send("Hallo")
    assert recorder.bodies[-1]["type"] == "text"


# --- Küchendienst ---------------------------------------------------------
async def test_kitchen_yes_then_evening(svc, recorder, berlin):
    open_window(svc)
    await kitchen.tick(svc, berlin(*MON, 14, 59))
    assert recorder.bodies == []
    await kitchen.tick(svc, berlin(*MON, 15, 0))
    assert "Küchendienst" in recorder.texts()[-1]
    assert kitchen.awaiting_answer(svc, berlin(*MON, 15, 5))
    reply = kitchen.answer(svc, berlin(*MON, 15, 10), True)
    assert "20:00" in reply
    n = len(recorder.bodies)
    for minute in range(0, 59, 5):  # bis 20 Uhr: keine Nachrichten mehr
        await kitchen.tick(svc, berlin(*MON, 19, minute))
    assert len(recorder.bodies) == n
    await kitchen.tick(svc, berlin(*MON, 20, 0))
    assert "Abend" in recorder.texts()[-1]
    assert "komplett erledigt" in kitchen.answer(svc, berlin(*MON, 20, 3), True)
    await kitchen.tick(svc, berlin(*MON, 21, 30))
    assert len(recorder.bodies) == n + 1


async def test_kitchen_no_nags_until_yes(svc, recorder, berlin):
    open_window(svc)
    await kitchen.tick(svc, berlin(*MON, 15, 0))
    kitchen.answer(svc, berlin(*MON, 15, 1), False)
    await kitchen.tick(svc, berlin(*MON, 15, 30))
    assert len(recorder.bodies) == 1
    await kitchen.tick(svc, berlin(*MON, 15, 46))
    assert "noch offen" in recorder.texts()[-1]
    await kitchen.tick(svc, berlin(*MON, 16, 31))
    assert len(recorder.bodies) == 3
    kitchen.answer(svc, berlin(*MON, 16, 35), True)
    await kitchen.tick(svc, berlin(*MON, 17, 30))
    assert len(recorder.bodies) == 3


async def test_kitchen_not_on_wednesday(svc, recorder, berlin):
    await kitchen.tick(svc, berlin(2026, 12, 9, 15, 0))
    assert recorder.bodies == []


def test_kitchen_classify():
    assert kitchen.classify("Ja, erledigt") is True
    assert kitchen.classify("nein noch nicht!") is False
    assert kitchen.classify("Wie spät ist es?") is None


# --- Kalender -------------------------------------------------------------
def test_ical_has_two_alarms_and_parses(settings):
    from datetime import time
    start = datetime.combine(date(2026, 12, 20), time(8, 0), settings.tz)
    ical = build_event_ical("Mathe-Arbeit", start)
    cal = Calendar.from_ical(ical)
    triggers = sorted(a.get("trigger").dt for a in cal.walk("VALARM"))
    assert triggers == [-timedelta(days=7), -timedelta(days=2)]
    ev = parse_events([ical], settings.tz)[0]
    assert ev["summary"] == "Mathe-Arbeit" and ev["start"] == start and not ev["all_day"]


def test_ical_all_day(settings):
    ev = parse_events([build_event_ical("Ferien", date(2026, 12, 21))], settings.tz)[0]
    assert ev["all_day"] and ev["start"].date() == date(2026, 12, 21)


# --- Gemini mit Funktionsaufruf -------------------------------------------
async def test_gemini_adds_math_exam_to_calendar(svc, berlin):
    calls = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            assert any(f["name"] == "add_calendar_event" for f in body["tools"][0]["functionDeclarations"])
            return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "add_calendar_event",
                                  "args": {"title": "Mathe-Arbeit", "date": "2026-12-20"}}}]}}]})
        fr = body["contents"][-1]["parts"][0]["functionResponse"]
        assert fr["response"]["ok"] is True
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
            {"text": "Eingetragen: Mathe-Arbeit am 20.12. ✅"}]}}]})

    g = Gemini("key", "gemini-test", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    reply = await g.chat([], "Ich habe am 20.12 eine Mathe Arbeit", berlin(2026, 12, 4, 12))
    assert "Mathe" in reply
    added = svc.calendar.added[0]
    assert added["summary"] == "Mathe-Arbeit" and added["start"] == date(2026, 12, 20)


async def test_tool_errors_are_returned_not_raised(svc):
    res = await ToolRunner(svc).run("get_emails", {})
    assert "error" in res


# --- Noten ----------------------------------------------------------------
async def test_grades_weighted_average(svc):
    tr = ToolRunner(svc)
    await tr.run("add_grade", {"subject": "Mathe", "grade": 2})
    res = await tr.run("add_grade", {"subject": "Mathe", "grade": 3, "weight": 2, "kind": "Schulaufgabe"})
    assert res["new_average"] == 2.67
    assert (await tr.run("add_grade", {"subject": "Mathe", "grade": 7}))["error"]
    rep = grade_report(svc.store.grades())
    assert rep["overall_average"] == 2.67


# --- Untis / Fokus ----------------------------------------------------------
PERIODS = [
    {"date": 20261207, "startTime": 800, "endTime": 845, "su": [{"name": "M", "longname": "Mathe"}], "ro": [{"name": "101"}]},
    {"date": 20261207, "startTime": 850, "endTime": 935, "su": [{"name": "GW", "longname": "Geschichte"}]},
    {"date": 20261207, "startTime": 1240, "endTime": 1325, "su": [{"name": "Sp"}], "code": "cancelled"},
]


def test_untis_parse_and_span(settings, berlin):
    lessons = parse_timetable(PERIODS, settings.tz)
    assert school_span(lessons) == (berlin(*MON, 8, 0), berlin(*MON, 9, 35))  # entfallene Stunde zählt nicht


async def test_focus_and_gw(svc, berlin):
    from app.services import _to_json
    lessons = parse_timetable(PERIODS, svc.settings.tz)
    svc.store.set("untis:2026-12-07", [_to_json(x) for x in lessons])
    assert (await jobs.focus_state(svc, berlin(*MON, 7, 56)))["dnd"] is True
    assert (await jobs.focus_state(svc, berlin(*MON, 9, 40)))["dnd"] is False
    assert jobs.has_gw(svc, await svc.lessons(date(*MON)))


async def test_focus_without_untis(svc, berlin):
    assert (await jobs.focus_state(svc, berlin(*MON, 9)))["dnd"] is False


# --- Morgenübersicht / Termin-Erinnerung ------------------------------------
async def test_morning_brief_lists_next_3_days(svc, berlin):
    mk = lambda d, h, t: {"uid": t, "summary": t, "start": berlin(2026, 12, d, h), "end": berlin(2026, 12, d, h + 1),
                          "all_day": False, "location": None}
    svc.calendar.events = [mk(7, 10, "Arzt"), mk(9, 14, "Training"), mk(10, 9, "Zu spät")]
    text = await jobs.morning_brief(svc, berlin(*MON, 6, 45))
    assert "Arzt" in text and "Training" in text and "Zu spät" not in text
    assert "Küchendienst" in text


async def test_event_reminder_only_once(svc, recorder, berlin):
    open_window(svc)
    svc.calendar.events = [{"uid": "a", "summary": "Zahnarzt", "start": berlin(*MON, 10, 0),
                            "end": berlin(*MON, 11, 0), "all_day": False, "location": "Praxis"}]
    await jobs.job_event_reminders(svc, berlin(*MON, 9, 5))
    await jobs.job_event_reminders(svc, berlin(*MON, 9, 10))
    assert len(recorder.bodies) == 1 and "Zahnarzt" in recorder.texts()[0]


# --- Börse ------------------------------------------------------------------
def test_nyse_days(settings):
    assert market.is_trading_day(date(2026, 12, 7))
    assert not market.is_trading_day(date(2026, 12, 25))
    assert not market.is_trading_day(date(2026, 12, 6))
    from zoneinfo import ZoneInfo
    msg = market.open_message(datetime(2026, 12, 7, 9, 30, tzinfo=ZoneInfo("America/New_York")), settings.tz)
    assert "15:30" in msg
    # Zeitumstellung: Mitte März öffnet die NYSE schon um 14:30 deutscher Zeit
    msg = market.open_message(datetime(2026, 3, 16, 9, 30, tzinfo=ZoneInfo("America/New_York")), settings.tz)
    assert "14:30" in msg


# --- Govee / DB / News ------------------------------------------------------
async def test_govee_control():
    sent = []

    def handler(req: httpx.Request):
        if req.url.path.endswith("/user/devices"):
            return httpx.Response(200, json={"code": 200, "data": [
                {"sku": "H6008", "device": "AA", "deviceName": "Schreibtisch", "type": "devices.types.light"},
                {"sku": "H6008", "device": "BB", "deviceName": "Bett", "type": "devices.types.light"}]})
        sent.append(json.loads(req.content)["payload"])
        return httpx.Response(200, json={"code": 200, "msg": "success"})

    g = Govee("k", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    names = await g.control("bett", power=True, color="blau", brightness=50)
    assert names == ["Bett"] and len(sent) == 3
    assert sent[1]["capability"]["value"] == 255
    await g.control(None, power=False)
    assert {p["device"] for p in sent[3:]} == {"AA", "BB"}
    assert parse_color("#ff0000") == 0xFF0000


def test_format_journeys():
    j = [{"legs": [{"origin": {"name": "Rathaus"}, "destination": {"name": "Hbf"},
                    "departure": "2026-12-07T07:12:00+01:00", "plannedDeparture": "2026-12-07T07:10:00+01:00",
                    "departureDelay": 120, "arrival": "2026-12-07T07:30:00+01:00",
                    "line": {"name": "Bus 42"}, "departurePlatform": "B"}]}]
    out = format_journeys(j)
    assert "Bus 42" in out and "+2 min" in out and "07:12" in out


def test_parse_rss():
    xml = "<rss><channel><item><title>A</title><description>d</description></item><item><title>B</title></item></channel></rss>"
    assert [i["title"] for i in parse_rss(xml, 5)] == ["A", "B"]


# --- Webserver --------------------------------------------------------------
def test_webhook_end_to_end(svc, recorder):
    class FakeLLM:
        async def chat(self, history, message, now):
            return f"Echo: {message}"

    svc.llm = FakeLLM()
    app = create_app(svc, start_scheduler=False)
    with TestClient(app) as c:
        assert c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify",
                                         "hub.challenge": "42"}).text == "42"
        assert c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x",
                                         "hub.challenge": "42"}).status_code == 403
        msg = {"entry": [{"changes": [{"value": {"messages": [
            {"id": "m1", "from": "4917612345678", "type": "text", "text": {"body": "Hi"}}]}}]}]}
        assert c.post("/webhook", json=msg).status_code == 200
        c.post("/webhook", json=msg)  # doppelt zugestellt -> ignoriert
        stranger = {"entry": [{"changes": [{"value": {"messages": [
            {"id": "m2", "from": "4911111", "type": "text", "text": {"body": "Hack"}}]}}]}]}
        c.post("/webhook", json=stranger)
        assert c.get("/api/focus/state", params={"token": "focus-secret"}).text == "aus"
        assert c.get("/api/focus/state", params={"token": "falsch"}).status_code == 403
    assert recorder.texts() == ["Echo: Hi"]
    assert recorder.bodies[0]["type"] == "text"  # Fenster offen, weil du geschrieben hast


async def test_focus_switch_times(svc, berlin, monkeypatch):
    lessons = parse_timetable(PERIODS, svc.settings.tz)

    async def fake_lessons(day, use_cache=True):
        return lessons if day == date(*MON) else []

    monkeypatch.setattr(svc, "lessons", fake_lessons)
    monkeypatch.setattr(svc, "now", lambda: berlin(*MON, 6))
    assert await jobs.focus_switch_times(svc) == {"an_um": ["07:55"], "aus_um": ["09:35"]}


async def test_history_merging_starts_with_user(svc, berlin):
    seen = {}

    def handler(request: httpx.Request):
        seen["contents"] = json.loads(request.content)["contents"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    g = Gemini("key", "m", ToolRunner(svc), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    hist = [{"role": "model", "text": "Morgenübersicht"}, {"role": "user", "text": "a"},
            {"role": "model", "text": "b"}, {"role": "model", "text": "Küchendienst?"}]
    assert await g.chat(hist, "ja danke", berlin(*MON, 15)) == "ok"
    roles = [c["role"] for c in seen["contents"]]
    assert roles == ["user", "model", "user", "model", "user"]
    assert "Morgenübersicht" in seen["contents"][1]["parts"][0]["text"]
    assert "Küchendienst?" in seen["contents"][3]["parts"][0]["text"]


def test_privacy_page(svc):
    from fastapi.testclient import TestClient
    from app.main import create_app
    client = TestClient(create_app(svc, start_scheduler=False))
    r = client.get("/datenschutz")
    assert r.status_code == 200 and "Datenschutz" in r.text


def test_parse_failed_status():
    from app.whatsapp import parse_statuses
    payload = {"entry": [{"changes": [{"value": {"statuses": [
        {"status": "failed", "errors": [{"code": 131030, "title": "Recipient not in allowed list"}]}]}}]}]}
    assert parse_statuses(payload) == [{"status": "failed", "errors": ["131030 Recipient not in allowed list"]}]


# ---------------------------------------------------------------- Telegram
def _tg_svc(svc, settings, handler):
    from app.telegram import Telegram
    settings.telegram_token = "123:abc"
    settings.telegram_webhook_secret = "geheim"
    settings.telegram_pair_code = "koppel42"
    svc.wa = Telegram(settings, svc.store, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return svc


def _tg_update(uid, chat_id, text):
    return {"update_id": uid, "message": {"message_id": uid, "chat": {"id": chat_id, "type": "private"},
                                           "from": {"id": chat_id}, "text": text}}


def test_telegram_pairing_and_owner_filter(svc, settings):
    import httpx as _h
    from fastapi.testclient import TestClient
    from app.main import create_app
    sent = []

    def handler(req):
        body = json.loads(req.content)
        sent.append((req.url.path.rsplit("/", 1)[-1], body))
        return _h.Response(200, json={"ok": True, "result": {}})

    _tg_svc(svc, settings, handler)
    client = TestClient(create_app(svc, start_scheduler=False))
    hdr = {"X-Telegram-Bot-Api-Secret-Token": "geheim"}

    assert client.post("/telegram/webhook", json=_tg_update(1, 555, "hi")).status_code == 401
    # falscher Code -> keine Kopplung
    client.post("/telegram/webhook", json=_tg_update(2, 999, "/start falsch"), headers=hdr)
    assert svc.wa.owner_chat_id is None
    # richtiger Code -> gekoppelt + Begrüßung
    client.post("/telegram/webhook", json=_tg_update(3, 555, "/start koppel42"), headers=hdr)
    assert svc.wa.owner_chat_id == 555
    assert any(m == "sendMessage" and "Gekoppelt" in b["text"] for m, b in sent)
    # Fremder Chat wird ignoriert, auch mit Code
    sent.clear()
    client.post("/telegram/webhook", json=_tg_update(4, 999, "/start koppel42"), headers=hdr)
    client.post("/telegram/webhook", json=_tg_update(5, 999, "hilfe"), headers=hdr)
    assert not [b for m, b in sent if m == "sendMessage"]
    # Besitzer bekommt Hilfe
    client.post("/telegram/webhook", json=_tg_update(6, 555, "hilfe"), headers=hdr)
    texts = [b["text"] for m, b in sent if m == "sendMessage"]
    assert texts and "Ich bin dein Assistent" in texts[-1]
    assert all(b["chat_id"] == 555 for m, b in sent)


async def test_telegram_markdown_fallback_and_buttons(svc, settings):
    import httpx as _h
    calls = []

    def handler(req):
        body = json.loads(req.content)
        calls.append(body)
        if body.get("parse_mode") == "Markdown" and "kaputt" in body["text"]:
            return _h.Response(400, json={"ok": False, "description": "can't parse entities"})
        return _h.Response(200, json={"ok": True, "result": {}})

    _tg_svc(svc, settings, handler)
    svc.wa.store.set("telegram_owner_chat_id", 77)
    assert await svc.wa.send("ein *kaputt_ formatierter Text")
    assert calls[-1].get("parse_mode") is None and calls[-1]["chat_id"] == 77
    assert await svc.wa.send_buttons("Küchendienst erledigt?", ["Ja", "Nein"])
    kb = calls[-1]["reply_markup"]["keyboard"][0]
    assert [b["text"] for b in kb] == ["Ja", "Nein"]


def test_declarations_valid_for_gemini():
    """Gemini lehnt OBJECT-Parameter mit leeren 'properties' ab (400 Bad Request)."""
    from app.tools import DECLARATIONS
    for d in DECLARATIONS:
        p = d.get("parameters")
        if p is not None:
            assert p.get("properties"), d["name"]
            for r in p.get("required", []):
                assert r in p["properties"], (d["name"], r)


async def test_gemini_switches_deprecated_model(svc):
    import httpx as _h
    from app.llm import Gemini
    from app.tools import ToolRunner
    seen = []

    def handler(req):
        seen.append(req.url.path)
        if "gemini-2.5-flash:" in req.url.path:
            return _h.Response(404, json={"error": {"message": (
                "This model models/gemini-2.5-flash is no longer available to new users. Please update your code "
                "to use models/gemini-3.5-flash-lite for the latest features and improvements.")}})
        return _h.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": "Hallo!"}]}}]})

    llm = Gemini("k", "gemini-2.5-flash", ToolRunner(svc), _h.AsyncClient(transport=_h.MockTransport(handler)))
    assert await llm.chat([], "hi", svc.now()) == "Hallo!"
    assert llm.model == "gemini-3.5-flash-lite"
    assert "gemini-3.5-flash-lite:generateContent" in seen[-1]


def test_icloud_target_falls_back_to_first_calendar(settings):
    from app.integrations.icloud_calendar import ICloudCalendar

    class C:
        def __init__(self, name):
            self.name = name

    cal = ICloudCalendar("u", "p", "kalender", settings.tz)
    cal._calendars = lambda: [C("Privat"), C("Arbeit")]
    assert cal._target().name == "Privat"
    cal.calendar_name = "ARBEIT"
    assert cal._target().name == "Arbeit"


def test_icloud_picks_named_and_default_calendar(settings):
    from app.integrations.icloud_calendar import ICloudCalendar

    class C:
        def __init__(self, name):
            self.name = name

    names = ["Freunde", "Schulische Überprüfungen", "Geburtstage", "Termine", "Training"]
    cal = ICloudCalendar("u", "p", "kalender", settings.tz)
    cal._calendars = lambda: [C(n) for n in names]
    assert cal._target().name == "Termine"                       # 'kalender' fehlt -> allgemeiner Kalender
    assert cal._target("Schulische Überprüfungen").name == "Schulische Überprüfungen"
    assert cal._target("training").name == "Training"
    assert cal._target("Schulisch").name == "Schulische Überprüfungen"  # Teiltreffer


async def test_calendar_names_in_prompt_and_passed_to_tool(svc):
    from app.llm import system_prompt
    from app.tools import ToolRunner
    tr = ToolRunner(svc)
    names = await tr.calendar_names()
    assert "Schulische Überprüfungen" in system_prompt(svc.now(), names)
    res = await tr.run("add_calendar_event", {"title": "Mathe-Arbeit", "date": "2026-12-20",
                                              "calendar": "Schulische Überprüfungen"})
    assert res["calendar"] == "Schulische Überprüfungen"
    assert svc.calendar.added[-1]["calendar"] == "Schulische Überprüfungen"


async def test_memory_remember_forget_and_prompt(svc):
    from app.llm import system_prompt
    from app.tools import ToolRunner
    tr = ToolRunner(svc)
    r = await tr.run("remember", {"fact": "Mag keine Termine vor 8 Uhr"})
    again = await tr.run("remember", {"fact": "mag keine  Termine vor 8 Uhr"})
    assert r["id"] == again["id"]  # keine Doppelungen
    prompt = system_prompt(svc.now(), [], svc.store.memories())
    assert "Mag keine Termine vor 8 Uhr" in prompt and "Rückfrage" in prompt
    assert (await tr.run("forget", {"memory_id": r["id"]}))["ok"]
    assert (await tr.run("list_memories", {}))["memories"] == []


def test_seed_memories_only_once(svc):
    from app.main import seed_memories
    seed_memories(svc)
    mems = svc.store.memories()
    assert any("Joana" in m["text"] for m in mems)
    for m in mems:
        svc.store.delete_memory(m["id"])
    seed_memories(svc)  # gelöschte Fakten kommen nicht zurück
    assert svc.store.memories() == []


def test_seed_memories_owner_name(svc):
    from app.main import seed_memories
    seed_memories(svc)
    texts = " ".join(m["text"] for m in svc.store.memories())
    assert "Jonathan" in texts and "Jonny" in texts and "ANDERE Person" in texts


async def test_web_search_tool_returns_answer_and_sources(svc):
    import httpx as _h
    from app.llm import Gemini
    from app.tools import ToolRunner
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return _h.Response(200, json={"candidates": [{
            "content": {"parts": [{"text": "Berlin ist die Hauptstadt."}]},
            "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://de.wikipedia.org/wiki/Berlin",
                                                               "title": "wikipedia.org"}}]}}]})

    tr = ToolRunner(svc)
    svc.llm = Gemini("k", "m", tr, _h.AsyncClient(transport=_h.MockTransport(handler)))
    res = await tr.run("web_search", {"query": "Hauptstadt Deutschland"})
    assert res["answer"].startswith("Berlin") and res["sources"][0]["url"].startswith("https://de.wikipedia")
    assert bodies[-1]["tools"] == [{"google_search": {}}]


def test_prompt_requires_checking_corrections(svc):
    from app.llm import system_prompt
    p = system_prompt(svc.now())
    assert "web_search" in p and "NICHT einfach" in p


def test_icloud_network_error_retries_then_offline(settings, monkeypatch):
    # Behebt #4: kurzer TLS/HTTP3-Abbruch bei iCloud -> neu verbinden, sonst ruhig „offline“ statt Fehlermeldung
    import sys
    import types
    from app.integrations.icloud_calendar import CalendarOfflineError, ICloudCalendar

    class SSLError(ConnectionError):
        pass

    calls = {"n": 0, "fail": 1}

    class Client:
        def __init__(self, **kw):
            pass

        def principal(self):
            calls["n"] += 1
            if calls["n"] <= calls["fail"]:
                raise SSLError("HTTP/3 connection terminated")
            return types.SimpleNamespace(calendars=lambda: [])

    monkeypatch.setitem(sys.modules, "caldav", types.SimpleNamespace(DAVClient=Client))
    cal = ICloudCalendar("u", "p", "", settings.tz)
    assert cal._calendars() == [] and calls["n"] == 2   # zweiter Versuch klappt
    calls.update(n=0, fail=5)
    cal._client = None
    import pytest
    with pytest.raises(CalendarOfflineError):
        cal._calendars()
