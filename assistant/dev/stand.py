"""Schreibt den Block „Aktueller Stand“ in .github/copilot-instructions.md (gemeinsame Anleitung für Copilot und Claude).

python dev/stand.py          → Block aktualisieren
python dev/stand.py --check  → nur prüfen (Rückgabe 1, wenn veraltet)
Quelle: Version aus app/web/sw.js, Tests und letzte Einträge aus log/AENDERUNGEN.md.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(os.path.dirname(ROOT), ".github", "copilot-instructions.md")
SW, LOG = os.path.join(ROOT, "app/web/sw.js"), os.path.join(ROOT, "log/AENDERUNGEN.md")
BRANCH = "claude/busy-feynman-xxgifi"
A, B = "<!-- STAND:START", "<!-- STAND:END -->"


def block() -> str:
    ver = re.search(r"ypa-(v\d+\.\d\d)", open(SW, encoding="utf-8").read()).group(1)
    log = open(LOG, encoding="utf-8").read()
    m = re.search(r"Tests: (\d+) grün", log)
    heads = re.findall(r"^### (.+)$", log.split("## Sitzungen", 1)[-1], re.M)[:5]
    lines = [f"{A} – wird von assistant/dev/stand.py automatisch geschrieben, nicht von Hand ändern -->",
             "## Aktueller Stand (automatisch)",
             f"- App-Version: **{ver}** (`assistant/app/web/sw.js`)",
             f"- Tests: {m.group(1) if m else '?'} grün",
             f"- Arbeits-Branch (läuft auf dem Server): `{BRANCH}`",
             "- Letzte Änderungen (neueste zuerst):"]
    lines += [f"  - {h}" for h in heads]
    lines += ["- Ganze Liste: `assistant/log/AENDERUNGEN.md` · Offene Punkte: `assistant/OFFEN.md`", B]
    return "\n".join(lines)


def render(doc: str) -> str:
    i, j = doc.index(A), doc.index(B) + len(B)
    doc = doc[:i] + block() + doc[j:]
    ver = re.search(r"\*\*(v\d+\.\d\d)\*\*", block()).group(1)
    return re.sub(r'CACHE = "ypa-v\d+\.\d\d"', f'CACHE = "ypa-{ver}"', doc)


def main(check: bool = False) -> int:
    if not os.path.exists(DOC):
        return 0
    old = open(DOC, encoding="utf-8").read()
    new = render(old)
    if check:
        print("Stand aktuell" if new == old else "Stand veraltet")
        return int(new != old)
    if new != old:
        open(DOC, "w", encoding="utf-8").write(new)
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
