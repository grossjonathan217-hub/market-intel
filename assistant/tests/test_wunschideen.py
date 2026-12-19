"""Wunschliste: Ideen vom Assistenten (Interessen & Hobbys), übernehmen/wegtippen; Gerichte nur beim Einkauf."""
import asyncio

from app import wunschideen as W
from tests.test_tenants import _guest, _owner


def test_parse_and_take(svc):
    arr = W.parse('Hier: [{"emoji":"⚽","titel":"Fußball","warum":"du spielst im Verein","preis":24.9},{"titel":""}]')
    assert len(arr) == 1 and arr[0]["price"] == 2490
    svc.store.set(W.KEY, {"ideas": arr, "dismissed": [], "at": svc.now().isoformat()})
    assert W.take(svc, arr[0]["id"])["t"] == "Fußball"
    assert W.state(svc)["ideas"] == [] and "Fußball" in W.state(svc)["dismissed"]


def test_wish_ideas_via_api(svc, settings):
    owner, _ = _owner(svc, settings)
    g = _guest(owner.app, owner.post("/app/api/invite").json()["code"], "w@example.org", "Wiebke")
    gsvc, _ = svc.tenants.get(g.get("/app/api/me").json()["user_id"])
    prompts = []

    async def chat(hist, prompt, now, *a, **k):
        prompts.append(prompt)
        return '[{"emoji":"🎸","titel":"Gitarrensaiten","warum":"du spielst Gitarre","preis":12}]'
    gsvc.llm.chat = chat
    gsvc.store.add_memory("Spielt Gitarre in einer Band")
    L = g.get("/app/api/lists").json()
    ein = L["lists"][0]
    assert ein["kind"] == "einkauf"
    assert "favs" in g.get(f"/app/api/lists/{ein['id']}").json()
    wid = g.post("/app/api/lists", json={"create": {"kind": "wunsch"}}).json()["list"]["id"]
    d = g.get(f"/app/api/lists/{wid}").json()
    assert d["favs"] == [] and d["ideen_laeuft"] and not d["can_rename"]   # keine Gerichte, Suche läuft
    asyncio.run(W.run(gsvc))
    assert "Gitarre" in prompts[-1]
    d = g.get(f"/app/api/lists/{wid}").json()
    idea = d["ideen"][0]
    assert g.post(f"/app/api/lists/{wid}/ideas", json={"take": idea["id"]}).json()["ok"]
    d = g.get(f"/app/api/lists/{wid}").json()
    assert d["items"][0]["text"] == "Gitarrensaiten" and d["items"][0]["price"] == 1200 and not d["ideen"]
