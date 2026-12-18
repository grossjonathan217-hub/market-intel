"""Abschluss einer Änderung in einem Schritt: Version (bei Oberfläche) + Protokoll-Eintrag + Teststand.

python dev/fertig.py "Titel" "Punkt 1" "Punkt 2" [--ui] [--tests 295]
  --ui      App-Version in app/web/sw.js um 0.01 erhöhen (bei jeder Änderung an der Oberfläche)
  --tests N Zahl grüner Tests in „Aktueller Stand“ eintragen
Schreibt auch den Stand in .github/copilot-instructions.md (dev/stand.py).
Danach nur noch: git add -A && git commit && git push. Keine persönlichen Daten in Titel/Punkten!
"""
import datetime
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SW, LOG = os.path.join(ROOT, "app/web/sw.js"), os.path.join(ROOT, "log/AENDERUNGEN.md")


def bump() -> str:
    s = open(SW, encoding="utf-8").read()
    m = re.search(r'ypa-v(\d+)\.(\d\d)', s)
    n = int(m.group(1)) * 100 + int(m.group(2)) + 1
    new = f"v{n // 100}.{n % 100:02d}"
    open(SW, "w", encoding="utf-8").write(s.replace(m.group(0), "ypa-" + new, 1))
    return new


def main(a: list[str]) -> None:
    ui, tests = "--ui" in a, None
    if "--tests" in a:
        tests = a[a.index("--tests") + 1]
        a = a[:a.index("--tests")] + a[a.index("--tests") + 2:]
    a = [x for x in a if x != "--ui"]
    if not a:
        sys.exit(__doc__)
    title, points = a[0], a[1:]
    log = open(LOG, encoding="utf-8").read()
    ver = bump() if ui else None
    if ver:
        log = re.sub(r"App-Version: \*\*v[\d.]+\*\*", f"App-Version: **{ver}**", log, count=1)
    if tests:
        log = re.sub(r"Tests: \d+ grün", f"Tests: {tests} grün", log, count=1)
    head = f"### {datetime.date.today():%d.%m.%Y} – {ver + ' ' if ver else ''}{title}\n"
    entry = head + "".join(f"- {p}\n" for p in points) + "\n"
    i = log.index("## Sitzungen") + len("## Sitzungen\n\n")
    open(LOG, "w", encoding="utf-8").write(log[:i] + entry + log[i:])
    import stand  # gemeinsame Anleitung für Copilot/Claude auf den neuen Stand bringen
    stand.main()
    print(("Version " + ver + " · " if ver else "") + "Protokoll: " + head.strip())


if __name__ == "__main__":
    main(sys.argv[1:])
