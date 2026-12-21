"""Kommt man von einer Seite/Funktion der App zu X? (index.html, ohne Browser, ohne die Datei zu lesen)

python dev/erreichbar.py <start[,start2]> ziel …   -> je Ziel: Weg (start › a › b › ziel) oder „NICHT erreichbar“
python dev/erreichbar.py <start>                   -> wie viele Funktionen erreichbar sind (+ Namen, gekürzt)
python dev/erreichbar.py -z 7033 5697              -> in welcher Funktion steht Zeile 7033, 5697?
python dev/erreichbar.py -v assistantSheet         -> wer ruft das auf? (rückwärts, 2 Stufen)
Ziele: Funktionsname oder ~text (z. B. ~premium/proactive = jede Funktion, deren Code diesen Text enthält).
--hub N: Funktionen, die von mehr als N anderen aufgerufen werden (show, api, …), werden nicht weiterverfolgt (Standard 15).
Text-Ziele (~) zählen nur in Funktionen, nicht in Text-Konstanten in GROSSBUCHSTABEN.
Beispiel Einrichtung (Gast): python dev/erreichbar.py renderGuestSetup,aboutBar,loadMyLinks ~premium/proactive
"""
import os
import re
import sys
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "app/web/index.html")
TOP = re.compile(r"^(?:async\s+)?function\s+(\w+)|^window\.(\w+)\s*=|^(?:const|let|var)\s+(\w+)\s*=")
WORD = re.compile(r"[A-Za-z_$][\w$]*")


def parse(path: str = HTML) -> tuple[dict, list]:
    """{name: (start, end, code)} für alle Definitionen ganz links im <script> + Zeilen."""
    L = open(path, encoding="utf-8").read().split("\n")
    starts = [(i, next(g for g in m.groups() if g)) for i, ln in enumerate(L) if (m := TOP.match(ln))]
    nodes = {}
    for k, (i, name) in enumerate(starts):
        j = starts[k + 1][0] if k + 1 < len(starts) else len(L)
        prev = nodes.get(name)
        code = "\n".join(L[i:j])
        nodes[name] = (prev[0], j, prev[2] + "\n" + code) if prev else (i + 1, j, code)
    return nodes, L


def graph(nodes: dict) -> dict:
    names = set(nodes)
    return {n: {w for w in set(WORD.findall(c)) if w in names and w != n} for n, (_, _, c) in nodes.items()}


def hubs(g: dict, limit: int) -> set:
    """Hilfsfunktionen, die von sehr vielen aufgerufen werden (api, show, esc, …): dort nicht weitergehen."""
    cnt: dict = {}
    for out in g.values():
        for m in out:
            cnt[m] = cnt.get(m, 0) + 1
    return {n for n, c in cnt.items() if c > limit}


def paths(g: dict, starts: list[str], stop: set) -> dict:
    """Kürzester Weg zu jeder erreichbaren Funktion: {name: vorgänger}."""
    prev = {s: None for s in starts if s in g}
    q = deque(prev)
    while q:
        n = q.popleft()
        if n in stop and n not in starts:
            continue
        for m in sorted(g[n]):
            if m not in prev:
                prev[m] = n
                q.append(m)
    return prev


def way(prev: dict, n: str) -> list[str]:
    out = []
    while n is not None:
        out.append(n)
        n = prev[n]
    return out[::-1]


def targets(nodes: dict, t: str) -> list[str]:
    if t.startswith("~"):
        return [n for n, (_, _, c) in nodes.items() if t[1:].lower() in c.lower() and not n.isupper()]
    return [t] if t in nodes else []


def check(starts: list[str], wanted: list[str], hub: int = 15, path: str = HTML) -> list[str]:
    nodes, _ = parse(path)
    g = graph(nodes)
    prev = paths(g, starts, hubs(g, hub))
    out = []
    for t in wanted:
        hits = targets(nodes, t)
        if not hits:
            out.append(f"? {t}: nicht im Code gefunden")
            continue
        reach = sorted((len(way(prev, h)), h) for h in hits if h in prev)
        if reach:
            out.append(f"✓ {t}: " + " › ".join(way(prev, reach[0][1])))
        else:
            out.append(f"✗ {t}: NICHT erreichbar (steht in {', '.join(hits[:4])})")
    return out


def where(lines_: list[int], path: str = HTML) -> list[str]:
    nodes, _ = parse(path)
    out = []
    for z in lines_:
        n = next((n for n, (a, b, _) in nodes.items() if a <= z <= b), None)
        out.append(f"{z}: {n or '–'}")
    return out


def callers(name: str, depth: int = 2, path: str = HTML) -> list[str]:
    nodes, _ = parse(path)
    g = graph(nodes)
    back = {}
    for n, out in g.items():
        for m in out:
            back.setdefault(m, set()).add(n)
    res, level = [], [name]
    for d in range(depth):
        nxt = []
        for n in level:
            c = sorted(back.get(n, ()))
            res.append("  " * d + f"{n} ← " + (", ".join(c) if c else "(niemand – nur Markup/onclick im HTML?)"))
            nxt += c
        level = nxt[:8]
    return res


def main(a: list[str]) -> None:
    hub = 15
    if "--hub" in a:
        i = a.index("--hub")
        hub = int(a[i + 1])
        a = a[:i] + a[i + 2:]
    if not a:
        print(__doc__)
    elif a[0] == "-z":
        print("\n".join(where([int(x) for x in a[1:]])))
    elif a[0] == "-v":
        print("\n".join(callers(a[1])))
    elif len(a) == 1:
        nodes, _ = parse()
        g = graph(nodes)
        prev = paths(g, a[0].split(","), hubs(g, hub))
        names = sorted(prev)
        print(f"{len(names)} erreichbar: " + ", ".join(names[:60]) + (" …" if len(names) > 60 else ""))
    else:
        print("\n".join(check(a[0].split(","), a[1:], hub)))


if __name__ == "__main__":
    main(sys.argv[1:])
