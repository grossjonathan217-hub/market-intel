"""Automatische Themen-Chats (Tagesupdate, Routinen …) und Symbol für ungelesene Nachrichten."""
import asyncio

from app import agent
from app.db import Store, topic_for
from app.jobs import in_topic
from tests.test_tenants import _owner
from tests.test_extras import _reg


def test_store_topic_chats_and_unread():
    s = Store(":memory:")
    s.add_message("user", "Hallo")
    s.add_message("model", "Hi!")
    cur = s.current_chat()
    assert s.unread() == {}                                     # Bisheriges gilt als gelesen
    with topic_for("tagesupdate"):
        s.add_message("model", "☀️ Guten Morgen – dein Tag")
        s.add_message("model", "Noch was zum Tag")
    with topic_for("boerse"):
        s.add_message("model", "📈 DAX schließt im Plus")
    assert s.current_chat() == cur                              # offenes Gespräch bleibt, wo es ist
    chats = {c["title"]: c for c in s.chats()}
    assert chats["☀️ Tagesupdate"]["unread"] == 2 and chats["📈 Börse & Finanzen"]["unread"] == 1
    assert chats["☀️ Tagesupdate"]["topic"] == "tagesupdate" and chats["Hallo"]["unread"] == 0
    tid = chats["☀️ Tagesupdate"]["chat"]
    with topic_for("tagesupdate"):
        s.add_message("model", "Abendrückblick")
    assert s.unread()[tid] == 3 and s.current_chat() == cur     # gleicher Chat, kein neuer
    s.mark_read(tid)
    assert tid not in s.unread() and sum(s.unread().values()) == 1
    # Themen-Chat löschen: beim nächsten Mal kommt er von selbst wieder
    s.delete_chat(tid)
    with topic_for("tagesupdate"):
        s.add_message("model", "Neuer Tag")
    assert s.unread()[tid] == 1
    # Neuer eigener Chat überschneidet sich nicht mit Themen-Chats
    new = s.new_chat()
    assert new not in (tid, chats["📈 Börse & Finanzen"]["chat"]) and new not in s.unread()


def test_app_unread_badge_and_reading(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "t@example.org", "Tia", "1990-05-01", "privat")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    assert g.get("/app/api/unread").json()["total"] == 0

    async def send():
        await gsvc.wa.send("⏰ Erinnerung: Zahnarzt um 15 Uhr")
    asyncio.run(in_topic(send, "todos")())
    u = g.get("/app/api/unread").json()
    assert u["total"] == 1
    lst = g.get("/app/api/chats").json()
    todo = next(c for c in lst["chats"] if c["auto"])
    assert todo["title"] == "✅ To-dos & Erinnerungen" and todo["unread"] == 1 and lst["current"] != todo["id"]
    r = g.get("/app/api/messages").json()                       # offener Chat: der Themen-Chat zählt weiter
    assert r["unread"] == 1 and not any("Zahnarzt" in m["text"] for m in r["messages"])
    g.post("/app/api/chats/switch", json={"id": todo["id"]})
    assert g.get("/app/api/messages", params={"seen": 0}).json()["unread"] == 1   # im Hintergrund: nicht gelesen
    r = g.get("/app/api/messages").json()                       # sichtbar geöffnet -> gelesen
    assert "Zahnarzt" in r["messages"][-1]["text"] and r["unread"] == 0
    assert g.get("/app/api/unread").json()["total"] == 0


class _LLM:
    async def chat(self, history, text, now):
        return "DAX +0,8 %, wichtigste Nachricht: Zinsentscheid"


