"""Tests: Dateien, Routinen, Hintergrund-Aufträge, Beobachtungen, Webseiten, Diagramme, E-Mail, freie Zeit."""
import asyncio
import json
import shutil
from datetime import datetime, timedelta

import httpx
import pytest

from app import agent, files
from app.tools import ToolRunner
from app.telegram import parse_update


def test_files_roundtrip():
    for kind, spec in [("docx", {"title": "Bio", "sections": [{"heading": "Zelle", "paragraphs": ["Größe"]}]}),
                       ("pptx", {"title": "Referat", "slides": [{"title": "Folie", "bullets": ["a"], "notes": "n"}]}),
                       ("xlsx", {"sheets": [{"name": "Noten", "rows": [["Fach", "Note"], ["Mathe", 2]]}]})]:
        data, name, mime = files.render(kind, spec, "T")
        assert name.endswith(kind) and files.kind_of(mime, name) == kind
        text = files.read_bytes(data, kind)
        assert ("Größe" in text) or ("Folie" in text) or ("Mathe;2" in text)
    data, name, _ = files.render("pdf", {"title": "Lernzettel äöü", "sections": [{"bullets": ["x" * 300]}]}, "T")
    assert data[:5] == b"%PDF-"
    assert files.kind_of("text/plain", "a.txt") == "text" and files.kind_of("application/zip", "a.zip") is None


def test_parse_update_documents():
    u = {"update_id": 1, "message": {"chat": {"id": 5}, "from": {"id": 5}, "caption": "Korrigier das",
                                     "document": {"file_id": "f", "file_name": "Aufsatz.docx",
                                                  "mime_type": files.MIME["docx"]}}}
    m = parse_update(u)
    assert m["type"] == "document" and m["file_name"] == "Aufsatz.docx" and m["text"] == "Korrigier das"
    v = parse_update({"update_id": 2, "message": {"chat": {"id": 5}, "video": {"file_id": "v"}}})
    assert v["mime"] == "video/mp4"


async def test_create_file_tool(svc):
    sent = []

    class LLM:
        async def json_task(self, instr, material, strong=False):
            assert strong and '"slides"' in instr
            return json.dumps({"title": "Klimawandel", "slides": [{"title": "Ursachen", "bullets": ["CO2"]}]})

    async def send_document(data, filename, mime, caption=""):
        sent.append((filename, len(data)))
        return True
    svc.llm = LLM()
    svc.wa.send_document = send_document
    res = await ToolRunner(svc).run("create_file", {"kind": "pptx", "title": "Referat", "instructions": "5 Folien"})
    assert res["ok"] and sent[0][0] == "Klimawandel.pptx"


async def test_routines_run(svc, berlin, monkeypatch):
    now = berlin(2026, 12, 7, 6, 0)
    monkeypatch.setattr(type(svc), "now", lambda self: now)
    r = agent.add_routine(svc, "Wetter und Termine", "07:00", [0, 2])
    assert r["tage"] == "Mo, Mi" and "07:00" in r["erstes_mal"]
    ran = []

    class LLM:
        async def chat(self, history, msg, now):
            ran.append(msg)
            return "Sonnig, 2 Termine"
    svc.llm = LLM()
    texts = []

    async def send(t):
        texts.append(t)
    svc.wa.send = send
    await agent.routines_tick(svc, berlin(2026, 12, 7, 6, 59))
    await agent.routines_tick(svc, berlin(2026, 12, 7, 7, 0))
    await asyncio.sleep(0.01)
    assert len(ran) == 1 and "AUTOMATISCHER AUFTRAG" in ran[0] and texts == ["🔁 Sonnig, 2 Termine"]
    assert agent.list_routines(svc)[0]["naechstes_mal"].startswith("2026-12-09 07:00")


async def test_background_task(svc):
    class LLM:
        async def chat(self, history, msg, now):
            return "Fertiger Bericht"
    svc.llm = LLM()
    texts = []

    async def send(t):
        texts.append(t)
    svc.wa.send = send
    res = agent.start_background(svc, "Recherchiere Laptops")
    await asyncio.sleep(0.01)
    assert res["ok"] and "Fertiger Bericht" in texts[0]
    assert agent.background_status(svc)[0]["status"] == "fertig"


