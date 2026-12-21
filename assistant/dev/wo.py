"""Code finden, ohne große Dateien zu lesen.

python dev/wo.py <muster>          -> Fundstellen (Datei:Zeile + Kopfzeile) von Funktionen/Endpunkten/JS-Funktionen
python dev/wo.py -s <name>         -> Quelltext genau dieser Funktion (Python def/async def, JS function/window.x =)
python dev/wo.py -e [muster]       -> alle API-Endpunkte (Methode Pfad Datei:Zeile)
python dev/wo.py -k [muster]       -> Einstellwerte/Grenzen (GROSS = Wert) mit Kommentar, z. B. -k limit
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(ROOT, "app")) for f in fs
         if f.endswith((".py", ".html", ".js")) and "__pycache__" not in d]
DEF = re.compile(r"^\s*(?:async def|def|class|(?:async )?function)\s+(\w+)|^\s*window\.(\w+)\s*=|^\s*(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?\(")
EP = re.compile(r'@app\.(get|post|put|delete|api_route)\("([^"]+)"')


def rel(p):
    return os.path.relpath(p, ROOT)


def lines(p):
    with open(p, encoding="utf-8") as f:
        return f.read().split("\n")


def find(pat):
    rx = re.compile(pat, re.I)
    for p in FILES:
        for i, ln in enumerate(lines(p), 1):
            m = DEF.match(ln)
            if m and rx.search(next(g for g in m.groups() if g)):
                print(f"{rel(p)}:{i}  {ln.strip()[:110]}")


def source(name):
    for p in FILES:
        L = lines(p)
        for i, ln in enumerate(L):
            m = DEF.match(ln)
            if not m or next(g for g in m.groups() if g) != name:
                continue
            if p.endswith(".py"):
                ind = len(ln) - len(ln.lstrip())
                j = i + 1
                while j < len(L) and (not L[j].strip() or len(L[j]) - len(L[j].lstrip()) > ind):
                    j += 1
                k = i
                while k > 0 and L[k - 1].lstrip().startswith("@"):
                    k -= 1
            else:  # JS: bis zur schließenden Klammer auf gleicher Einrückung (oder Einzeiler)
                ind, k = len(ln) - len(ln.lstrip()), i
                close = re.compile(r"^" + " " * ind + r"\}[\s;),]*$")
                j = i + 1
                if not ln.rstrip().endswith(("{", "(", "=>", "`")):
                    while j < len(L) and L[j].startswith(" " * (ind + 1)):  # Einzeiler mit Fortsetzungszeilen
                        j += 1
                else:
                    while j < len(L) and not close.match(L[j]):
                        j += 1
                    j += 1
            print(f"== {rel(p)}:{k + 1}")
            print("\n".join(L[k:j]).rstrip())


def endpoints(pat=""):
    rx = re.compile(pat, re.I)
    for p in FILES:
        for i, ln in enumerate(lines(p), 1):
            m = EP.search(ln)
            if m and rx.search(m.group(2)):
                print(f"{m.group(1).upper():6} {m.group(2):45} {rel(p)}:{i}")


KONST = re.compile(r"^([A-Z][A-Z0-9_]{2,})\s*=\s*(.+)$")


def constants(pat=""):
    """Modul-Konstanten (z. B. GUEST_SLOTS = 3  # Kommentar), eine Zeile je Treffer, lange Werte gekürzt."""
    rx, out = re.compile(pat, re.I), []
    for p in FILES:
        if not p.endswith(".py"):
            continue
        for i, ln in enumerate(lines(p), 1):
            m = KONST.match(ln)
            if m and rx.search(ln):
                val, _, note = m.group(2).partition("#")
                val = val.strip()
                val = val if len(val) <= 40 else val[:37] + "…"
                out.append(f"{m.group(1)} = {val}  {rel(p)}:{i}" + (f"  # {note.strip()[:70]}" if note else ""))
    print("\n".join(out[:80]) + (f"\n… {len(out) - 80} weitere, Muster genauer" if len(out) > 80 else ""))
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "-s":
        source(a[1])
    elif a[0] == "-k":
        constants(a[1] if len(a) > 1 else "")
    elif a[0] == "-e":
        endpoints(a[1] if len(a) > 1 else "")
    else:
        find(a[0])