def test_routine_gets_own_chat_for_every_account(svc, settings, monkeypatch):
    from app import agent as _ag
    monkeypatch.setattr(_ag, "ROUTINE_SPREAD", 0)
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "r@example.org", "Rob", "1990-05-01", "beruf")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    for s_ in (svc, gsvc):  # Admin und Gast
        r = agent.add_routine(s_, "Abendfazit Börse und wichtigste Finanznachrichten", "21:00", None, "Börse am Abend")
        assert r["chat"] == "🔁 Börse am Abend"
        s_.llm = _LLM()
        row = s_.store.query("SELECT * FROM ai_routines WHERE id = ?", (r["id"],))[0]
        if s_ is svc:
            sent = []

            async def fake_send(text, *a, **kw):
                s_.store.add_message("model", text)
                sent.append(text)
            s_.wa.send = fake_send
        asyncio.run(agent._run_routine(s_, row["prompt"], f"routine:{r['id']}", agent.routine_title(row)))
        chats = {c["title"]: c for c in s_.store.chats()}
        assert chats["🔁 Börse am Abend"]["unread"] == 1
        assert "Zinsentscheid" in chats["🔁 Börse am Abend"]["last"]
    assert any(c["title"] == "🔁 Börse am Abend" and c["unread"] for c in g.get("/app/api/chats").json()["chats"])