async def test_watches(svc, berlin, monkeypatch):
    t = {"now": berlin(2026, 12, 7, 10, 0)}
    monkeypatch.setattr(type(svc), "now", lambda self: t["now"])
    pages = iter(["Tickets: ausverkauft", "Tickets: ausverkauft", "Tickets: jetzt verfügbar!"])

    async def fetch(url):
        return {"text": next(pages)}

    class LLM:
        async def json_task(self, instr, material):
            return '{"erfuellt": true, "grund": "Tickets verfügbar"}'
    svc.llm = LLM()
    texts = []

    async def send(x):
        texts.append(x)
    svc.wa.send = send
    agent.add_watch(svc, "https://x.de", "Tickets verfügbar", 15)
    for _ in range(3):
        await agent.job_watches(svc, fetch=fetch)
        t["now"] += timedelta(minutes=20)
    assert len(texts) == 1 and "Es ist so weit" in texts[0]
    assert agent.list_watches(svc) == []


async def test_webpage(svc, tmp_path):
    svc.settings.data_dir = str(tmp_path)

    class LLM:
        async def deep(self, prompt):
            return "Hier:\n```html\n<!DOCTYPE html><html><body>Quiz</body></html>\n```"
    svc.llm = LLM()
    res = await agent.create_page(svc, "Quiz", "Mathe-Quiz")
    slug = res["link"].rsplit("/", 1)[1]
    assert agent.read_page(svc, slug).startswith("<!DOCTYPE html>")
    assert agent.read_page(svc, "../../etc/passwd") is None


@pytest.mark.skipif(not shutil.which("dot"), reason="graphviz fehlt")
async def test_diagram_formula_qr():
    png = await agent.render_dot('digraph { A -> B; A -> C }')
    assert png[:4] == b"\x89PNG"
    assert agent.formula_png(r"\frac{a}{b} = \sqrt{x^2}")[:4] == b"\x89PNG"
    assert agent.qr_png("https://example.org")[:4] == b"\x89PNG"


async def test_currency():
    def handler(req):
        return httpx.Response(200, json={"date": "2026-12-04", "rates": {"EUR": 0.9}})
    res = await agent.convert_currency(100, "usd", "eur", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert res["ergebnis"] == 90.0


async def test_free_slots(svc, berlin):
    d = berlin(2026, 12, 10, 0).date()
    svc.calendar.events.append({"uid": "1", "summary": "Training", "start": berlin(2026, 12, 10, 16),
                                "end": berlin(2026, 12, 10, 18), "all_day": False})
    slots = await agent.free_slots(svc, d, 1, 60, "14:00", "21:00")
    assert [(s["von"], s["bis"]) for s in slots] == [("14:00", "16:00"), ("18:00", "21:00")]


async def test_email_needs_confirmation(svc):
    svc.gmail.user, svc.gmail.password = "me@gmail.com", "pw"
    sent = []
    assert "error" in agent.draft_email(svc, "kein-mail", "a", "b")
    agent.draft_email(svc, "lehrer@schule.de", "Krankmeldung", "Hallo …")
    assert await agent.email_quick(svc, "ok cool") is None
    res = await agent.email_quick(svc, "Senden!", sender=lambda u, p, m: sent.append(m["To"]))
    assert "Verschickt" in res and sent == ["lehrer@schule.de"]
    assert await agent.email_quick(svc, "senden") is None  # Entwurf ist weg


async def test_condense(svc):
    for i in range(50):
        svc.store.add_message("user" if i % 2 == 0 else "model", f"Nachricht {i}")

    class LLM:
        async def summarize(self, instr, material, now):
            assert "Nachricht 0" in material and "Nachricht 49" not in material
            return "- Themen: Test"
    svc.llm = LLM()
    assert await agent.condense_history(svc) == "- Themen: Test"
    assert "Langzeitgedächtnis" in agent.summary_block(svc)
    assert await agent.condense_history(svc) is None


async def test_media_reads_word_file(svc):
    from app.main import Assistant
    data, name, mime = files.render("docx", {"title": "Aufsatz", "sections": [{"paragraphs": ["Ich bin gros."]}]}, "A")

    async def download(fid):
        return data
    svc.wa.download = download
    a = Assistant(svc)
    text, att, voice, err = await a._media({"type": "document", "file_id": "f", "mime": mime, "file_name": name,
                                            "text": "Korrigier das"})
    assert err is None and not att and "Ich bin gros." in text and "Korrigier das" in text
    assert svc.store.query("SELECT title FROM documents")[0]["title"] == name
    _, _, _, err = await a._media({"type": "document", "file_id": "f", "mime": "application/zip", "file_name": "x.zip"})
    assert "Dateiart" in err
