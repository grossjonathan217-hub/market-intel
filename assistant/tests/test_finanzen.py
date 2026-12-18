"""Finanzen (Kontostand, Sparkonten, Belege) + Wunsch-/Geschenklisten."""
import pytest

from app import finanzen as F
from app import lists as L
from app import webapp


def test_cents_parsing():
    assert F.cents("12,50 €") == 1250
    assert F.cents("1.234,5") == 123450
    assert F.cents(3) == 300
    with pytest.raises(ValueError):
        F.cents("abc")


def test_buchen_and_undo(svc):
    F.set_konto(svc, "500")
    s = F.add_spar(svc, "Urlaub", ziel=1000)
    F.buchen(svc, "einkauf", "20,50", "Markt")
    t = F.buchen(svc, "sparen", 100, konto="urlaub")
    d = F.load(svc)
    assert d["konto"] == 50000 - 2050 - 10000 and d["spar"][0]["saldo"] == 10000
    assert F.undo(svc, t["id"])
    d = F.load(svc)
    assert d["spar"][0]["saldo"] == 0 and d["konto"] == 50000 - 2050
    with pytest.raises(LookupError):
        F.buchen(svc, "sparen", 5, konto="gibt es nicht")
    assert s["id"]


def test_one_invest_only(svc):
    F.add_spar(svc, "Depot", invest=True)
    with pytest.raises(ValueError):
        F.add_spar(svc, "Zweites", invest=True)
    F.edit_spar(svc, F.load(svc)["invest"]["id"], name="ETF")
    assert F.load(svc)["invest"]["name"] == "ETF"


def test_view_plan(svc):
    F.set_plan(svc, einnahmen=300, reserve=20)
    F.buchen(svc, "einkauf", 40)
    v = F.view(svc)
    assert v["plan"]["einkauf"] == 4000 and v["frei"] == 30000 - 4000 - 2000


def test_wunsch_lists(svc):
    webapp.ensure(svc)
    L.ensure(svc)
    w = L.create(svc, "", "Weihnachten", "wunsch", budget=50, for_name="x")
    g = L.create(svc, "", "Geschenke Gabi", "geschenk", budget="50", for_name="Gabi")
    L.add_items(svc, w["id"], "", ["Luftmatratze"], price="29,90")
    L.add_items(svc, g["id"], "", ["Buch"], price=12)
    dw, dg = L.detail(svc, w["id"], ""), L.detail(svc, g["id"], "")
    assert dw["summe"] == 2990 and dw["budget"] is None and dw["for_name"] is None
    assert dg["budget"] == 5000 and dg["for_name"] == "Gabi" and dg["summe"] == 1200
    L.set_done(svc, g["id"], "", dg["items"][0]["id"], True)
    assert L.detail(svc, g["id"], "")["gekauft"] == 1200
    ov = {x["name"]: x for x in L.overview(svc, "")}
    assert ov["Weihnachten"]["summe"] == 2990


def test_preise_lernen_und_angebot(svc):
    F.lerne(svc, "Lidl", [{"name": "Milch", "preis": "1,15"}, {"name": "Butter", "preis": 2.5}])
    assert F.schaetze(svc, "Milch")["cents"] == 115
    F.lerne(svc, "Aldi", [{"name": "Milch", "preis": "0,85"}])
    e = F.schaetze(svc, "milch")
    assert e["angebot"] and e["markt"] == "Aldi" and e["cents"] == 85 and e["normal"] == 100
    assert F.schaetze(svc, "Nudeln")["quelle"] == "grob"
    assert F.schaetze(svc, "Raumschiff") is None
    items = [{"text": "Milch", "done": 0}, {"text": "Butter", "done": 0}, {"text": "Xyz", "done": 0}]
    summe, ang = F.liste_schaetzen(svc, items)
    assert summe == 85 + 250 and len(ang) == 1


def test_wish_parse():
    r = F.wish_parse('Hier: [{"name":"Luftmatratze","preis":24.9,"wo":"Amazon"}] fertig')
    assert r[0]["preis"] == 24.9 and F.wish_parse("kein json") == []


def test_regelmaessiges_geld_bucht_selbst(svc, monkeypatch):
    from datetime import datetime, timedelta
    t0 = datetime(2026, 12, 18, 10, 0, tzinfo=svc.settings.tz)
    monkeypatch.setattr(svc, "now", lambda: t0)
    F.set_konto(svc, "100")
    F.set_regel(svc, "taschengeld", "50", "monat", 1)
    F.set_regel(svc, "nebenjob", "40", "woche", 4)            # freitags
    v = F.view(svc)
    assert v["konto"] == 10000 and v["einnahmen"] == 5000 + round(4000 * 52 / 12) and v["einnahmen_auto"]
    assert {r["next"] for r in v["regel"]} == {"2027-01-01", "2026-12-25"}
    monkeypatch.setattr(svc, "now", lambda: t0 + timedelta(days=15))  # 2.1.: Fr 25.12., Fr 1.1., Taschengeld 1.1.
    v = F.view(svc)
    assert v["konto"] == 10000 + 5000 + 2 * 4000
    assert F.view(svc)["konto"] == v["konto"]                  # nicht doppelt
    auto = [t for t in F.load(svc)["tx"] if t.get("quelle") == "regel"]
    assert len(auto) == 3 and auto[0]["auto"]
    rid = v["regel"][0]["id"]
    F.set_regel(svc, rid=rid, delete=True)
    assert len(F.load(svc)["regel"]) == 1
    with pytest.raises(ValueError):
        F.set_regel(svc, "gehalt", "0")
