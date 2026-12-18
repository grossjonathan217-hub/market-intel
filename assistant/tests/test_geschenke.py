"""Geschenke-Helfer (Premium): Geburtstage aus dem Kalender, Ideen vom Assistenten, wischen = Liste oder weg."""
from datetime import datetime, timedelta

from app import geschenke as G
from app import lists as L
from app import webapp


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    async def chat(self, history, prompt, now):
        self.prompts.append(prompt)
        return self.reply


def test_parse():
    r = G.parse('Hier: [{"emoji":"🎧","titel":"Lautsprecher","warum":"hört Musik","preis":22}, {"titel":""}] fertig')
    assert len(r) == 1 and r[0]["t"] == "Lautsprecher" and r[0]["price"] == 2200
    assert G.parse("kein json") == []


async def test_gifts_flow(svc, monkeypatch):
    now = datetime(2026, 12, 18, 9, 30, tzinfo=svc.settings.tz)
    monkeypatch.setattr(svc, "now", lambda: now)
    svc.calendar.events = [{"uid": "1", "summary": "Geburtstag Mia", "start": now + timedelta(days=14)},
                           {"uid": "2", "summary": "Zahnarzt", "start": now + timedelta(days=2)}]
    svc.store.add_memory("Mia zeichnet gern")
    svc.llm = FakeLLM('[{"emoji":"🎨","titel":"Acrylstifte","warum":"zeichnet","preis":18},'
                      '{"emoji":"📚","titel":"Buch","preis":15}]')
    sent = []

    async def send(t):
        sent.append(t)
    monkeypatch.setattr(svc.wa, "send", send)
    await G.tick(svc, now)
    assert len(sent) == 1 and "Mia" in sent[0] and "14 Tagen" in sent[0] and "2 Geschenk-Ideen" in sent[0]
    assert "zeichnet gern" in svc.llm.prompts[0]
    await G.tick(svc, now + timedelta(hours=1))
    assert len(sent) == 1                                      # nur einmal am Tag
    up = await G.upcoming(svc, now)
    assert [b["name"] for b in up] == ["Mia"] and up[0]["days"] == 14
    assert G.svc_cached(svc, now)[0]["name"] == "Mia"

    G.set_budget(svc, "Mia", "25")
    ideas = G.person(svc, "Mia")["ideas"]
    webapp.ensure(svc)
    L.ensure(svc)
    r = G.take(svc, svc, "", "Mia", ideas[0]["id"])           # → wischen
    lid = G.list_for(svc, "", "Mia")
    assert r["list"] == lid
    d = L.detail(svc, lid, "")
    assert d["kind"] == "geschenk" and [i["text"] for i in d["items"]] == ["Acrylstifte"] and d["items"][0]["price"] == 1800
    G.dismiss(svc, "Mia", ideas[1]["id"])                        # ← wischen
    p = G.person(svc, "Mia")
    assert p["ideas"] == [] and p["dismissed"] == ["Buch"] and p["budget"] == 2500
    await G.run(svc, "Mia")                                      # andere Ideen: alte nicht nochmal
    assert "Buch" in svc.llm.prompts[-1] and "bis 25 €" in svc.llm.prompts[-1]
    assert G.person(svc, "Mia")["run"] is None
