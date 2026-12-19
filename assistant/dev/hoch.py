"""Sicher hochladen in einem Schritt: prüfen, neuesten Stand einmischen, Commit, Push (nie --force).

python dev/hoch.py "Commit-Nachricht"          -> alles im Repo-Ordner
python dev/hoch.py "Nachricht" --ohne-tests    -> Tests überspringen (nur wenn nichts am Code geändert wurde)
python dev/hoch.py "Nachricht" --einbauen      -> zusätzlich in den Arbeits-Branch des Besitzers (läuft auf dem Server)
Ablauf: Prüfung auf persönliche Daten → Tests → Commit → neuesten Stand von origin/<Arbeits-Branch> und vom
eigenen Branch einmischen → Push (bis zu 4 Versuche). Bricht ab bei Konflikt, auf main oder bei Funden.
Die Commit-Nachricht bekommt automatisch die Zusatzzeilen aus der Umgebungsvariable YPA_COMMIT_ZUSATZ (falls gesetzt).
"""
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stand import BRANCH  # noqa: E402

# Muster, die nie ins öffentliche Repo dürfen (in neu hinzugefügten Zeilen)
BAD = [(re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "IP-Adresse"),
       (re.compile(r"(?<![\w.+-])[A-Za-z0-9][\w.+-]*@(?!example\.|beispiel\.|noreply|users\.noreply)[\w-]+(?:\.[\w-]+)*\.[a-z]{2,6}\b", re.I), "E-Mail-Adresse"),
       (re.compile(r"(?i)(passw(or)?d|token|secret|api[_-]?key)\s*[:=]\s*['\"][^'\"]{8,}"), "Zugangsdaten"),
       (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "privater Schlüssel")]
OK_IP = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}


def git(*a: str, check: bool = False) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"git {a[0]} fehlgeschlagen: {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def scan(diff: str) -> list[str]:
    found, f = [], "?"
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            f = ln[6:]
        elif ln.startswith("+") and not ln.startswith("+++"):
            for rx, what in BAD:
                for m in rx.finditer(ln[1:]):
                    v = m.group(0)
                    if what == "IP-Adresse" and (v in OK_IP or v.startswith(("10.", "192.168.")) or
                                                  not all(int(p) < 256 for p in v.split("."))):
                        continue
                    found.append(f"{f}: {what} „{v[:40]}“")
    return found


def merge(ref: str) -> None:
    if git("rev-parse", "-q", "--verify", ref).returncode:
        return
    r = git("merge", "--no-edit", ref)
    if r.returncode:
        names = git("diff", "--name-only", "--diff-filter=U").stdout.split()
        git("merge", "--abort")
        sys.exit(f"Konflikt beim Einmischen von {ref} in: {', '.join(names)} – nichts hochgeladen. "
                 "Bei sw.js/AENDERUNGEN.md: neueste Version nehmen und fertig.py erneut ausführen.")


def main(a: list[str]) -> None:
    msg = next((x for x in a if not x.startswith("--")), "")
    if not msg:
        sys.exit(__doc__)
    cur = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if cur in ("main", "HEAD"):
        sys.exit(f"Abbruch: auf „{cur}“ wird nicht hochgeladen.")
    git("add", "-A")
    hits = scan(git("diff", "--cached", "-U0").stdout)
    if hits:
        git("reset", "-q")
        sys.exit("Abbruch – mögliche persönliche Daten:\n  " + "\n  ".join(hits[:10]))
    if "--ohne-tests" not in a:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-rf", "-p", "no:warnings"], cwd=ROOT,
                           capture_output=True, text=True)
        last = ([ln for ln in r.stdout.splitlines() if ln.strip()] or ["?"])[-1]
        if r.returncode:
            failed = [ln[7:].split(" - ")[0] for ln in r.stdout.splitlines() if ln.startswith("FAILED ")]
            sys.exit("Abbruch – Tests rot: " + last + "".join("\n  " + f for f in failed[:5]))
        print("Tests: " + last.strip("= "))
    if git("diff", "--cached", "--quiet").returncode:
        extra = os.environ.get("YPA_COMMIT_ZUSATZ", "").strip()
        git("commit", "-q", "-m", msg + ("\n\n" + extra if extra else ""), check=True)
    for ref in (BRANCH, cur):
        git("fetch", "-q", "origin", ref)
        merge(f"origin/{ref}")
    targets = [cur] + ([BRANCH] if "--einbauen" in a and cur != BRANCH else [])
    for t in targets:
        push(t if t == cur else f"HEAD:{t}", t)


def push(spec: str, name: str) -> None:
    """Push ohne force; mehrere Versuche bei Netzfehlern."""
    for i in range(4):
        r = git("push", "-q", *(["-u"] if ":" not in spec else []), "origin", spec)
        if not r.returncode:
            print(f"Hochgeladen: {name} @ {git('rev-parse', '--short', 'HEAD').stdout.strip()}")
            return
        if "rejected" in r.stderr:
            break
        time.sleep(2 ** (i + 1))
    sys.exit(f"Push nach {name} fehlgeschlagen: " + r.stderr.strip()[-300:])


if __name__ == "__main__":
    main(sys.argv[1:])
