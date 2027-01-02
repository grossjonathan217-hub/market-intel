"""Test-Server mit Beispieldaten (Admin + Nutzer, Premium) auf http://127.0.0.1:8765 – KI ist ersetzt.
Start: python dev/server.py &   Danach: node dev/shot.js …
"""
import os, sys, tempfile, threading, json, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import httpx, uvicorn
from fastapi.testclient import TestClient
from app.config import Settings
from app.db import Store
from app.integrations.db_transport import Transit
from app.integrations.gmail import Gmail
from app.integrations.govee import Govee
from app.integrations.untis import Untis
from app.services import Services
from app.whatsapp import WhatsApp
from tests.conftest import FakeCalendar, Recorder
from tests import test_tenants as T

s = Settings(); s.data_dir = tempfile.mkdtemp(); s.wa_token="tok"; s.wa_phone_number_id="123"; s.wa_owner_number="4917612345678"
s.wa_verify_token="verify"; s.wa_app_secret=""; s.focus_token="focus-secret"
rec = Recorder(); store = Store(":memory:")
wa = WhatsApp(s, store, httpx.AsyncClient(transport=httpx.MockTransport(rec.handler)))
svc = Services(settings=s, store=store, wa=wa, calendar=FakeCalendar(), gmail=Gmail("", ""), govee=Govee(""),
               untis=Untis("", "", "", "", s.tz), transit=Transit("https://example.invalid"))
owner, _ = T._owner(svc, s)
code = owner.post("/app/api/invite").json()["code"]
g = T._guest(owner.app, code, "nutzer@example.org", "Nutzer")

g.post("/app/api/usage", json={"usage": "schueler"})
uid = owner.get("/app/api/admin").json()["users"][0]["id"]
g.post("/app/api/premium/request"); owner.post("/app/api/admin/premium", json={"id": uid, "action": "month"})
for name, kind, items in (("Einkauf", "einkauf", ["Milch", "Brot", "Äpfel"]), ("Geschenke", "frei", ["Buch für Lena"])):
    lid = g.post("/app/api/lists", json={"create": {"name": name, "kind": kind}}).json()["list"]["id"]
    g.post(f"/app/api/lists/{lid}/items", json={"add": items})
    if kind == "einkauf":  # zweite Person in der Einkaufsliste
        code = g.post("/app/api/lists", json={"id": lid, "invite": True}).json()["invite"]["code"]
        owner.post("/app/api/lists", json={"join": code})
