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


def test_routine_gets_own_chat_for_every_account(svc, settings):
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
