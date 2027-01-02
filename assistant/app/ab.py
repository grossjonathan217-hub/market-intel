"""A nach B: Verbindungen suchen (Fahrplan der Deutschen Bahn) und unterwegs begleiten.

Begleiten = YPA schickt zur richtigen Zeit Mitteilungen: Zeit zu gehen, Gleis, Umstieg (mit Gleiswechsel und
Umstiegszeit), Frage „Bist du drin?“, Verspätungen. Die Fahrt wird alle 2 Minuten mit dem aktuellen Stand
der Bahn abgeglichen. Läuft ohne KI.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

log = logging.getLogger(__name__)

TRIP = "ab_trip"
FAVS = "ab_favs"
LAST = "ab_last"
LEAVE_MIN = 12          # so viele Minuten vor Abfahrt: „Zeit zu gehen“
OFF_MIN = 3             # so viele Minuten vor Ankunft: „Gleich aussteigen“
ASK_MIN = 2             # so viele Minuten nach Abfahrt: „Bist du drin?“
REFRESH_S = 120
PRODUCT = {"bus": "bus", "tram": "tram", "subway": "u", "suburban": "s", "regional": "re", "regionalExpress": "re",
           "national": "ice", "nationalExpress": "ice", "ferry": "ferry", "taxi": "bus"}


def _t(iso: str | None, tz) -> datetime | None:
    if not iso:
        return None
    t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return t.astimezone(tz) if tz else t


def _hm(t: datetime | None) -> str:
    return f"{t:%H:%M}" if t else ""


def _plat(x) -> str:
    return str(x or "").strip()


def simplify(journeys: list[dict], tz) -> list[dict]:
    """Bahn-Antwort -> schlankes Format für die App (Zeiten als HH:MM und ISO, Umstiege fertig berechnet)."""
    out = []
    for j in journeys or []:
        legs, walk_before = [], 0
        for lg in j.get("legs") or []:
            dep, arr = _t(lg.get("departure") or lg.get("plannedDeparture"), tz), _t(lg.get("arrival") or lg.get("plannedArrival"), tz)
            if lg.get("walking"):
                if dep and arr:
                    walk_before += max(0, round((arr - dep).total_seconds() / 60))
                if not legs and dep and arr:  # Fußweg ganz am Anfang mitzählen
                    legs.append({"walk": True, "min": max(1, round((arr - dep).total_seconds() / 60)),
                                 "from": (lg.get("origin") or {}).get("name", ""), "to": (lg.get("destination") or {}).get("name", ""),
                                 "dep": _hm(dep), "arr": _hm(arr), "dep_iso": dep.isoformat(), "arr_iso": arr.isoformat()})
                    walk_before = 0
                continue
            line = lg.get("line") or {}
            pdep, parr = _t(lg.get("plannedDeparture"), tz), _t(lg.get("plannedArrival"), tz)
            legs.append({
                "walk": False, "line": line.get("name") or "?", "kind": PRODUCT.get(line.get("product") or "", "bus"),
                "dir": lg.get("direction") or "",
                "from": (lg.get("origin") or {}).get("name", ""), "to": (lg.get("destination") or {}).get("name", ""),
                "dep": _hm(dep), "arr": _hm(arr), "dep_iso": dep.isoformat() if dep else "", "arr_iso": arr.isoformat() if arr else "",
                "dep_late": max(0, round((dep - pdep).total_seconds() / 60)) if dep and pdep else 0,
                "arr_late": max(0, round((arr - parr).total_seconds() / 60)) if arr and parr else 0,
                "dep_pl": _plat(lg.get("departurePlatform") or lg.get("plannedDeparturePlatform")),
                "arr_pl": _plat(lg.get("arrivalPlatform") or lg.get("plannedArrivalPlatform")),
                "pl_changed": bool(lg.get("departurePlatform") and lg.get("plannedDeparturePlatform")
                                   and lg.get("departurePlatform") != lg.get("plannedDeparturePlatform")),
                "cancelled": bool(lg.get("cancelled")), "walk_before": walk_before})
            walk_before = 0
        rides = [x for x in legs if not x["walk"]]
        if not rides:
            continue
        transfers = []
        for a, b in zip(rides, rides[1:]):
            ta, tb = _t(a["arr_iso"], tz), _t(b["dep_iso"], tz)
            transfers.append({"at": a["to"], "min": max(0, round((tb - ta).total_seconds() / 60)) if ta and tb else None,
                              "from_pl": a["arr_pl"], "to_pl": b["dep_pl"], "walk": b["walk_before"] or None,
                              "same_stop": a["to"] == b["from"], "to_stop": b["from"]})
        first, last = legs[0], rides[-1]
        t0, t1 = _t(first["dep_iso"], tz), _t(last["arr_iso"], tz)
        out.append({"dep": first["dep"], "arr": last["arr"], "dep_iso": first["dep_iso"], "arr_iso": last["arr_iso"],
                    "min": round((t1 - t0).total_seconds() / 60) if t0 and t1 else None, "changes": len(rides) - 1,
                    "late": max([x["dep_late"] for x in rides] + [x["arr_late"] for x in rides] + [0]),
                    "cancelled": any(x["cancelled"] for x in rides),
                    "tight": min([x["min"] for x in transfers if x["min"] is not None] or [99]) < 4,
                    "legs": legs, "transfers": transfers, "refresh": j.get("refreshToken") or ""})
    return out


def places(svc) -> list[dict]:
    """Schnellwahl: Zuhause und Schule/Arbeit aus der Einrichtung + selbst gemerkte Ziele."""
    from . import about
    s, out = svc.settings, about.places(svc)
    have = {x["stop"] for x in out} | {x["k"] for x in out}
    if getattr(s, "home_stop", "") and "home" not in have and s.home_stop not in have:
        out.append({"k": "home", "e": "🏠", "name": "Zuhause", "stop": s.home_stop})
    if getattr(s, "school_stop", "") and "school" not in have and s.school_stop not in have:
        out.append({"k": "school", "e": "🏫", "name": "Schule", "stop": s.school_stop})
    for f in svc.store.get(FAVS) or []:
        out.append({"k": f["stop"], "e": f.get("e") or "📍", "name": f["name"], "stop": f["stop"], "sn": f.get("sn") or "", "fav": True})
    return out


def add_fav(svc, name: str, stop: str, emoji: str = "📍", stop_name: str = "") -> None:
    name, stop = (name or "").strip()[:24], (stop or "").strip()[:80]
    if not name or not stop:
        raise ValueError("Name und Haltestelle angeben.")
    favs = [f for f in (svc.store.get(FAVS) or []) if f["name"].lower() != name.lower()]
    favs.append({"name": name, "stop": stop, "e": (emoji or "📍")[:4], "sn": (stop_name or "").strip()[:80]})
    svc.store.set(FAVS, favs[-8:])


def del_fav(svc, name: str) -> None:
    svc.store.set(FAVS, [f for f in (svc.store.get(FAVS) or []) if f["name"] != name])


async def stops(svc, q: str) -> list[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    return await svc.transit.find_stops(q[:60])


def _plain(svc, stop_: str, name: str) -> str:
    """Suchtext für die Ausweichquelle. Eigene Namen wie „Zuhause“ oder „Training“ sind keine Haltestellen –
    danach gesucht käme irgendein Ort in einer fremden Stadt heraus."""
    if not stop_.isdigit():
        return stop_
    for p in places(svc):
        if p["stop"] == stop_ and p["name"] == name:
            if p.get("sn") and not p["sn"].isdigit():
                return p["sn"]
            raise ValueError(f"Der Fahrplan für „{name}“ ist gerade nicht erreichbar. Tippe die Haltestelle mit Stadt ein oder versuch es gleich nochmal.")
    if not name or name.isdigit():
        raise ValueError("Der Fahrplan ist gerade nicht erreichbar. Versuch es gleich nochmal.")
    return name


async def search(svc, frm: str, to: str, when: datetime | None = None, arrive: bool = False,
                 frm_name: str = "", to_name: str = "", frm_geo: str = "") -> dict:
    frm, to = (frm or "").strip(), (to or "").strip()
    if not frm:
        from . import about
        frm = about.get(svc)["home1"]["stop"] or getattr(svc.settings, "home_stop", "") or ""
    if not frm or not to:
        raise ValueError("Start und Ziel angeben." if frm else "Von wo fährst du los? Trag unter Einrichtung → Wohnort deine Haltestelle ein.")
    T = svc.transit
    try:
        js = await T._db_journeys(frm, to, when, arrive, 5) if hasattr(T, "_db_journeys") else await T.journeys(frm, to, when, arrive, 5)
    except Exception:  # noqa: BLE001 – DB streikt: freie Ausweichquelle, mit Namen statt IDs
        if getattr(T, "fallback", None) is None:
            raise
        js = await T.fallback.journeys(frm_geo or _plain(svc, frm, frm_name), _plain(svc, to, to_name), when, arrive, 5)
    res = simplify(js, svc.settings.tz)
    svc.store.set(LAST, {"from": "" if frm.startswith("geo:") else frm, "to": "" if to.startswith("geo:") else to,  # Standort nie speichern
                          "from_name": frm_name, "to_name": to_name})
    return {"journeys": res}


# --- Begleiten ---------------------------------------------------------------------------------------
def start(svc, journey: dict, to_name: str = "") -> dict:
    if not isinstance(journey, dict) or not journey.get("legs") or len(journey["legs"]) > 15 or len(str(journey)) > 30000:
        raise ValueError("Keine Verbindung gewählt.")
    trip = {"j": journey, "to_name": to_name or journey["legs"][-1]["to"], "sent": [], "in": [], "ask": None,
            "started": svc.now().isoformat(), "checked": svc.now().isoformat()}
    svc.store.set(TRIP, trip)
    return trip


def stop(svc) -> None:
    svc.store.set(TRIP, None)


def confirm(svc, idx: int, inside: bool = True) -> dict | None:
    trip = svc.store.get(TRIP)
    if not trip:
        return None
    if inside and idx not in trip["in"]:
        trip["in"].append(idx)
    trip["ask"] = None
    svc.store.set(TRIP, trip)
    return trip


def _rides(trip: dict) -> list[tuple[int, dict]]:
    return [(i, x) for i, x in enumerate(trip["j"]["legs"]) if not x["walk"]]


def status(svc, now: datetime | None = None) -> dict | None:
    """Was gerade dran ist – für die Ansicht „Unterwegs“."""
    trip = svc.store.get(TRIP)
    if not trip:
        return None
    now, tz = now or svc.now(), svc.settings.tz
    rides = _rides(trip)
    step = {"kind": "ende", "title": f"Angekommen in {trip['j']['legs'][-1]['to']} 🎉"}
    for n, (i, x) in enumerate(rides):
        dep, arr = _t(x["dep_iso"], tz), _t(x["arr_iso"], tz)
        if dep and now < dep:
            mins = max(0, round((dep - now).total_seconds() / 60))
            tr = trip["j"]["transfers"][n - 1] if n else None
            step = {"kind": "umstieg" if tr else "abfahrt", "leg": i, "in": mins,
                    "title": f"Umsteigen in {x['line']}" if tr else f"Einsteigen in {x['line']}",
                    "at": x["from"], "pl": x["dep_pl"], "from_pl": tr["from_pl"] if tr else "", "walk": tr["walk"] if tr else None,
                    "wait": tr["min"] if tr else None, "late": x["dep_late"], "cancelled": x["cancelled"], "line": x["line"]}
            break
        if arr and now < arr:
            mins = max(0, round((arr - now).total_seconds() / 60))
            nxt = trip["j"]["transfers"][n] if n < len(trip["j"]["transfers"]) else None
            step = {"kind": "fahrt", "leg": i, "in": mins, "title": f"Im {x['line']} bis {x['to']}", "at": x["to"],
                    "pl": nxt["to_pl"] if nxt else "", "from_pl": x["arr_pl"], "next": rides[n + 1][1]["line"] if nxt else "",
                    "wait": nxt["min"] if nxt else None, "walk": nxt["walk"] if nxt else None, "late": x["arr_late"], "line": x["line"]}
            break
    return {"trip": trip["j"], "to_name": trip["to_name"], "in": trip["in"], "ask": trip["ask"], "step": step}


async def _refresh(svc, trip: dict, now: datetime) -> list[str]:
    """Aktuellen Stand der Bahn holen; Meldungen bei neuen Verspätungen, Gleiswechseln, Ausfällen, knappen Umstiegen."""
    tok = trip["j"].get("refresh")
    if not tok or not hasattr(svc.transit, "refresh"):
        return []
    try:
        fresh = await svc.transit.refresh(tok)
    except Exception:  # noqa: BLE001
        return []
    if not fresh:
        return []
    new = simplify([fresh], svc.settings.tz)
    if not new:
        return []
    old, new = trip["j"], new[0]
    msgs = []
    for a, b in zip([x for x in old["legs"] if not x["walk"]], [x for x in new["legs"] if not x["walk"]]):
        if _t(b["arr_iso"], svc.settings.tz) and _t(b["arr_iso"], svc.settings.tz) < now:
            continue
        if b["cancelled"] and not a["cancelled"]:
            msgs.append(f"⚠️ {b['line']} fällt aus! Öffne „A nach B“ und tippe auf „Andere Verbindung“.")
        elif b["dep_late"] - a["dep_late"] >= 3:
            msgs.append(f"⏱️ {b['line']} ab {b['from']} hat jetzt +{b['dep_late']} Min (Abfahrt {b['dep']}).")
        if b["dep_pl"] and a["dep_pl"] and b["dep_pl"] != a["dep_pl"]:
            msgs.append(f"🔀 Gleiswechsel: {b['line']} fährt in {b['from']} von Gleis {b['dep_pl']} (statt {a['dep_pl']}).")
    for a, b in zip(old["transfers"], new["transfers"]):
        if b["min"] is not None and b["min"] < 2 <= (a["min"] or 99):
            msgs.append(f"⚠️ Umstieg in {b['at']} wird knapp ({b['min']} Min). Soll ich nach einer anderen Verbindung schauen? "
                        "Öffne „A nach B“ → „Andere Verbindung“.")
    trip["j"] = new
    return msgs


async def tick(svc, now: datetime) -> None:
    trip = svc.store.get(TRIP)
    if not trip:
        return
    tz, sent = svc.settings.tz, set(trip["sent"])
    msgs: list[tuple[str, str]] = []
    last = _t(trip["j"]["arr_iso"], tz)
    if (now - _t(trip.get("checked") or trip["started"], tz)).total_seconds() >= REFRESH_S:
        trip["checked"] = now.isoformat()
        for m in await _refresh(svc, trip, now):
            if m not in sent:
                msgs.append((m, m))
    rides = _rides(trip)
    tr = trip["j"]["transfers"]
    for n, (i, x) in enumerate(rides):
        dep, arr = _t(x["dep_iso"], tz), _t(x["arr_iso"], tz)
        if not dep or not arr:
            continue
        pl = f" von Gleis {x['dep_pl']}" if x["dep_pl"] else ""
        if n == 0:
            first_dep = _t(trip["j"]["dep_iso"], tz) or dep
            if first_dep - timedelta(minutes=LEAVE_MIN) <= now < first_dep:
                mins = max(1, round((dep - now).total_seconds() / 60))
                msgs.append(("los", f"🚶 Zeit zu gehen! In {mins} Min fährt dein {x['line']} ab {x['from']}{pl}."))
        if dep + timedelta(minutes=ASK_MIN) <= now < arr and i not in trip["in"]:
            if f"ask{i}" not in sent:
                trip["ask"] = i
                msgs.append((f"ask{i}", f"🧭 Bist du im {x['line']}? Antippen, dann begleite ich dich weiter – "
                                        "oder ich suche dir eine andere Verbindung."))
        if n < len(tr) and arr - timedelta(minutes=OFF_MIN) <= now < arr + timedelta(minutes=1):
            t, nx = tr[n], rides[n + 1][1]
            gw = f" Gleis {t['from_pl']} → Gleis {t['to_pl']}" if t["from_pl"] and t["to_pl"] else (f" Gleis {t['to_pl']}" if t["to_pl"] else "")
            walk = f", {t['walk']} Min Fußweg" if t["walk"] else ""
            msgs.append((f"um{i}", f"🔔 Gleich aussteigen in {x['to']}! Weiter mit {nx['line']}:{gw}{walk} – du hast {t['min']} Min."))
    if last and now >= last:
        msgs.append(("an", f"🎉 Du bist da: {trip['j']['legs'][-1]['to']}. Begleitung beendet."))
    for key, text in msgs:
        if key in sent:
            continue
        sent.add(key)
        try:
            await svc.wa.send(text)
        except Exception:  # noqa: BLE001
            log.exception("Begleiter-Nachricht nicht gesendet")
    trip["sent"] = sorted(sent)
    if last and now >= last + timedelta(minutes=2) or (last and now >= last and "an" in sent):
        svc.store.set(TRIP, None)
        return
    svc.store.set(TRIP, trip)


# --- Schulweg-Wächter (Premium): meldet sich nur, wenn der Schulweg ausfällt oder sich verspätet -----------------
WATCH = "ab_watch"


def watch_prefs(svc) -> dict:
    return {"on": True, "days": [0, 1, 2, 3, 4], "check": 45, "alert": 5, "back": True, **(svc.store.get(WATCH) or {})}


def watch_set(svc, data: dict) -> dict:
    p = watch_prefs(svc)
    if "on" in data:
        p["on"] = bool(data["on"])
    if "back" in data:
        p["back"] = bool(data["back"])
    if isinstance(data.get("days"), list):
        p["days"] = sorted({int(x) for x in data["days"] if str(x).isdigit() and 0 <= int(x) <= 6})
    if data.get("check") is not None:
        p["check"] = max(10, min(120, int(data["check"])))
    if data.get("alert") is not None:
        p["alert"] = max(1, min(30, int(data["alert"])))
    svc.store.set(WATCH, p)
    return p


def route(svc) -> tuple[str, str] | None:
    s = svc.settings
    return (s.home_stop, s.school_stop) if getattr(s, "home_stop", "") and getattr(s, "school_stop", "") else None


def _cached_plan(svc, day) -> dict | None:
    return svc.store.get(f"bus:{day.isoformat()}")


def watch_line(svc, now: datetime) -> dict | None:
    """Kurzer Stand für „Heute“ – nur aus dem Zwischenspeicher (keine Bahn-Abfrage beim Öffnen)."""
    p = watch_prefs(svc)
    if not p["on"] or not route(svc):
        return None
    for i in range(2):
        d = now.date() + timedelta(days=i)
        plan = _cached_plan(svc, d)
        if not plan or not plan.get("dep"):
            continue
        dep = datetime.fromisoformat(plan["dep"])
        if dep < now:
            continue
        state = plan.get("state") or ""
        word = "fällt aus" if state.startswith("x") else (f"+{state[1:]} Min." if state.startswith("d") else "pünktlich")
        return {"day": "heute" if i == 0 else "morgen", "dep": f"{dep:%H:%M}", "line": plan.get("line", ""),
                "ok": not state, "text": word}
    return None


async def watch_view(svc, now: datetime) -> dict:
    """Für die Seite „Schulweg“: nächster Schultag mit Verbindung (fragt die Bahn höchstens einmal pro Tag)."""
    from . import routines
    out = {"prefs": watch_prefs(svc), "route": bool(route(svc)), "next": None}
    if not route(svc):
        return out
    for i in range(7):
        d = now.date() + timedelta(days=i)
        try:
            plan = await routines.plan_bus(svc, d)
        except Exception:  # noqa: BLE001
            plan = None
        if plan and datetime.fromisoformat(plan["dep"]) > now:
            dep, arr = datetime.fromisoformat(plan["dep"]), datetime.fromisoformat(plan["arr"])
            out["next"] = {"date": d.isoformat(), "dep": f"{dep:%H:%M}", "arr": f"{arr:%H:%M}", "line": plan.get("line", ""),
                           "school": f"{datetime.fromisoformat(plan['target']):%H:%M}", "state": plan.get("state") or ""}
            break
    return out


async def watch_tick(svc, now: datetime, morning: bool = True) -> None:
    """Minutentakt (Premium-Konten): abends den Weg für morgen planen, morgens vor der Abfahrt prüfen,
    nach der letzten Stunde den Rückweg prüfen."""
    from . import routines
    from .integrations.untis import school_span
    p = watch_prefs(svc)
    r = route(svc)
    if not p["on"] or not r:
        return
    tomorrow = now.date() + timedelta(days=1)
    if now.hour >= 19 and tomorrow.weekday() in p["days"] and not svc.store.get(f"bus:{tomorrow.isoformat()}"):
        if not svc.store.get(f"bus_tried:{tomorrow.isoformat()}"):
            svc.store.set(f"bus_tried:{tomorrow.isoformat()}", True)
            try:
                await routines.plan_bus(svc, tomorrow)
            except Exception:  # noqa: BLE001
                pass
    if now.weekday() not in p["days"]:
        return
    plan = _cached_plan(svc, now.date()) if morning else None  # Admin: morgens prüft job_bus_watch
    if plan and plan.get("dep"):
        dep = datetime.fromisoformat(plan["dep"])
        last = svc.store.get(f"bus_chk:{now.date().isoformat()}")
        due = dep - timedelta(minutes=p["check"]) <= now <= dep and (
            not last or now - datetime.fromisoformat(last) >= timedelta(minutes=5))
        if due:
            svc.store.set(f"bus_chk:{now.date().isoformat()}", now.isoformat())
            await routines.bus_check(svc, now, plan, p["alert"])
    if p["back"]:
        lessons = await svc.lessons(now.date())
        span = school_span(lessons) if lessons else None
        k = f"bus_back:{now.date().isoformat()}"
        if span and span[1] - timedelta(minutes=10) <= now <= span[1] + timedelta(minutes=20) and not svc.store.get(k):
            svc.store.set(k, True)
            await routines.back_check(svc, span[1], p["alert"])
