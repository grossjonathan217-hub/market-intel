"""Startet die echte App lokal mit stimmigen Beispieldaten an einem festen Tag (nur für Videoaufnahmen).
  <app-venv>/bin/python video/tools/app_server.py <app>/assistant 2027-01-12T07:12 [port]
Grundlage ist dev/server.py aus dem App-Checkout; am App-Code wird nichts geändert. Braucht: pip install time-machine.
Kontonamen: Mia (Premium), dazu ein kostenloses und ein Pro-Konto; Cookies -> dev/.cookies.json"""
import os, re, sys, datetime as dt
from zoneinfo import ZoneInfo
import time_machine

app, start = os.path.abspath(sys.argv[1]), dt.datetime.fromisoformat(sys.argv[2]).replace(tzinfo=ZoneInfo("Europe/Berlin"))
port = int(sys.argv[3]) if len(sys.argv) > 3 else 8765
time_machine.travel(start, tick=True).start()
pfad = os.path.join(app, "dev", "server.py"); q = open(pfad, encoding="utf-8").read()

def ersetze(alt, neu, pflicht=True):
    global q
    if alt not in q and pflicht: sys.exit("Stelle in dev/server.py nicht gefunden: " + alt[:70])
    q = q.replace(alt, neu)

mon = lambda n: f"{(start.year * 12 + start.month - 1 + n) // 12}-{(start.year * 12 + start.month - 1 + n) % 12 + 1:02d}"
vor = mon(-1)
ersetze('"nutzer@example.org", "Nutzer"', '"mia@example.org", "Mia"')
ersetze("2026-11-", vor + "-")                                                     # erledigte Aufgaben und Lerntage im letzten Monat
ersetze('("2026-07", 150), ("2026-08", 190), ("2026-09", 170), ("2026-10", 290), ("2026-11", 400), ("2026-12", 120)',
        ", ".join(f'("{mon(n)}", {m})' for n, m in ((-5, 150), (-4, 190), (-3, 170), (-2, 290), (-1, 400), (0, 120))))
ersetze('"Bewerbung abschicken", D(-1), None, None, None, D(-1)', '"Referat hochladen", D(0), "17:00", None, None, D(0)')
# Termine: heute Training, Do Prüfung, Fr Zahnarzt 15:00, Sa Geburtstag (passt zum Chat im Video)
ersetze('"summary": "Zahnarzt", "start": cal_now.replace(hour=16, minute=0), "end": cal_now.replace(hour=16, minute=45)',
        '"summary": "Training", "start": cal_now.replace(hour=18, minute=0), "end": cal_now.replace(hour=19, minute=30)')
ersetze('"summary": "Training", "start": (cal_now + timedelta(days=1)).replace(hour=18, minute=0), "end": (cal_now + timedelta(days=1)).replace(hour=19, minute=30)',
        '"summary": "Kino", "start": (cal_now + timedelta(days=8)).replace(hour=19, minute=30), "end": (cal_now + timedelta(days=8)).replace(hour=22, minute=0)')
ersetze('"start": cal_now + timedelta(days=2), "end": cal_now + timedelta(days=2), "all_day": True', '"start": cal_now + timedelta(days=4), "end": cal_now + timedelta(days=4), "all_day": True')
ersetze('zip(svc.calendar.events, ("Privat", "Sport", "Familie"))', 'zip(svc.calendar.events, ("Sport", "Privat", "Familie"))')
ersetze('''((-9, 9, "Mathe-Klausur", "Schule"), (-4, 15, "Friseur", "Privat"), (-4, 19, "Kino", "Privat"),
                   (5, 0, "Projektwoche", "Schule"), (5, 18, "Training", "Sport"), (5, 20, "Party", "Privat"), (9, 11, "Bewerbung", "Arbeit"))''',
        '''((-7, 15, "Friseur", "Privat"), (-5, 18, "Training", "Sport"), (-4, 20, "Konzert", "Privat"), (2, 8, "Mathe-Prüfung", "Schule"), (3, 15, "Zahnarzt", "Privat"),
                   (7, 18, "Training", "Sport"), (9, 11, "Bewerbung", "Arbeit"), (11, 0, "Skifahren", "Familie"), (14, 18, "Training", "Sport"), (16, 0, "Zeugnisse", "Schule"))''')
ersetze('_ln.add_unit(sv, _t0.isoformat(), "17:15", "Englisch", "Vokabeln Unit 4", 15)', '_ln.add_unit(sv, _t0.isoformat(), "17:15", "Englisch", "Vokabeln Unit 4", 15)')
ersetze("(_t0 + timedelta(days=5)).isoformat(), \"Mathe\"", "(_t0 + timedelta(days=2)).isoformat(), \"Mathe\"")
# Wetter: sonnig
ersetze('"weather_code": [3 if h < 14 else 61 for h in range(24)], "precipitation_probability": [5 if h < 14 else 70 for h in range(24)]', '"weather_code": [0 for h in range(24)], "precipitation_probability": [0 for h in range(24)]')
ersetze('"weather_code": [61, 80, 0, 2, 63]', '"weather_code": [0, 1, 0, 2, 1]'); ersetze('"precipitation_probability_max": [70, 40, 0, 10, 80]', '"precipitation_probability_max": [0, 0, 0, 10, 0]')
ersetze('"precipitation_sum": [3, 1, 0, 0, 4]', '"precipitation_sum": [0, 0, 0, 0, 0]'); ersetze('T11:00", "temperature_2m": 4.2, "apparent_temperature": 1.1, "weather_code": 3', 'T07:00", "temperature_2m": 4.2, "apparent_temperature": 3.1, "weather_code": 0')
ersetze("port=8765", f"port={port}")
if port != 8765: ersetze('".cookies.json"', f'".cookies_{port}.json"')
sys.argv = [pfad]; exec(compile(q, pfad, "exec"), {"__name__": "__main__", "__file__": pfad})
