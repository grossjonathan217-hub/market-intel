"""Was darf welcher Tarif in welchem Modul? Kurze Übersicht statt viele Dateien lesen.

python dev/tarife.py            -> Tabelle: Funktionsgruppen × (Schüler/Beruf/Privat) × (Kostenlos/Pro/Premium) + Limits
python dev/tarife.py app        -> Stellen in der App, die nach Tarif sperren/zeigen (Funktion: Text, Art), gruppiert
python dev/tarife.py app <wort> -> nur Stellen, deren Funktion oder Text <wort> enthält
Server-Teil nutzt die echte Logik aus app/tenants.py (guest_denied); Annahme: alle Verbindungen eingerichtet.
"""
import os
import re
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "dev"))

MODS = [("schueler", "Schüler"), ("beruf", "Beruf"), ("privat", "Privat")]
TIERS = [("free", "kostenlos"), ("pro", "Pro"), ("premium", "Premium")]
PREM_GROUPS = {"Abos & Fristen": {"add_contract", "add_deadline", "list_contracts", "close_contract"},
               "Tagesplan": {"plan_my_day"}, "Ziele rückwärts planen": {"plan_backwards"},
               "Finanzen buchen": {"fin_buchen", "fin_regel"}}
ALWAYS = {"Bahn-Verbindungen": {"find_connections", "plan_departure"}}


def groups(T) -> dict[str, set | str]:
    """Name -> Werkzeuge; Pro-Extras -> ihr Schlüssel (geprüft über pro_extras, auch ohne Werkzeuge)."""
    g: dict = dict(ALWAYS)
    g.update({f["name"]: set(f["tools"]) for f in T.FEATURES.values()})
    g.update({f["name"]: k for k, f in T.PRO_EXTRAS.items()})
    g.update({n: t for n, t in PREM_GROUPS.items() if n not in g})
    return g


def matrix() -> list[str]:
    from app import tenants as T
    fake = SimpleNamespace(guest=True)
    old = {k: getattr(T, k) for k in ("_ROOT", "is_premium", "is_pro", "usage", "enabled")}
    T._ROOT = fake
    T.is_premium = lambda r, s: s.t == "premium"
    T.is_pro = lambda r, s: s.t == "pro"
    T.usage = lambda s: s.u
    T.enabled = lambda s: set(T.FEATURES)
    try:
        cols = [(m, t) for m, _ in MODS for t, _ in TIERS]
        G = groups(T)
        denied = {(m, t): T.guest_denied(SimpleNamespace(guest=True, u=m, t=t)) for m, t in cols}
        extras = {(m, t): T.pro_extras(fake, SimpleNamespace(guest=True, u=m, t=t)) for m, t in cols}
    finally:
        for k, v in old.items():
            setattr(T, k, v)
    w = max(len(n) for n in G) + 1
    head = " " * w + " | ".join(f"{ml:<11}" for _, ml in MODS)
    sub = " " * w + " | ".join("kPr" + " " * 8 for _ in MODS)
    out = [head, sub.replace("kPr", "k P ★"), "-" * len(head)]
    for name, tools in G.items():
        cells = []
        for m, _ in MODS:
            s = ""
            for t, _ in TIERS:
                if isinstance(tools, str):
                    s += "✓ " if tools in extras[(m, t)] else "✗ "
                    continue
                d = denied[(m, t)] & tools
                s += "✓ " if not d else "· " if d != tools else "✗ "
            cells.append(f"{s:<11}")
        out.append(f"{name:<{w}}" + " | ".join(cells))
    out.append("✓ = nutzbar · ✗ = gesperrt · · = teilweise   (k = kostenlos, P = Pro, ★ = Premium)")
    out.append(f"Limits: kostenlos {T.SOFT_DAILY_MESSAGES} ausführliche Antworten/Tag, dann Kurzmodus; "
               f"Schutzgrenze {T.GUEST_DAILY_MESSAGES}/Tag · Pro-Pakete: " +
               "; ".join(f"{p['name']}: {', '.join(T.PRO_EXTRAS[x]['name'] for x in p['extras'])}"
                         for p in T.PRO_PLANS.values()))
    hide = {k: v["hide"] for k, v in T.USAGES.items() if v["hide"]}
    out.append("Im Modul ausgeblendet (außer Premium): " + "; ".join(f"{k}: {', '.join(sorted(v))}" for k, v in hide.items()))
    return out


GATES = [("premiumSheet()", "→Premium"), ('pill">Premium', "Schild Premium"), ("proSheet()", "→Pro"),
         ("premF.has", "nur Premium"), ("d.prem", "nur Premium"), ("T.premium", "Tarif"), ("T.pro", "Tarif"),
         ("_tier", "Tarif"), ("home_level", "Licht-Stufe"), ("canIcon", "Pro/Premium")]
LABEL = re.compile(r'"([A-ZÄÖÜ][^"<>${}]{2,40})"|>([A-ZÄÖÜ][^<>${}]{2,40})<')


def app_gates(word: str = "") -> list[str]:
    from erreichbar import HTML, parse
    nodes, L = parse(HTML)
    span = sorted((a, b, n) for n, (a, b, _) in nodes.items())
    found: dict[str, dict] = {}
    for i, ln in enumerate(L, 1):
        kinds = [k for pat, k in GATES if pat in ln]
        if not kinds:
            continue
        fn = next((n for a, b, n in span if a <= i <= b), "–")
        lab = [x[0] or x[1] for x in LABEL.findall(ln)][:2]
        f = found.setdefault(fn, {"lines": [], "kinds": set(), "labels": []})
        f["lines"].append(i)
        f["kinds"].update(kinds)
        f["labels"] += [x.strip() for x in lab if x.strip() not in f["labels"]]
    out = []
    for fn, f in sorted(found.items(), key=lambda x: x[1]["lines"][0]):
        txt = f"{fn} (Z. {f['lines'][0]}{'+' if len(f['lines']) > 1 else ''}): {', '.join(sorted(f['kinds']))}" \
              + (f" · {', '.join(f['labels'][:3])}" if f["labels"] else "")
        if not word or word.lower() in txt.lower():
            out.append(txt)
    out.append(f"{len(out)} Funktionen mit Tarif-Weichen")
    return out


def main(a: list[str]) -> None:
    print("\n".join(app_gates(a[1] if len(a) > 1 else "") if a and a[0] == "app" else matrix()))


if __name__ == "__main__":
    main(sys.argv[1:])
