"""Nur den gebrauchten Teil einer Datei zeigen (statt ganze Dateien zu lesen).

python dev/lies.py <datei>                 -> nur die Überschriften (Inhaltsverzeichnis mit Zeilennummern)
python dev/lies.py <datei> "<Überschrift>" -> nur dieser Abschnitt (Teil des Titels reicht, Groß/klein egal)
python dev/lies.py <datei> 120-160         -> nur diese Zeilen
python dev/lies.py <datei> 120 +40         -> 40 Zeilen ab 120
Pfade relativ zu assistant/ oder zum Hauptordner. Ohne Überschriften (z. B. .py): Funktionen/Klassen als Verzeichnis.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = re.compile(r"^(#{1,6} |def |async def |class )")


def find(p: str) -> str:
    for c in (p, os.path.join(ROOT, p), os.path.join(os.path.dirname(ROOT), p)):
        if os.path.isfile(c):
            return c
    sys.exit(f"Datei nicht gefunden: {p}")


def toc(lines: list[str]) -> list[str]:
    return [f"{i:5}  {ln.rstrip()[:100]}" for i, ln in enumerate(lines, 1) if HEAD.match(ln)]


def part(lines: list[str], head: str) -> list[str]:
    """Abschnitt ab der ersten Überschrift, die `head` enthält, bis zur nächsten gleich hohen oder höheren."""
    for i, ln in enumerate(lines):
        if HEAD.match(ln) and head.lower() in ln.lower():
            level = len(ln) - len(ln.lstrip("#")) if ln.startswith("#") else 0
            out = [ln]
            for nxt in lines[i + 1:]:
                if nxt.startswith("#") and len(nxt) - len(nxt.lstrip("#")) <= max(level, 1) and level:
                    break
                if not level and re.match(r"^(def |async def |class |@)", nxt):
                    break
                out.append(nxt)
            return [f"{i + 1 + k:5}  {x.rstrip()}" for k, x in enumerate(out)]
    return [f"Abschnitt nicht gefunden: {head}"]


def rng(lines: list[str], a: list[str]) -> list[str]:
    if "-" in a[0]:
        s, e = (int(x) for x in a[0].split("-", 1))
    else:
        s = int(a[0])
        e = s + int(a[1].lstrip("+")) - 1 if len(a) > 1 else s + 39
    return [f"{i:5}  {lines[i - 1].rstrip()}" for i in range(max(s, 1), min(e, len(lines)) + 1)]


def main(a: list[str]) -> None:
    if not a:
        sys.exit(__doc__)
    lines = open(find(a[0]), encoding="utf-8").read().splitlines()
    if len(a) == 1:
        out = toc(lines) or [f"(keine Überschriften, {len(lines)} Zeilen)"]
    elif re.fullmatch(r"\d+(-\d+)?", a[1]):
        out = rng(lines, a[1:])
    else:
        out = part(lines, " ".join(a[1:]))
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1:])
