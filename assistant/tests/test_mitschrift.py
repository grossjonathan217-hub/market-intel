"""Mitschrift (Premium): Stücke abschreiben, zusammenfassen, To-dos übernehmen – Ton wird nicht gespeichert."""
import pytest

from app import main
from app import mitschrift as M


class FakeLLM:
    def __init__(self):
        self.heard = iter(["Heute geht es um Fotosynthese.", "Arbeitsblatt Seite 34 bis Donnerstag."])

    async def transcribe(self, audio, mime):
        return next(self.heard)

    async def chat(self, history, prompt, now):
        assert "Fotosynthese" in prompt and "Seite 34" in prompt
        return ('{"titel": "Bio: Fotosynthese", "zusammenfassung": ["Pflanzen machen aus **Licht** Zucker"], '
                '"todos": ["Arbeitsblatt S. 34 bis Do"]}')


async def test_mitschrift_flow(svc, monkeypatch):
    async def mp3(data, mime):
        return data, "audio/mpeg"
    monkeypatch.setattr(main, "to_mp3", mp3)
    svc.llm = FakeLLM()
    sent = []

    async def send(t):
        sent.append(t)
    monkeypatch.setattr(svc.wa, "send", send)
    n = M.start(svc)
    await M.add_part(svc, n["id"], b"x" * 2000, "audio/mp4")
    await M.add_part(svc, n["id"], b"x" * 500, "audio/mp4")      # zu kurz -> übersprungen
    await M.add_part(svc, n["id"], b"x" * 2000, "audio/mp4")
    assert M.get(svc, n["id"])["parts"] == 2
    await M.finish(svc, n["id"], 23)
    d = M.get(svc, n["id"])
    assert d["state"] == "done" and d["title"] == "Bio: Fotosynthese" and d["min"] == 23
    assert d["todos"] == ["Arbeitsblatt S. 34 bis Do"] and "Fotosynthese" in d["text"]
    assert "audio" not in str(svc.store.get(M.KEY))                 # kein Ton gespeichert
    assert len(sent) == 1 and "1 To-do gefunden" in sent[0]
    with pytest.raises(ValueError):
        await M.add_part(svc, n["id"], b"x" * 2000, "audio/mp4")     # beendet
    M.add_todo(svc, n["id"], 0)
    assert [t["text"] for t in svc.store.open_todos()] == ["Arbeitsblatt S. 34 bis Do"]
    with pytest.raises(ValueError):
        M.add_todo(svc, n["id"], 0)                                   # nicht doppelt
    assert M.overview(svc)[0]["todos"] == 1 and "text" not in M.overview(svc)[0]
    M.delete(svc, n["id"])
    assert M.overview(svc) == []


def test_parse():
    assert M.parse("kein json") == {"title": "", "sum": [], "todos": []}
    assert M.parse('x {"titel":"A","zusammenfassung":["b"],"todos":[]} y')["sum"] == ["b"]