def test_background_task_result_in_own_chat(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _reg(owner, "b@example.org", "Ben", "1990-05-01", "privat")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    gsvc.llm = _LLM()
    agent.ensure(gsvc)
    tid = gsvc.store.insert("INSERT INTO bg_tasks(task, status, created) VALUES(?, ?, ?)", ("Recherche", "läuft", "x"))
    asyncio.run(agent._run_background(gsvc, tid, "Recherche"))
    assert any(c["title"] == "🧠 Aufträge" and c["unread"] == 1 for c in gsvc.store.chats())


def test_ai_still_sees_recent_automatic_messages():
    s = Store(":memory:")
    s.add_message("user", "Wie geht's?")
    with topic_for("tagesupdate"):
        s.add_message("model", "☀️ Heute: 15 Uhr Zahnarzt")
    s.add_message("user", "Verschieb den Termin bitte")
    texts = [h["text"] for h in s.history()]
    assert texts == ["Wie geht's?", "☀️ Heute: 15 Uhr Zahnarzt", "Verschieb den Termin bitte"]


def test_old_messages_are_sorted_once():
    from datetime import datetime, timedelta, timezone
    s = Store(":memory:")
    t0 = datetime(2026, 12, 9, 7, 0, tzinfo=timezone.utc)
    rows = [  # (Minuten, Rolle, Text) – alles im alten einen Chat
        (0, "model", "👋 Hallo Jo! Ich bin dein persönlicher Assistent."),
        (1, "user", "hilfe"),
        (2, "model", "Klar, wobei brauchst du Hilfe?"),
        (60, "model", "☀️ *Guten Morgen!* Heute ist Mittwoch"),
        (90, "model", "⏰ *Noch offen:*\n• Buch von Juli Zeh kaufen"),
        (91, "user", "erledigt"),
        (92, "model", "Super, abgehakt ✓"),
        (200, "model", "📈 *Kursalarm:* DAX über 20.000"),
        (300, "model", "🔁 DAX +0,8 %, Zinsentscheid"),
        (400, "model", "🔁 *Erinnerung:* Blumen gießen"),
        (500, "model", "💎 Premium ist aktiv"),
        (600, "model", "🔔 *Seite hat sich geändert:* https://example.org"),
        (700, "model", "Hast du an morgen gedacht?"),
    ]
    for m, role, text in rows:
        s._insert("INSERT INTO messages(ts, role, text, chat) VALUES(?, ?, ?, 0)",
                  ((t0 + timedelta(minutes=m)).isoformat(), role, text))
    assert s.sort_old_into_topics() == 8
    chats = {c["title"]: c for c in s.chats()}
    main = [r["text"] for r in s.query("SELECT text FROM messages WHERE chat = 0 ORDER BY id")]
    assert main == ["👋 Hallo Jo! Ich bin dein persönlicher Assistent.", "hilfe", "Klar, wobei brauchst du Hilfe?",
                    "erledigt", "Super, abgehakt ✓"]                     # Gespräch bleibt zusammen
    assert chats["☀️ Tagesupdate"]["n"] == 1 and chats["✅ To-dos & Erinnerungen"]["n"] == 2
    assert chats["📈 Börse & Finanzen"]["n"] == 1 and chats["🔁 Routinen"]["n"] == 1
    assert chats["💳 Konto & Abo"]["n"] == 1 and chats["👀 Beobachtet"]["n"] == 1
    assert chats["🔔 Mitteilungen"]["n"] == 1
    assert s.unread() == {}                                             # Altes leuchtet nicht rot
    assert s.sort_old_into_topics() == 0                                # nur einmal


def test_resort_fixes_old_misfiles():
    s = Store(":memory:")
    s.add_message("user", "hi")
    with topic_for("licht"):   # so war es beim ersten Umsortieren passiert
        s.add_message("model", "💎 *PREMIUM – bitte innerhalb von 24 h* … Licht 💡 inklusive")
        s.add_message("model", "💡 Licht aus um 23 Uhr")
    s.set("topics_sorted", s._max_id())
    with topic_for("licht"):   # kam nach dem Umsortieren gezielt dort an – bleibt
        s.add_message("model", "💎 nicht verschieben")
    assert s.sort_old_into_topics() == 1
    chats = {c["title"]: c for c in s.chats()}
    assert chats["💳 Konto & Abo"]["n"] == 1 and chats["💡 Licht"]["n"] == 2
    assert s.sort_old_into_topics() == 0


def test_main_chat_sorting_and_search(svc, settings):
    from app.db import main_sort_key
    assert main_sort_key("Erinnere mich morgen an Mathe") == "todos"
    assert main_sort_key("Wann fährt der nächste Bus?") == "unterwegs"
    assert main_sort_key("Ich habe keinen Zugang") is None           # „zug“ nur als ganzes Wort
    assert main_sort_key("Termin morgen und erinnere mich") is None   # zwei Themen -> bleibt im Hauptchat
    owner, _ = _owner(svc, settings)
    main = owner.post("/app/api/chats/main").json()["id"]
    lst = owner.get("/app/api/chats").json()
    assert lst["main"] == main and lst["current"] == main
    s = svc.store
    s.add_message("user", "Wie geht es dir?")
    s.add_message("model", "Gut, danke!")
    s.add_message("user", "Erinnere mich um 17 Uhr an den Einkauf")
    s.add_message("model", "⏰ Erinnerung gesetzt: 17:00 Einkauf")
    s.add_message("user", "Mach das Licht an")
    s.add_message("model", "Licht ist an 💡")
    assert owner.post("/app/api/chats/sort").json()["moved"] == 4
    left = [m["text"] for m in owner.get("/app/api/messages").json()["messages"]]
    assert left == ["Wie geht es dir?", "Gut, danke!"]
    chats = {c["title"]: c for c in owner.get("/app/api/chats").json()["chats"]}
    assert chats["✅ To-dos & Erinnerungen"]["unread"] == 0 and chats["💡 Licht"]["count"] == 2
    assert owner.post("/app/api/chats/sort").json()["moved"] == 0    # schon aufgeräumt
    # Suche über alle Chats
    hits = owner.get("/app/api/search", params={"q": "einkauf"}).json()["hits"]
    assert [h["chat_title"] for h in hits] == ["✅ To-dos & Erinnerungen"] * 2
    assert owner.get("/app/api/search", params={"q": "100%"}).json()["hits"] == []
    assert owner.get("/app/api/search", params={"q": "x"}).json()["hits"] == []
    # nach einem anderen Chat: beim Öffnen wieder im Hauptchat
    owner.post("/app/api/chats/switch", json={"id": chats["💡 Licht"]["id"]})
    assert owner.post("/app/api/chats/main").json()["id"] == main
