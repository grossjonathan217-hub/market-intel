"""Finanzen: Kontostand, Sparkonten, Belege, Monatsplan – alles im eigenen Tresor des Kontos.

Geld wird in Cent (ganze Zahlen) gespeichert. Es gibt keine Bankverbindung: der Kontostand wird von Hand
eingetragen und durch Belege/Überweisungs-Screenshots (vom Chat ausgelesen) fortgeschrieben.
"""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta

KEY = "fin"
MAX_TX = 300
MAX_SPAR = 12
MAX_CENTS = 100_000_000_00  # 100 Mio. € als Obergrenze
ARTEN = {"beleg": "Beleg", "einkauf": "Einkauf", "sonstiges": "Sonstiges", "sparen": "Sparen", "einnahme": "Einnahme",
         "invest": "Investment"}


def cents(v) -> int:
    """„12,50“ / 12.5 / „12,50 €“ → 1250. Fehler → ValueError."""
    if isinstance(v, str):
        v = re.sub(r"[€\s]", "", v)
        if "," in v:
            v = v.replace(".", "").replace(",", ".")
    try:
        c = round(float(v) * 100)
    except (TypeError, ValueError):
        raise ValueError("Bitte gib einen Betrag als Zahl ein, z. B. 12,50.") from None
    if abs(c) > MAX_CENTS:
        raise ValueError("Der Betrag ist zu groß.")
    return int(c)


def _name(v, default="") -> str:
    return re.sub(r"\s+", " ", str(v or "").strip())[:40] or default


def load(svc) -> dict:
    d = svc.store.get(KEY) or {}
    d.setdefault("konto", 0)
    d.setdefault("einnahmen", 0)
    d.setdefault("reserve", 0)
    d.setdefault("spar", [])
    d.setdefault("invest", None)
    d.setdefault("tx", [])
    d.setdefault("regel", [])
    return d


def save(svc, d: dict) -> None:
    d["tx"] = d["tx"][-MAX_TX:]
    svc.store.set(KEY, d)


def _today(svc) -> date:
    return svc.now().date()


def _month(svc) -> str:
    return _today(svc).isoformat()[:7]


def _konto_obj(d: dict, kid: str) -> dict | None:
    if d.get("invest") and d["invest"]["id"] == kid:
        return d["invest"]
    return next((k for k in d["spar"] if k["id"] == kid), None)


def find_konto(d: dict, ref) -> dict | None:
    """Sparkonto per ID oder Namen (ungefähr) finden."""
    ref = str(ref or "").strip().lower()
    if not ref:
        return None
    alle = d["spar"] + ([d["invest"]] if d.get("invest") else [])
    for k in alle:
        if k["id"] == ref or k["name"].lower() == ref:
            return k
    for k in alle:
        if ref in k["name"].lower() or k["name"].lower() in ref:
            return k
    return None


# --- Konten ---------------------------------------------------------------------------------------------------
def set_konto(svc, betrag) -> None:
    d = load(svc)
    d["konto"] = cents(betrag)
    save(svc, d)


def set_plan(svc, einnahmen=None, reserve=None) -> None:
    d = load(svc)
    if einnahmen is not None:
        d["einnahmen"] = max(0, cents(einnahmen))
    if reserve is not None:
        d["reserve"] = max(0, cents(reserve))
    save(svc, d)


def add_spar(svc, name: str, ziel=None, invest: bool = False, saldo=0) -> dict:
    d = load(svc)
    name = _name(name, "Investment" if invest else "Sparkonto")
    k = {"id": secrets.token_hex(3), "name": name, "saldo": max(0, cents(saldo or 0)),
         "ziel": (max(0, cents(ziel)) or None) if ziel not in (None, "") else None}
    if invest:
        if d.get("invest"):
            raise ValueError("Ein Investment-Konto gibt es schon – du kannst es umbenennen.")
        d["invest"] = k
    else:
        if len(d["spar"]) >= MAX_SPAR:
            raise ValueError(f"Mehr als {MAX_SPAR} Sparkonten gehen nicht.")
        d["spar"].append(k)
    save(svc, d)
    return k


