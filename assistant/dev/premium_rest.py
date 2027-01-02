"""Findet sichtbare Texte, die noch das alte Modell nennen („Premium“, „Pro oder Pro“ …). Es gibt nur: Kostenlos und Pro.

    python dev/premium_rest.py            -> Server-Texte (app/*.py, ohne Kommentare/Docstrings) und App-Texte
Ausgabe: Datei:Zeile Text. Leer = alles sauber.
"""
from __future__ import annotations

import ast
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALT = re.compile(r"\bPremium\b|\bPREMIUM\b|\bPro(?: ?& ?| und | oder | bzw\. ?|/|, )Pro\b|Silber mit Pro, Gold")


def server(path: str) -> list[tuple[int, str]]:
    """Texte aus Python-Code: nur echte Zeichenketten, keine Docstrings, keine Log-Zeilen."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            skip.add(id(n.value))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "log":
            skip |= {id(x) for x in ast.walk(n)}
    return [(n.lineno, m.group(0) + ": " + " ".join(n.value[max(0, m.start() - 50):m.end() + 50].split()))
            for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip
            for m in ALT.finditer(n.value)]


def app(path: str) -> list[tuple[int, str]]:
    """Texte aus index.html ohne Kommentare."""
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"/\*.*?\*/|<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    out = []
    for i, ln in enumerate(text.split("\n"), 1):
        ln = re.sub(r"(^|\s)//\s.*$", "", ln)
        out += [(i, m.group(0) + ": " + ln[max(0, m.start() - 50):m.end() + 50]) for m in ALT.finditer(ln)]
    return out


def main() -> int:
    n = 0
    for p in sorted(glob.glob(os.path.join(ROOT, "app/**/*.py"), recursive=True)) + [os.path.join(ROOT, "app/web/index.html")]:
        for line, t in [x for x in (server if p.endswith(".py") else app)(p)
                        if not p.endswith("db.py")]:  # db.py: Suchwörter für alte Nachrichten
            n += 1
            print(f"{os.path.relpath(p, ROOT)}:{line} {t}"[:210])
    print(f"{n} Stellen" if n else "✓ nur Kostenlos und Pro")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