from datetime import timedelta, datetime
from app import planner
for sv in (svc, svc.tenants.get(uid)[0]):
    now = sv.now(); D = lambda n: (now.date() + timedelta(days=n)).isoformat()
    sv.store.add_todo("Mathe lernen", D(0), None, None, None, D(0), None)
    sv.store.add_todo("Oma anrufen", D(0), "19:30", None, None, D(0), None)
    sv.store.add_todo("Bewerbung abschicken", D(-1), None, None, None, D(-1), None)
    sv.store.add_todo("📝 Englisch Vokabeln S. 42", D(1), None, "hausaufgabe", "Englisch", D(1), None)
    sv.store.add_todo("Fahrrad reparieren", D(1), "16:00", None, None, D(1), None)
    planner.add_item(sv, "probe", "Streaming-Dienst", D(3), cost=9.99, period="monat")
    planner.add_item(sv, "vertrag", "Handyvertrag", D(45), notice_days=30, cost=19.99, period="monat")
    from app.premium import STUDY_KEY
    import random
    random.seed(3)
    for day in range(1, 31):
        for _ in range(random.randint(0, 3)):
            ts = f"2026-11-{day:02d}T17:00:00+01:00"
            sv.store.execute("INSERT INTO todos(text, done, created, done_at) VALUES('x', 1, ?, ?)", (ts, ts))
    sv.store.set(STUDY_KEY, {f"2026-11-{d:02d}": 1 for d in (3,4,5,6,7,8,12,13,20,21,22,26,27,28)})
    for m, mins in (("2026-07", 150), ("2026-08", 190), ("2026-09", 170), ("2026-10", 290), ("2026-11", 400), ("2026-12", 120)):
        sv.store.set(f"time_saved:{m}", {"aufgaben": [40, mins // 2], "planen": [6, mins // 4], "lernen": [5, mins - mins // 2 - mins // 4]})
    planner.add_item(sv, "frist", "Rechnung Stadtwerke", D(5), cost=48.5)
    planner.add_item(sv, "abo", "Musik-Abo", cost=10.99, period="monat")
    planner.plan_backwards(sv, "Mathe-Prüfung", D(9), [{"text": "Themen sammeln", "date": D(0)}, {"text": "Aufgaben Kapitel 3", "date": D(2)}, {"text": "Probeklausur schreiben", "date": D(6)}, {"text": "Fehler wiederholen", "date": D(8)}])
    for k, n in (("aufgaben", 14), ("planen", 3), ("unterwegs", 4), ("lernen", 2), ("wissen", 6), ("erinnern", 9)):
        for _ in range(n): planner.log_saved(sv, k, planner.SAVED_TOOLS.get({"aufgaben":"add_todo","planen":"plan_backwards","unterwegs":"find_connections","lernen":"make_flashcards","wissen":"web_search"}.get(k,"x"), (k, 1))[1])
cal_now = svc.now().replace(second=0, microsecond=0)
svc.calendar.events = [{"uid": "e1", "summary": "Zahnarzt", "start": cal_now.replace(hour=16, minute=0), "end": cal_now.replace(hour=16, minute=45), "all_day": False},
                       {"uid": "e2", "summary": "Training", "start": (cal_now + timedelta(days=1)).replace(hour=18, minute=0), "end": (cal_now + timedelta(days=1)).replace(hour=19, minute=30), "all_day": False}]

import math, struct
import app.main as M
SEEN = []
class FakeLLM:
    calls = 0  # zählt „KI-Aufrufe“ wie die echte Anbindung (Antworten ohne KI zählen nicht als Nachricht)
    async def chat(self, hist, prompt, now):
        if "Geschenkideen" in prompt:
            return '[{"emoji":"🎧","titel":"Kleiner Lautsprecher","warum":"Hört viel Musik","preis":22},' \
                   '{"emoji":"📚","titel":"Buch aus der Lieblingsreihe","warum":"Liest gern","preis":15},' \
                   '{"emoji":"🎨","titel":"Acrylstifte-Set","warum":"Hobby: Zeichnen","preis":18}]'
        if "Interessen und Hobbys" in prompt:
            return '[{"emoji":"🎸","titel":"Gitarrengurt","warum":"Du spielst Gitarre","preis":19},' \
                   '{"emoji":"⚽","titel":"Trainingsball","warum":"Fußball im Verein","preis":25},' \
                   '{"emoji":"🎧","titel":"Kabellose Kopfhörer","warum":"Hörst viel Musik","preis":49}]'
        if "Mitschrift" in prompt:
            return '{"titel": "Bio: Fotosynthese", "zusammenfassung": ["Pflanzen machen aus **Licht, Wasser und CO₂** Zucker und Sauerstoff.", "Das passiert in den **Chloroplasten**.", "Lichtreaktion und Dunkelreaktion – Test-Thema!"], "todos": ["Arbeitsblatt S. 34 bis Do", "Test am 9.1. lernen"]}'
        return "OK"
    async def transcribe(self, data, mime): return "Was steht morgen an?"
    async def speak(self, text, v):
        sr = 24000; out = bytearray()
        for i in range(int(sr * 2.5)):
            t = i / sr; amp = 0.5 * abs(math.sin(t * 7)) * (0.6 + 0.4 * math.sin(t * 2.3))
            out += struct.pack("<h", int(12000 * amp * math.sin(2 * math.pi * 220 * t)))
        return bytes(out)
async def _mp3(data, mime): return data, mime
M.to_mp3 = _mp3
async def _handle(self, text, att=None):
    SEEN.append(text)
    if text and not att and (q := await self.quick_reply(text)):  # Antworten ohne KI wie auf dem Server
        return q
    self.svc.llm.calls += 1
    return "Morgen um 16 Uhr reparierst du das Fahrrad, um 18 Uhr ist Training. [[home:x|y]]"
M.Assistant.handle = _handle
for sv in (svc, svc.tenants.get(uid)[0]): sv.llm = FakeLLM()

# Beispiel-Stundenplan (Mo–Fr) und Kalender für beide Konten
from datetime import datetime as _dt, time as _t
class _U:
    configured = True
_PLAN = [("07:30", "08:15", "Mathematik", "M"), ("08:15", "09:00", "Mathematik", "M"), ("09:20", "10:05", "Englisch", "E"),
         ("10:05", "10:50", "Biologie", "Bio"), ("11:10", "11:55", "Deutsch", "D"), ("11:55", "12:40", "Sport", "Sp")]
def _fake_lessons(sv):
    async def lessons(day, use_cache=True):
        if day.weekday() >= 5:
            return []
        out = []
        for i, (a, b, long, short) in enumerate(_PLAN):
            mk = lambda hm: _dt.combine(day, _t(int(hm[:2]), int(hm[3:])), sv.settings.tz)
            out.append({"date": day, "start": mk(a), "end": mk(b), "subject": short, "subject_long": long,
                        "room": f"R{101 + i}", "cancelled": i == 4 and day.weekday() == 4, "info": ""})
        return out
    return lessons
for sv in (svc, svc.tenants.get(uid)[0]):
    sv.untis = _U(); sv.lessons = _fake_lessons(sv); sv.calendar = svc.calendar
svc.calendar.events.append({"uid": "e3", "summary": "Geburtstag Lena", "start": cal_now + timedelta(days=2), "end": cal_now + timedelta(days=2), "all_day": True})
# Monats-Kalender: Kalender mit Farben + ein paar Termine davor/danach
for e, c in zip(svc.calendar.events, ("Privat", "Sport", "Familie")):
    e["calendar"] = c
for d, h, t, c in ((-9, 9, "Mathe-Klausur", "Schule"), (-4, 15, "Friseur", "Privat"), (-4, 19, "Kino", "Privat"),
                   (5, 0, "Projektwoche", "Schule"), (5, 18, "Training", "Sport"), (5, 20, "Party", "Privat"), (9, 11, "Bewerbung", "Arbeit")):
    st = (cal_now + timedelta(days=d)).replace(hour=h, minute=0)
    svc.calendar.events.append({"uid": f"m{d}{h}", "summary": t, "start": st, "end": st + timedelta(hours=1), "all_day": not h, "calendar": c})


async def _cal_colors():
    return {"Privat": "#34c759", "Sport": "#ff9f0a", "Familie": "#ff2d55", "Schule": "#0a84ff", "Arbeit": "#af52de"}
svc.calendar.calendar_colors = _cal_colors
_add_ev = svc.calendar.add_event
async def _cal_add(summary, start, end=None, *a, **k):  # neue Termine bleiben im Testkalender stehen
    name = await _add_ev(summary, start, end, *a, **k)
    full = not hasattr(start, "hour")
    st = _dt.combine(start, _t(0, 0), s.tz) if full else start
    svc.calendar.events.append({"uid": f"n{len(svc.calendar.events)}", "summary": summary, "start": st,
                                "end": end or st + timedelta(days=1), "all_day": full, "calendar": name})
    return name
svc.calendar.add_event = _cal_add
# Wetter + Lernplan: Beispieldaten
from app.integrations import weather as _wx
from app import lernen as _ln
_hrs = {"time": [f"{cal_now:%Y-%m-%d}T{h:02d}:00" for h in range(24)], "temperature_2m": [1 + abs(12 - h) * -0.4 + 6 for h in range(24)],
        "weather_code": [3 if h < 14 else 61 for h in range(24)], "precipitation_probability": [5 if h < 14 else 70 for h in range(24)]}
_dly = {"time": [f"{(cal_now + timedelta(days=i)):%Y-%m-%d}" for i in range(5)], "weather_code": [61, 80, 0, 2, 63],
        "temperature_2m_max": [7, 6, 5, 8, 9], "temperature_2m_min": [1, 0, -2, 1, 3], "precipitation_probability_max": [70, 40, 0, 10, 80],
        "precipitation_sum": [3, 1, 0, 0, 4], "wind_speed_10m_max": [20] * 5, "uv_index_max": [1] * 5, "sunrise": [None] * 5, "sunset": [None] * 5}
_wxd = _wx.build_overview("Musterstadt", {"current": {"time": f"{cal_now:%Y-%m-%d}T11:00", "temperature_2m": 4.2, "apparent_temperature": 1.1, "weather_code": 3},
                                          "hourly": _hrs, "daily": _dly})
import app.webapp as _W
async def _wcache(sv, fresh=False): return _wxd
_W.weather_cached = _wcache
for sv in (svc, svc.tenants.get(uid)[0]):
    _t0 = cal_now.date()
    _ln.add_unit(sv, _t0.isoformat(), "15:45", "Bio", "Zellatmung zusammenfassen", 20)
    _ln.set_done(sv, _ln._load(sv)["units"][-1]["id"])
    _ln.add_unit(sv, _t0.isoformat(), "17:15", "Englisch", "Vokabeln Unit 4", 15)
    _ln.plan_for_exam(sv, (_t0 + timedelta(days=5)).isoformat(), "Mathe", "Ableitungen üben", "16:30", 30, 5)
# A nach B: Beispiel-Fahrplan (relativ zu jetzt)
class _FakeTransit:
    async def find_stops(self, q, n=6):
        return [{"id": str(8000100 + i), "name": f"{q.title()} {x}"} for i, x in enumerate(["Hbf", "Mitte", "Nord"])]
    async def _db_journeys(self, a, b, when=None, arrive=False, results=3):
        base = (when or _dt.now(s.tz)).replace(second=0, microsecond=0)
        def iso(m): return (base + timedelta(minutes=m)).isoformat()
        def leg(m0, m1, line, prod, fr, to, dp, ap, late=0, direction=""):
            return {"departure": iso(m0 + late), "plannedDeparture": iso(m0), "arrival": iso(m1 + late), "plannedArrival": iso(m1),
                    "origin": {"name": fr}, "destination": {"name": to}, "departurePlatform": dp, "arrivalPlatform": ap,
                    "line": {"name": line, "product": prod}, "direction": direction}
        J = []
        for k, off in enumerate((9, 17, 29)):
            if k == 1:
                J.append({"legs": [leg(off, off + 32, "RE 7", "regional", "Lindenplatz", "Schulzentrum", "2", "1", 4, "Endstadt")], "refreshToken": ""})
            else:
                J.append({"legs": [leg(off, off + 11, "Bus 133", "bus", "Lindenplatz", "Hauptbahnhof", "B", "3", 0, "Hauptbahnhof"),
                                   {"walking": True, "departure": iso(off + 11), "arrival": iso(off + 13), "origin": {"name": "Hauptbahnhof"}, "destination": {"name": "Hauptbahnhof"}},
                                   leg(off + (17 if k == 0 else 14), off + 29, "S 11", "suburban", "Hauptbahnhof", "Schulzentrum", "7", "1", 0, "Flughafen")], "refreshToken": ""})
        return J
for _sv in (svc, svc.tenants.get(uid)[0]):
    _sv.transit = _FakeTransit(); _sv.settings.home_stop = "Lindenplatz"; _sv.settings.school_stop = "Schulzentrum"
# Zum Vergleichen der Designs: ein kostenloses und ein Pro-Konto (gleiches Modul)
extra = {}
for key, mail in (("free", "frei@example.org"), ("pro", "pro@example.org")):
    c = T._guest(owner.app, owner.post("/app/api/invite").json()["code"], mail, key.capitalize())
    c.post("/app/api/usage", json={"usage": "schueler"})
    if key == "pro":
        xid = [u["id"] for u in owner.get("/app/api/admin").json()["users"] if u.get("email") == mail]
        if xid:
            owner.post("/app/api/admin/pro", json={"id": xid[0], "action": "month"})
    svc.tenants.get(c.get("/app/api/me").json()["user_id"])[0].llm = FakeLLM()
    extra[key] = dict(c.cookies)
# Langsames Internet nachspielen (für dev/tempo.py): YPA_LANGSAM=1.5 -> der Kalender braucht je Anfrage 1,5 s
_slow = float(os.environ.get("YPA_LANGSAM") or 0)
if _slow:
    import asyncio as _aio
    def _bremse(obj, name):
        f = getattr(obj, name)
        async def g(*a, **k):
            await _aio.sleep(_slow)
            return await f(*a, **k)
        setattr(obj, name, g)
    for _n in ("list_events", "calendar_names"):
        _bremse(svc.calendar, _n)
cookies = {"owner": dict(owner.cookies), "guest": dict(g.cookies), **extra}
json.dump(cookies, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cookies.json"), "w"))
print("cookies", {k: list(v) for k, v in cookies.items()}, flush=True)
import app.main as _M
for _k in _M.LIMITS: _M.LIMITS[_k] = (10**6,) + tuple(_M.LIMITS[_k][1:])  # Test: keine Anfrage-Bremse
uvicorn.run(owner.app, host="127.0.0.1", port=8765, log_level="warning")