def edit_spar(svc, kid: str, name=None, ziel="-", saldo=None, delete: bool = False) -> None:
    d = load(svc)
    k = _konto_obj(d, kid)
    if not k:
        raise LookupError("Dieses Konto gibt es nicht mehr.")
    if delete:
        if d.get("invest") and d["invest"]["id"] == kid:
            d["invest"] = None
        else:
            d["spar"] = [x for x in d["spar"] if x["id"] != kid]
        d["tx"] = [t for t in d["tx"] if t.get("konto") != kid]
    else:
        if name is not None:
            k["name"] = _name(name, k["name"])
        if ziel != "-":
            k["ziel"] = (max(0, cents(ziel)) or None) if ziel not in (None, "") else None
        if saldo is not None:
            k["saldo"] = max(0, cents(saldo))
    save(svc, d)


# --- Buchungen ------------------------------------------------------------------------------------------------
def buchen(svc, art: str, betrag, text: str = "", konto=None, datum: str | None = None, auto: bool = False,
           quelle: str = "hand") -> dict:
    """art: beleg | einkauf | sonstiges (Ausgabe), sparen (Girokonto → Sparkonto), einnahme."""
    if art not in ARTEN:
        raise ValueError("Unbekannte Art der Buchung.")
    c = abs(cents(betrag))
    if not c:
        raise ValueError("Der Betrag darf nicht 0 sein.")
    d = load(svc)
    try:
        tag = date.fromisoformat(datum) if datum else _today(svc)
    except ValueError:
        tag = _today(svc)
    if tag > _today(svc):
        tag = _today(svc)
    tx = {"id": secrets.token_hex(4), "datum": tag.isoformat(), "art": art, "betrag": c, "text": _name(text, ARTEN[art]),
          "auto": bool(auto), "quelle": quelle}
    if art in ("sparen", "invest"):
        k = find_konto(d, konto)
        if not k:
            raise LookupError("Welches Sparkonto? Lege es unter „Sparen“ erst an.")
        k["saldo"] += c
        d["konto"] -= c
        tx["konto"] = k["id"]
        tx["text"] = f"→ {k['name']}"
    elif art == "einnahme":
        d["konto"] += c
    else:
        d["konto"] -= c
    d["tx"].append(tx)
    save(svc, d)
    return tx


def undo(svc, tid: str) -> bool:
    d = load(svc)
    tx = next((t for t in d["tx"] if t["id"] == tid), None)
    if not tx:
        return False
    if tx["art"] in ("sparen", "invest"):
        k = _konto_obj(d, tx.get("konto") or "")
        if k:
            k["saldo"] = max(0, k["saldo"] - tx["betrag"])
        d["konto"] += tx["betrag"]
    elif tx["art"] == "einnahme":
        d["konto"] -= tx["betrag"]
    else:
        d["konto"] += tx["betrag"]
    d["tx"] = [t for t in d["tx"] if t["id"] != tid]
    save(svc, d)
    return True


# --- Regelmäßiges Geld (Taschengeld, Gehalt, Nebenjob): bucht YPA am Zahltag selbst ----------------------------
REGEL_ARTEN = {"taschengeld": ("🪙", "Taschengeld"), "gehalt": ("💼", "Gehalt"), "nebenjob": ("🧹", "Nebenjob"),
               "sonstiges": ("➕", "Einnahme")}
MAX_REGEL = 8
WT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _zahltage(r: dict, von: date, bis: date) -> list[date]:
    """Alle Zahltage einer Regel im Zeitraum (von, bis] – höchstens 3 (lange nicht geöffnet: nicht alles nachbuchen)."""
    out, t = [], von + timedelta(days=1)
    while t <= bis and len(out) < 3:
        if r["rhythmus"] == "woche":
            if t.weekday() == r["tag"]:
                out.append(t)
        else:
            last = (date(t.year + (t.month == 12), t.month % 12 + 1, 1) - timedelta(days=1)).day
            if t.day == min(r["tag"], last):
                out.append(t)
        t += timedelta(days=1)
    return out


def naechster(r: dict, heute: date) -> date:
    t = heute + timedelta(days=1)
    for _ in range(62):
        if _zahltage(r, t - timedelta(days=1), t):
            return t
        t += timedelta(days=1)
    return heute


