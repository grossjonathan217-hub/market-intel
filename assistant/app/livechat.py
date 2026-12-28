"""Live-Anzeige im Chat: Die Antwort erscheint Stück für Stück, und es steht da, was die KI gerade tut.

Der Chat-Aufruf öffnet einen „Sink“ für das Konto; die KI schreibt Text-Stücke und den Status hinein, die App fragt
ihn währenddessen kurz ab (GET /app/api/chat/live). Nur im Speicher, nichts wird gespeichert.
"""
from __future__ import annotations

import time
from contextvars import ContextVar

HERE: ContextVar = ContextVar("ypa_here", default=None)  # aktueller Standort (gerundet), nur für diese Nachricht
SINK: ContextVar = ContextVar("ypa_live_sink", default=None)
STREAM: ContextVar = ContextVar("ypa_live_stream", default=False)  # nur die eigentliche Chat-Antwort wird gestreamt
BOARD: dict = {}
MAX_AGE = 600

# Werkzeug → was in der App steht (Anfang des Namens genügt)
STATUS = [
    (("search", "web", "news", "wiki"), "🔎 Suche im Internet …"),
    (("weather", "wetter"), "🌤️ Hole das Wetter …"),
    (("calendar", "event", "termin"), "📅 Schaue in deinen Kalender …"),
    (("reminder", "todo", "task", "list"), "📝 Schaue in deine Listen …"),
    (("email", "mail", "gmail"), "✉️ Schaue in deine E-Mails …"),
    (("homework", "school", "untis", "stundenplan", "grade"), "🏫 Schaue in die Schul-Daten …"),
    (("memory", "remember", "note"), "🧠 Merke mir das …"),
    (("route", "train", "bahn", "transit", "map", "place"), "🗺️ Suche die Verbindung …"),
    (("light", "alarm"), "💡 Schalte das …"),
    (("image", "photo", "bild"), "🖼️ Schaue mir das Bild an …"),
]


class Sink:
    def __init__(self) -> None:
        self.text = ""
        self.status = ""
        self.at = time.monotonic()

    def add(self, delta: str) -> None:
        if delta:
            self.text += delta
            self.status = ""

    def reset(self) -> None:
        self.text = ""


def open_for(key) -> Sink:
    now = time.monotonic()
    for k in [k for k, s in BOARD.items() if now - s.at > MAX_AGE]:
        BOARD.pop(k, None)
    s = Sink()
    BOARD[key] = s
    SINK.set(s)
    return s


def close(key, s: Sink) -> None:
    if BOARD.get(key) is s:
        BOARD.pop(key, None)
    if SINK.get() is s:
        SINK.set(None)


def view(key) -> dict:
    s = BOARD.get(key)
    return {"text": s.text, "status": s.status, "on": True} if s else {"text": "", "status": "", "on": False}


def delta_fn():
    """Wohin gestreamte Text-Stücke gehen – None, wenn gerade nicht gestreamt wird."""
    s = SINK.get()
    return s.add if s is not None and STREAM.get() else None


def parse_loc(raw: str) -> tuple[float, float] | None:
    """„52.52,13.40“ → auf 2 Stellen (ca. 1 km) gerundet; sonst None."""
    try:
        lat, lon = (float(x) for x in str(raw or "").split(",")[:2])
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return round(lat, 2), round(lon, 2)


def here_block() -> str:
    h = HERE.get()
    if not h:
        return ""
    name = f"{h['name']} " if h.get("name") else ""
    return (f"Aktueller Standort des Nutzers (gerade jetzt, auf ca. 1 km gerundet): {name}({h['lat']}, {h['lon']}). "
            "Für Wetter, „hier“, „in der Nähe“ und Wege ab hier diesen Ort statt des Wohnorts nehmen"
            + (f" (get_weather mit city=\"{h['name']}\")" if h.get("name") else "") + ". Den Standort nicht merken.")


def status_for(names: list[str]) -> str:
    for name in names:
        n = (name or "").lower()
        for keys, text in STATUS:
            if any(k in n for k in keys):
                return text
    return "⚙️ Erledige das …"


def tools_running(names: list[str]) -> None:
    s = SINK.get()
    if s is not None:
        s.reset()
        s.status = status_for(names)
