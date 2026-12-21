"""Erinnerungen ohne KI: anlegen per Satz, Knöpfe „Erledigt“/„In 10 Min nochmal“, zählen nicht als Nachricht."""
import pytest

from app import reminders
from tests.test_features import MON, Sink  # noqa: F401
from tests.test_tenants import _guest, _owner


@pytest.fixture
def out(svc):
    svc.wa = Sink()
    return svc.wa


@pytest.mark.parametrize("text,subj,when,repeat", [
    ("Erinnere mich morgen um 8 an Mathe", "Mathe", "2026-12-08 08:00", "none"),
    ("erinnere mich in 20 Minuten an die Wäsche", "Wäsche", "2026-12-07 15:20", "none"),
    ("Erinnere mich jeden Montag um 7 an den Müll", "Müll", "2026-12-14 07:00", "weekly"),
    ("Erinnere mich an Oma anrufen am Freitag um 18 Uhr", "Oma anrufen", "2026-12-11 18:00", "none"),
    ("erinner mich um 17:30 daran, dass ich Brot kaufe", "Brot kaufe", "2026-12-07 17:30", "none"),
    ("erinnere mich werktags um 6:45 an Tabletten", "Tabletten", "2026-12-08 06:45", "weekdays"),
    ("Erinnere mich am 24.12. um 10 Uhr an Geschenke", "Geschenke", "2026-12-24 10:00", "none"),
    ("Erinnere mich in einer halben Stunde an Tee", "Tee", "2026-12-07 15:30", "none"),
    ("erinnere mich täglich um 21 Uhr an Zähne putzen", "Zähne putzen", "2026-12-07 21:00", "daily"),
])
def test_parse_quick(berlin, text, subj, when, repeat):
    r = reminders.parse_quick(text, berlin(*MON, 15, 0))
    assert r and r[0] == subj and f"{r[1]:%Y-%m-%d %H:%M}" == when and r[2] == repeat


@pytest.mark.parametrize("text", ["Erinnere mich an Mathe", "Erinnere mich heute um 9 an X",
                                  "Erinnere mich bitte morgen an das Training", "Wie spät ist es?",
                                  "erinnere mich in 500 Tagen an X", "Erinnere mich morgen um 8 und um 9 an X"])
def test_unclear_goes_to_ai(berlin, text):
    assert reminders.parse_quick(text, berlin(*MON, 15, 0)) is None


async def test_buttons_after_reminder(svc, out, berlin, monkeypatch):
    t = berlin(*MON, 12, 0)
    reminders.add_reminder(svc, "Wäsche aufhängen", t)
    await reminders.reminders_tick(svc, t)
    assert "Wäsche aufhängen" in out.texts[-1]
    later = berlin(*MON, 12, 3)
    assert "10 Minuten" in reminders.quick_answer(svc, "⏰ In 10 Min nochmal", later)
    again = [r for r in reminders.list_reminders(svc) if r["text"] == "Wäsche aufhängen"]
    assert again and again[0]["next"] == "07.12.2026 12:13"
    await reminders.reminders_tick(svc, berlin(*MON, 12, 13))
    assert reminders.quick_answer(svc, "✅ Erledigt", berlin(*MON, 12, 14)).startswith("👍")
    assert reminders.quick_answer(svc, "✅ Erledigt", berlin(*MON, 12, 15)) is None  # schon beantwortet


def test_buttons_are_stored_for_the_app(svc):
    from app.tenants import GuestMessenger
    import asyncio
    asyncio.run(GuestMessenger(svc.store).send_buttons("⏰ *Erinnerung:* Test", reminders.REM_BUTTONS))
    last = svc.store.query("SELECT text FROM messages ORDER BY id DESC LIMIT 1")[0]["text"]
    assert last.endswith("[[Knöpfe: ✅ Erledigt | ⏰ In 10 Min nochmal]]")


def test_quick_reminder_in_chat_costs_no_message(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "q@example.org", "Quinn")
    used = g.get("/app/api/me").json()["limit"]["used"]
    r = g.post("/app/api/chat", data={"text": "Erinnere mich morgen um 8 an Mathe"}).json()
    assert r["reply"].startswith("⏰ Mach ich: *Mathe*") and r.get("free")
    assert r["limit"]["used"] == used
    # auch wenn das Tageslimit erreicht ist
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    lim = r["limit"]["limit"]
    gsvc.store.set("daily_msgs", {gsvc.now().date().isoformat(): lim})
    r = g.post("/app/api/chat", data={"text": "Erinnere mich in 20 Minuten an Tee"}).json()
    assert r["reply"].startswith("⏰ Mach ich: *Tee*") and r["limit"]["used"] == lim
    r = g.post("/app/api/chat", data={"text": "Erzähl mir was"}).json()
    assert "alle" in r["reply"] and "Nachrichten genutzt" in r["reply"]