def nachbuchen(svc, d: dict | None = None) -> int:
    """Fällige Zahltage seit der letzten Buchung automatisch als Einnahme buchen (beim Öffnen – kein Hintergrund-Takt)."""
    own = d is None
    d = d or load(svc)
    heute, n = _today(svc), 0
    for r in d["regel"]:
        try:
            last = date.fromisoformat(r["last"])
        except (KeyError, ValueError):
            last = heute
        for tag in _zahltage(r, last, heute):
            d["konto"] += r["betrag"]
            d["tx"].append({"id": secrets.token_hex(4), "datum": tag.isoformat(), "art": "einnahme", "betrag": r["betrag"],
                            "text": r["name"], "auto": True, "quelle": "regel", "regel": r["id"]})
            n += 1
        r["last"] = heute.isoformat()
    if n or own:
        save(svc, d)
    return n


def set_regel(svc, art: str = "taschengeld", betrag=None, rhythmus: str = "monat", tag=1, rid: str | None = None,
              name: str = "", delete: bool = False) -> dict:
    d = load(svc)
    nachbuchen(svc, d)
    if rid:
        r = next((x for x in d["regel"] if x["id"] == rid), None)
        if not r:
            raise LookupError("Diesen Eintrag gibt es nicht mehr.")
        if delete:
            d["regel"] = [x for x in d["regel"] if x["id"] != rid]
            save(svc, d)
            return {}
    else:
        if len(d["regel"]) >= MAX_REGEL:
            raise ValueError("Es gehen höchstens 8 regelmäßige Einnahmen.")
        r = {"id": secrets.token_hex(4), "last": _today(svc).isoformat()}
        d["regel"].append(r)
    art = art if art in REGEL_ARTEN else "sonstiges"
    c = abs(cents(betrag))
    if not c:
        raise ValueError("Bitte gib einen Betrag ein.")
    rh = "woche" if rhythmus == "woche" else "monat"
    try:
        t = int(tag)
    except (TypeError, ValueError):
        t = 1
    t = max(0, min(6, t)) if rh == "woche" else max(1, min(31, t))
    r.update({"art": art, "name": _name(name, REGEL_ARTEN[art][1]), "betrag": c, "rhythmus": rh, "tag": t})
    save(svc, d)
    return r


def regel_monat(d: dict) -> int:
    """Einnahmen pro Monat aus den Regeln (Woche × 52 / 12)."""
    return sum(r["betrag"] if r["rhythmus"] == "monat" else round(r["betrag"] * 52 / 12) for r in d["regel"])


def regel_text(r: dict) -> str:
    return f"jeden {WT[r['tag']]}" if r["rhythmus"] == "woche" else f"jeden Monat am {r['tag']}."


# --- Übersicht ------------------------------------------------------------------------------------------------
def view(svc, premium: bool = False) -> dict:
    d = load(svc)
    nachbuchen(svc, d)
    monat = _month(svc)
    tx_m = [t for t in d["tx"] if t["datum"][:7] == monat]
    summe = lambda arten: sum(t["betrag"] for t in tx_m if t["art"] in arten)  # noqa: E731
    abos = {"liste": [], "pro_monat": 0, "pro_jahr": 0}
    if premium:
        from . import planner
        try:
            s = planner.summary(svc)
            lst = [x for x in s["liste"] if x.get("kosten") is not None and x.get("pro_monat")]
            abos = {"liste": lst, "pro_monat": round(sum(x["pro_monat"] for x in lst) * 100),
                    "pro_jahr": round(sum(x["pro_monat"] for x in lst) * 1200)}
        except Exception:  # noqa: BLE001
            pass
    wunsch = 0
    wl = 0
    try:
        from . import lists as L
        from .tenants import _ROOT, folder_of_svc
        root = _ROOT if getattr(svc, "guest", False) else svc
        if root is not None:
            for x in L.overview(root, folder_of_svc(svc)):
                if x["kind"] in ("wunsch", "geschenk"):
                    wl += 1
                    wunsch += x["summe"]
    except Exception:  # noqa: BLE001
        pass
    spar_sum = sum(k["saldo"] for k in d["spar"]) + (d["invest"]["saldo"] if d.get("invest") else 0)
    plan = {"abos": abos["pro_monat"], "einkauf": summe({"einkauf"}), "wuensche": wunsch, "sonstiges": d["reserve"] +
            summe({"sonstiges", "beleg"}), "sparen": summe({"sparen", "invest"})}
    ein = regel_monat(d) or d["einnahmen"]  # mit regelmäßigem Geld rechnet YPA die Einnahmen selbst aus
    frei = ein - sum(plan.values()) if ein else None
    heute = _today(svc)
    regel = [{**r, "e": REGEL_ARTEN[r["art"]][0], "wann": regel_text(r), "next": naechster(r, heute).isoformat()}
             for r in d["regel"]]
    return {"konto": d["konto"], "einnahmen": ein, "einnahmen_auto": bool(d["regel"]), "regel": regel, "reserve": d["reserve"], "monat": monat,
            "frei": frei, "plan": plan, "abos": abos, "wunsch": {"summe": wunsch, "listen": wl},
            "einkauf_monat": plan["einkauf"], "spar": d["spar"], "invest": d.get("invest"), "spar_summe": spar_sum,
            "zuletzt": [t for t in reversed(d["tx"])][:25], "premium": premium}


