"""Nur die passenden Tests laufen lassen, kurze Ausgabe (spart Zeit und Text).

python dev/test.py            -> Tests zu den geänderten Dateien (git), sonst alle
python dev/test.py alle       -> alle Tests
python dev/test.py lists ai   -> tests/test_lists.py, tests/test_ai.py
Ausgabe: nur Fehlschläge (gekürzt) und die Summenzeile.
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = sorted(f for f in os.listdir(os.path.join(ROOT, "tests")) if f.startswith("test_") and f.endswith(".py"))


def changed() -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
    return [ln[3:].strip().split(" -> ")[-1] for ln in out.splitlines()]


def pick(files: list[str]) -> list[str] | None:
    mods, picked = set(), set()
    for f in files:
        f = f.removeprefix("assistant/")
        if f.startswith("tests/test_"):
            picked.add(os.path.basename(f))
        elif f.endswith(".py") and f.startswith("app/"):
            mods.add(os.path.splitext(os.path.basename(f))[0])
        elif f.startswith("app/web/"):
            return None  # Oberfläche: Server-Tests betreffen fast alles -> alle
    if {"webapp", "main", "tenants", "llm", "db", "services", "config"} & mods:
        return None
    for t in TESTS:
        src = open(os.path.join(ROOT, "tests", t), encoding="utf-8").read()
        if any(re.search(rf"\b{m}\b", src) for m in mods):
            picked.add(t)
    return sorted(picked)


def main(args: list[str]) -> int:
    if args and args[0] != "alle":
        sel = [f"tests/test_{a.removeprefix('test_').removesuffix('.py')}.py" for a in args]
        if miss := [s for s in sel if not os.path.exists(os.path.join(ROOT, s))]:
            print("Gibt es nicht:", ", ".join(os.path.basename(s) for s in miss), "– vorhanden z. B.:",
                  ", ".join(t[5:-3] for t in TESTS if any(a.lower()[:4] in t for a in args))[:300] or "siehe tests/")
            sel = [s for s in sel if s not in miss]
            if not sel:
                return 1
    elif args:
        sel = []
    else:
        p = pick(changed())
        sel = [] if p is None else [f"tests/{t}" for t in p]
        if p == []:
            print("Keine geänderten Python-Dateien – nichts zu testen (alle: python dev/test.py alle)")
            return 0
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider", *sel],
                       cwd=ROOT, capture_output=True, text=True)
    lines = r.stdout.splitlines()
    fails = [ln for ln in lines if ln.startswith(("E ", "FAILED", "ERROR", ">")) or "Error" in ln[:40]]
    print("\n".join(fails[:25]))
    print(lines[-1] if lines else r.stderr[-500:])
    print("Getestet:", ", ".join(os.path.basename(s) for s in sel) if sel else "alle")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
