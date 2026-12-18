"""Sitzungsbeginn in einem Schritt (statt vieler git-Befehle und ganzer Dateien).

python dev/start.py          -> holen, Branch prüfen, Stand, letzte Änderungen, „In Arbeit“, Test-Werkzeuge
python dev/start.py --tests  -> zusätzlich alle Tests (nur Summenzeile)
Ausgabe: wenige Zeilen. Ändert nichts außer: fehlende Test-Pakete installieren (pytest-asyncio, pillow).
"""
import importlib.util
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stand import BRANCH  # noqa: E402

SW, LOG, OFFEN = (os.path.join(ROOT, p) for p in ("app/web/sw.js", "log/AENDERUNGEN.md", "OFFEN.md"))


def git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def section(text: str, head: str) -> list[str]:
    """Zeilen eines Markdown-Abschnitts, dessen Überschrift `head` enthält (ohne Überschrift)."""
    out, on = [], False
    for ln in text.splitlines():
        if ln.startswith("#"):
            if on:
                break
            on = head.lower() in ln.lower()
            continue
        if on and ln.strip():
            out.append(ln)
    return out


def summary() -> list[str]:
    ver = re.search(r"ypa-(v\d+\.\d\d)", open(SW, encoding="utf-8").read()).group(1)
    log = open(LOG, encoding="utf-8").read()
    m = re.search(r"Tests: (\d+) grün", log)
    heads = re.findall(r"^### (.+)$", log.split("## Sitzungen", 1)[-1], re.M)[:3]
    work = section(open(OFFEN, encoding="utf-8").read(), "In Arbeit")
    lines = [f"Version {ver} · Tests laut Protokoll: {m.group(1) if m else '?'} grün",
             "Zuletzt: " + " | ".join(heads),
             "In Arbeit: " + ("; ".join(x.strip("- ").strip() for x in work) or "(nichts)")]
    return lines


def branch_info() -> str:
    cur = git("rev-parse", "--abbrev-ref", "HEAD")
    base = f"origin/{BRANCH}"
    ahead, behind = (git("rev-list", "--count", f"{base}..HEAD") or "?",
                     git("rev-list", "--count", f"HEAD..{base}") or "?")
    dirty = " · ungespeicherte Änderungen!" if git("status", "--porcelain") else ""
    tip = ""
    if behind not in ("0", "?"):
        tip = f" → einmischen: git merge --no-edit {base}" if cur != BRANCH else " → git pull"
    return f"Branch {cur}: {ahead} voraus, {behind} hinter {BRANCH}{dirty}{tip}"


def deps() -> str:
    miss = [p for p, mod in (("pytest", "pytest"), ("pytest-asyncio", "pytest_asyncio"), ("pillow", "PIL"),
                             ("httpx", "httpx")) if importlib.util.find_spec(mod) is None]
    if not miss:
        return "Test-Pakete: ok"
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", *miss],
                       cwd=ROOT, capture_output=True, text=True)
    return "Test-Pakete installiert: " + ", ".join(miss) if r.returncode == 0 else "Test-Pakete fehlen: " + ", ".join(miss)


def tests() -> str:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:warnings"], cwd=ROOT,
                       capture_output=True, text=True)
    last = [ln for ln in r.stdout.splitlines() if ln.strip()][-1:] or ["?"]
    return "Tests: " + last[0].strip("= ")


def main(a: list[str]) -> None:
    git("fetch", "-q", "origin", BRANCH)
    print(branch_info())
    print("\n".join(summary()))
    print(deps())
    if "--tests" in a:
        print(tests())


if __name__ == "__main__":
    main(sys.argv[1:])