# --- Preise aus Belegen lernen (Einkaufsliste) ----------------------------------------------------------------
PREISE_KEY = "fin_preise"
# grobe Startwerte (Cent) für typische Haushaltsprodukte, bis Belege echte Preise liefern
BASIS = {"milch": 115, "butter": 245, "brot": 250, "eier": 280, "käse": 220, "nudeln": 125, "reis": 190, "mehl": 100,
         "zucker": 120, "kaffee": 520, "tee": 220, "joghurt": 60, "banane": 25, "bananen": 160, "äpfel": 270,
         "kartoffeln": 250, "zwiebeln": 150, "tomaten": 250, "gurke": 100, "nutella": 300, "müsli": 280, "wasser": 60,
         "saft": 150, "cola": 130, "toilettenpapier": 380, "spülmittel": 130, "shampoo": 200, "zahnpasta": 150,
         "duschgel": 150, "waschmittel": 500, "hähnchen": 500, "hackfleisch": 450, "schokolade": 100, "chips": 180}


def norm(name: str) -> str:
    return re.sub(r"[^a-zäöüß ]", "", str(name or "").lower()).strip()


def _match(preise: dict, n: str) -> dict | None:
    if n in preise:
        return preise[n]
    for k, v in preise.items():
        if k and n and (k in n or n in k):
            return v
    return None


def lerne(svc, markt: str, positionen, datum: str | None = None) -> int:
    """Artikelpreise eines Belegs merken – daraus werden Schätzungen und Angebote."""
    preise = svc.store.get(PREISE_KEY) or {}
    tag = (datum or _today(svc).isoformat())[:10]
    n_ok = 0
    for p in (positionen or [])[:80]:
        try:
            name, c = norm(p.get("name")), abs(cents(p.get("preis")))
        except (AttributeError, ValueError):
            continue
        if not name or not c or c > 100_000:
            continue
        e = preise.setdefault(name, {"name": str(p.get("name"))[:40], "n": 0, "sum": 0})
        prior = e["sum"] / e["n"] if e["n"] else None
        e["n"] += 1
        e["sum"] += c
        e.update(last=c, markt=_name(markt), datum=tag)
        e["angebot"] = bool(prior and c <= prior * 0.85 and e["n"] >= 2)
        n_ok += 1
    if len(preise) > 400:  # Älteste raus
        for k in sorted(preise, key=lambda k: preise[k].get("datum", ""))[:len(preise) - 400]:
            del preise[k]
    svc.store.set(PREISE_KEY, preise)
    return n_ok


def schaetze(svc, text: str) -> dict | None:
    """Geschätzter Preis für einen Artikel: {cents, quelle, markt, angebot, normal}."""
    n = norm(text)
    if not n:
        return None
    e = _match(svc.store.get(PREISE_KEY) or {}, n)
    if e:
        avg = round(e["sum"] / e["n"])
        recent = bool(e.get("angebot")) and (e.get("datum") or "") >= (_today(svc) - timedelta(days=14)).isoformat()
        return {"cents": e["last"] if recent else avg, "quelle": "belege", "n": e["n"], "markt": e.get("markt"),
                "angebot": bool(recent), "normal": avg}
    for k, v in BASIS.items():
        if k in n.split() or k == n:
            return {"cents": v, "quelle": "grob"}
    return None


def liste_schaetzen(svc, items: list[dict]) -> tuple[int, list[dict]]:
    """Schätzungen an Einträge hängen; Summe + Angebote zurück."""
    summe, angebote = 0, []
    for it in items:
        if it.get("done"):
            continue
        est = schaetze(svc, it["text"])
        it["est"] = est
        if est:
            summe += est["cents"]
            if est.get("angebot"):
                angebote.append({"text": it["text"], "markt": est["markt"], "cents": est["cents"], "normal": est["normal"]})
    return summe, angebote


