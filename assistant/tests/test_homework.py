from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app import homework
from app.main import speakable

TZ = ZoneInfo("Europe/Berlin")
NOTE = """HA
Mathe S. 45 Nr. 3
Deutsch
Englisch: Vokabeln Unit 4
BWL -
Lebenslauf schreiben
Bewerbung Praktikum
"""


def test_parse_note():
    p = homework.parse_note(NOTE, set(homework.COMMON))
    assert p["homework"] == [{"subject": "Mathe", "task": "S. 45 Nr. 3"}, {"subject": "Englisch", "task": "Vokabeln Unit 4"}]
    assert p["empty"] == ["Deutsch", "BWL"]
    assert p["todos"] == ["Lebenslauf schreiben", "Bewerbung Praktikum"]


def _lesson(d, h, short, long_):
    s = datetime(d.year, d.month, d.day, h, 0, tzinfo=TZ)
    return {"date": d, "start": s, "end": s + timedelta(minutes=45), "subject": short, "subject_long": long_,
            "cancelled": False}


def test_next_lesson_matching():
    d1, d2 = date(2026, 12, 9), date(2026, 12, 10)
    lessons = [_lesson(d1, 8, "E", "Englisch"), _lesson(d2, 9, "M", "Mathematik"), _lesson(d2, 10, "RW", "Rechnungswesen")]
    assert homework.next_lesson(lessons, "Mathe") == d2
    assert homework.next_lesson(lessons, "Englisch") == d1
    assert homework.next_lesson(lessons, "ReWe") == d2
    assert homework.next_lesson(lessons, "Sport") is None


class _Untis:
    configured = True


class _Settings:
    tz = TZ
    todo_nag_minutes = 30


class _FakeStore:
    def __init__(self):
        self.kv, self.todos = {}, {}

    def get(self, k, default=None):
        return self.kv.get(k, default)

    def set(self, k, v):
        self.kv[k] = v

    def add_todo(self, text, due=None, due_time=None, kind=None, subject=None, remind_date=None, next_nag=None):
        i = len(self.todos) + 1
        self.todos[i] = {"id": i, "text": text, "due": due, "kind": kind, "done": 0}
        return i

    def complete_todo(self, i):
        if self.todos[i]["done"]:
            return False
        self.todos[i]["done"] = 1
        return True

    def open_todos(self):
        return [t for t in self.todos.values() if not t["done"]]


class _Svc:
    def __init__(self):
        self.store, self.untis, self.settings = _FakeStore(), _Untis(), _Settings()

    def now(self):
        return datetime(2026, 12, 8, 16, 0, tzinfo=TZ)

    async def lessons(self, d, use_cache=True):
        return [_lesson(d, 9, "M", "Mathematik")] if d == date(2026, 12, 10) else []


async def test_sync_adds_and_completes(monkeypatch):
    monkeypatch.setattr(homework, "initial_nag", lambda *a: None)
    svc = _Svc()
    res = await homework.sync(svc, "HA\nMathe S. 45\nDeutsch\nLebenslauf")
    assert len(res["added"]) == 2 and res["added"][0]["due"] == "2026-12-10"
    assert "bis Do 10.12." in homework.added_message(res)
    res = await homework.sync(svc, "HA\nMathe S. 45\nDeutsch\nLebenslauf")   # gleich -> nichts neu
    assert res["added"] == [] and res["done"] == 0
    res = await homework.sync(svc, "HA\nMathe\nDeutsch\nLebenslauf")         # Mathe erledigt
    assert res["done"] == 1
    assert "Lebenslauf" in homework.overview(svc) and "Mathe" not in homework.overview(svc)


def test_quick_and_speakable():
    assert homework.QUICK.match("was hab ich auf")
    assert speakable("⏰ Wecker *06:50* [hier](https://x.y/z)\n• Mathe") == "Wecker 06:50 hier\nMathe"
