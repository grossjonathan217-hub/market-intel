"""Geteilte Listen + Rezeptsammlung."""
import asyncio

import pytest

from app import lists as L
from app import rezepte, webapp

A, B, C = "", "a" * 24, "b" * 24  # Admin + zwei Konten


@pytest.fixture
def root(svc):
    webapp.ensure(svc)
    for f, n in ((B, "Lena Test"), (C, "Mia Test")):
        svc.store.insert("INSERT INTO app_users(name, created, folder) VALUES(?, ?, ?)", (n, "2026-01-01", f))
    L.ensure(svc)
    return svc


def test_create_share_join_and_rights(root):
    lst = L.create(root, A, "Einkauf Familie", "einkauf")
    lid = lst["id"]
    with pytest.raises(LookupError):
        L.detail(root, lid, B)  # nicht Mitglied → kein Zugriff
    inv = L.invite(root, lid, A)
    assert L.invite(root, lid, A)["code"] == inv["code"]  # gleicher Code solange gültig
    assert L.join(root, inv["code"].lower().replace("-", ""), B)["schon"] is False
    assert L.join(root, inv["code"], B)["schon"] is True
    with pytest.raises(ValueError):
        L.join(root, "XXX-YYY", C)
    L.add_items(root, lid, B, ["Milch", "milch", "Eier"])  # doppelte werden übersprungen
    d = L.detail(root, lid, A)
    assert [i["text"] for i in d["items"]] == ["Milch", "Eier"] and d["items"][0]["von"] == "Lena"
    ov = L.overview(root, B)
    assert ov[0]["open"] == 2 and ov[0]["shared"] and ov[0]["members"][0]["name"] == "Admin"
    with pytest.raises(PermissionError):
        L.remove_member(root, lid, B, A)
    assert L.delete_or_leave(root, lid, B) == "left" and not L.has_any(root, B)
    assert L.delete_or_leave(root, lid, A) == "deleted" and not L.my_lists(root, A)


def test_done_assign_and_notify(root, monkeypatch):
    sent = []

    async def fake_push(r, folder, title, text):
        sent.append((folder, text))
    monkeypatch.setattr(L, "_push", fake_push)
    lid = L.create(root, A, "Bio-Projekt", "todo")["id"]
    L.join(root, L.invite(root, lid, A)["code"], B)
    L.join(root, L.invite(root, lid, A)["code"], C)
    ids = L.add_items(root, lid, A, ["Plakat", "Vortrag"])

    async def run():
        # „Nur Wichtiges“: normale Änderung → keine Mitteilung, Zuteilen → nur an die Person
        assert L.notify(root, lid, A, "aenderung", "x") == []
        it = L.edit_item(root, lid, A, ids[0], assignee=B, due="2026-12-16")
        assert it["new_assignee"] == B
        assert L.notify(root, lid, A, "zugeteilt", "zugeteilt", to=[B]) == [B]
        L.set_notify(root, lid, A, "alle")
        assert sorted(L.notify(root, lid, A, "aenderung", "neu")) == sorted([B, C])
        assert L.set_done(root, lid, B, ids[0], True) is False
        assert L.set_done(root, lid, C, ids[1], True) is True  # alles erledigt
        await asyncio.sleep(0)
    asyncio.run(run())
    assert (B, "zugeteilt") in sent
    d = L.detail(root, lid, B)
    assert d["items"][0]["zustaendig"] == "du" or d["items"][1]["zustaendig"] == "du"
    with pytest.raises(ValueError):
        L.edit_item(root, lid, A, ids[0], assignee="c" * 24)
    assert L.clear_done(root, lid, A) == 2
    L.add_items(root, lid, A, ['x', 'y'])
    assert L.clear_all(root, lid, A) == 2 and not L.detail(root, lid, A)['items']


def test_find_list_by_name(root):
    L.create(root, A, "Einkauf Familie", "einkauf")
    L.create(root, A, "Klassenfahrt", "frei")
    assert L.find_list(root, A, "klassenfahrt")["name"] == "Klassenfahrt"
    assert L.find_list(root, A, None, "einkauf")["name"] == "Einkauf Familie"
    assert L.find_list(root, A, "die Familien-Einkaufsliste")["name"] == "Einkauf Familie"


def test_recipes_search_and_chat_request():
    assert rezepte.find("Lasagne")["slug"] == "lasagne"
    assert rezepte.find("kuchen") is None
    assert rezepte.match_request("Rezept für Pfannkuchen")["slug"] == "pfannkuchen"
    assert rezepte.match_request("Wie mache ich Kaiserschmarrn?")["slug"] == "kaiserschmarrn"
    assert rezepte.match_request("Gib mir ein Rezept für Spaghetti Bolognese bitte")["slug"] == "spaghetti-bolognese"
    assert rezepte.match_request("Erinner mich an das Rezept") is None
    r = rezepte.full(rezepte.DISHES["lasagne"])
    assert r["zutaten"][0]["vorrat"] is False and "chefkoch.de" in r["chefkoch"]
    assert all("Salz" not in x for x in rezepte.shopping_items(rezepte.DISHES["lasagne"]))
    assert len(rezepte.R) >= 40 and len({x["slug"] for x in rezepte.R}) == len(rezepte.R)
    assert "[[rezept:lasagne|" in rezepte.chat_text(rezepte.DISHES["lasagne"])


def test_chat_tools_use_shared_list(root):
    from app.tools import ToolRunner
    lid = L.create(root, A, "Einkauf Familie", "einkauf")["id"]
    run = ToolRunner(root)
    res = asyncio.run(run.t_add_list_item("einkauf", "Milch, Eier und Brot"))
    assert res["liste"] == "Einkauf Familie" and res["hinzugefuegt"] == 3
    res = asyncio.run(run.t_add_recipe_to_list("Pfannkuchen"))
    assert res["ok"] and "Milch (500 ml)" in res["zutaten"]
    got = asyncio.run(run.t_get_list("einkauf"))
    assert {"Milch", "Eier", "Brot"} <= {i["text"] for i in got["offen"]}
    assert asyncio.run(run.t_lists_overview())["listen"][0]["name"] == "Einkauf Familie"
    assert L.detail(root, lid, A)["open"] >= 5