# --- Wünsche: Assistent schätzt Preise im Hintergrund ---------------------------------------------------------------
WISH_KEY, RUN_KEY = "wish_est", "wish_run"


def wish_state(svc) -> tuple[dict, dict]:
    return svc.store.get(WISH_KEY) or {}, svc.store.get(RUN_KEY) or {}


def wish_running(svc, lid: int) -> bool:
    t = (svc.store.get(RUN_KEY) or {}).get(str(lid))
    if not t:
        return False
    try:
        return (svc.now() - datetime.fromisoformat(t)).total_seconds() < 600
    except ValueError:
        return False


def wish_prompt(names: list[str]) -> str:
    return ("Recherchiere im Internet (web_search) aktuelle Preise für diese Wünsche in Deutschland. Antworte NUR mit "
            "einem JSON-Array, ohne weiteren Text: [{\"name\": \"…\", \"preis\": 29.9, \"wo\": \"Shop, wo es "
            "gerade am günstigsten ist\", \"hinweis\": \"z. B. gerade im Angebot, sonst ca. …\"}]. preis = "
            "günstigster aktueller Preis in Euro (Zahl), bei Unsicherheit eine Schätzung. Wünsche: " + "; ".join(names))


def wish_parse(text: str) -> list[dict]:
    import json
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except ValueError:
        return []
    return [a for a in arr if isinstance(a, dict)]


async def wish_run(svc, root, lid: int, me: str) -> None:
    import logging

    from . import lists as L
    from . import load
    log = logging.getLogger(__name__)
    run = svc.store.get(RUN_KEY) or {}
    run[str(lid)] = svc.now().isoformat()
    svc.store.set(RUN_KEY, run)
    try:
        d = L.detail(root, lid, me)
        todo = [i for i in d["items"] if not i["done"]][:15]
        if todo:
            async with load.guest_slot(svc):
                reply = await svc.llm.chat([], wish_prompt([i["text"] for i in todo]), svc.now())
            est = svc.store.get(WISH_KEY) or {}
            byname = {norm(a.get("name")): a for a in wish_parse(reply)}
            for i in todo:
                a = byname.get(norm(i["text"])) or next((v for k, v in byname.items() if k and (k in norm(i["text"]) or norm(i["text"]) in k)), None)
                if not a:
                    continue
                try:
                    c = abs(cents(a.get("preis")))
                except ValueError:
                    continue
                if c:
                    est[str(i["id"])] = {"cents": c, "wo": str(a.get("wo") or "")[:60], "hinweis": str(a.get("hinweis") or "")[:120],
                                         "datum": _today(svc).isoformat()}
            svc.store.set(WISH_KEY, est)
    except Exception:  # noqa: BLE001
        log.exception("Wunsch-Preise fehlgeschlagen")
    finally:
        run = svc.store.get(RUN_KEY) or {}
        run.pop(str(lid), None)
        svc.store.set(RUN_KEY, run)


def block(svc) -> str:
    """Hinweis für den Chat „Finanzen“."""
    d = load(svc)
    nachbuchen(svc, d)
    namen = ", ".join(k["name"] for k in d["spar"] + ([d["invest"]] if d.get("invest") else [])) or "noch keine"
    return ("Du bist gerade im Chat „Beleg oder Überweisung“. Schickt der Nutzer ein Foto eines Kassenbons/Belegs oder "
            "einen Screenshot einer Banküberweisung, lies Betrag, Datum und Zweck genau ab und rufe fin_buchen auf. "
            "Beleg/Kassenzettel: art=einkauf (Lebensmittel/Drogerie) sonst art=beleg. Überweisung AUF ein Sparkonto des "
            f"Nutzers (seine Sparkonten: {namen}): art=sparen und konto=Name; ist das Konto unklar, frag nach. "
            "Hat der Beleg einzelne Artikel, gib sie als positionen (name, preis) und den Markt mit – daraus lernt YPA "
            "Preise für die Einkaufsliste. Eingegangenes Geld: art=einnahme. Bestätige danach kurz, was gebucht wurde. Ist ein Betrag nicht sicher "
            "lesbar, frag nach statt zu raten. Gebuchtes kann der Nutzer in der App unter Finanzen → Beleg wieder löschen.")
