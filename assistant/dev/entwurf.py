"""Entwürfe (statische HTML-Mockups) in Bilder verwandeln – ohne Test-Server.

Eine Entwurfs-Datei enthält Handy-Bildschirme als <section class="screen" data-name="Heute"> … </section>
(je 390×844). Das Werkzeug nimmt jeden Bildschirm einzeln auf und baut Tafeln (mehrere nebeneinander, mit Titel).

  python dev/entwurf.py dev/entwuerfe/a.html                 alle Bildschirme + Tafeln (je 5 pro Tafel)
  python dev/entwurf.py dev/entwuerfe/a.html --pro-tafel 4   4 pro Tafel
  python dev/entwurf.py dev/entwuerfe/a.html --liste         nur die Namen der Bildschirme (Text)
  python dev/entwurf.py vergleich a.html b.html c.html       je Bildschirm eine Tafel: A, B, C nebeneinander
                                                             (→ dev/shots/vergleich_NN.png, gleiche Reihenfolge nötig)
Ausgabe: dev/shots/<datei>_tafelN.png (groß, für den Nutzer) und _klein.png (zum Selbst-Ansehen, spart Token).
"""
import os, re, sys

DEV = os.path.dirname(os.path.abspath(__file__)); SHOTS = os.path.join(DEV, "shots")
W, H = 390, 844


def screens(html: str) -> list[str]:
    """Namen aller Bildschirme in der Reihenfolge der Datei."""
    return re.findall(r'<section[^>]*class="[^"]*\bscreen\b[^"]*"[^>]*data-name="([^"]+)"', html)


def board_html(src, names, title: str) -> str:
    """Tafel: die genannten Bildschirme nebeneinander, darüber der Titel, darunter die Namen.
    names = [(index, name)] aus src – oder [(datei, index, name)] für Bildschirme aus verschiedenen Dateien."""
    names = [n if len(n) == 3 else (src, *n) for n in names]
    cells = "".join(f'<figure><div class="ph"><iframe src="{f}#{i}" scrolling="no"></iframe></div><figcaption>{n}</figcaption></figure>'
                    for f, i, n in names)
    return f"""<!doctype html><meta charset=utf-8><style>
body{{margin:0;padding:28px 32px 20px;background:#e9ebf0;font:600 22px -apple-system,system-ui,sans-serif;color:#1c2333}}
h1{{margin:0 0 18px;font-size:30px}}.row{{display:flex;gap:26px}}figure{{margin:0;text-align:center}}
.ph{{width:{W}px;height:{H}px;border-radius:44px;overflow:hidden;box-shadow:0 18px 40px rgba(20,30,60,.22);background:#fff}}
iframe{{width:{W}px;height:{H}px;border:0}}figcaption{{margin-top:12px;font-size:19px;color:#4a5264}}</style>
<h1>{title}</h1><div class="row">{cells}</div>"""


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "vergleich":
        return vergleich([os.path.abspath(a) for a in argv[1:] if not a.startswith("--")])
    path = os.path.abspath(argv[0])
    html = open(path, encoding="utf-8").read()
    names = screens(html)
    if "--liste" in argv:
        print(f"{len(names)} Bildschirme: " + " · ".join(names))
        return 0
    per = int(argv[argv.index("--pro-tafel") + 1]) if "--pro-tafel" in argv else 5
    title = (re.search(r"<title>([^<]+)</title>", html) or [None, os.path.basename(path)])[1]
    os.makedirs(SHOTS, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    solo_path = make_solo(path, html, base)
    import json, subprocess
    jobs, out = [], []
    for k in range(0, len(names), per):
        part = list(enumerate(names))[k:k + per]
        n = k // per + 1
        board = os.path.join(os.path.dirname(path), f".{base}_tafel{n}.html")
        open(board, "w", encoding="utf-8").write(board_html(os.path.basename(solo_path), part, f"{title} · {n}/{-(-len(names) // per)}"))
        jobs += _jobs(board, len(part), os.path.join(SHOTS, f"{base}_tafel{n}"))
        out.append(os.path.join(SHOTS, f"{base}_tafel{n}.png"))
    return _render(jobs, out, [solo_path], f"{len(names)} Bildschirme → {len(out)} Tafeln: ")


def make_solo(path: str, html: str, base: str) -> str:
    """Einzelansicht: #N zeigt nur Bildschirm N (ohne Rand), damit die Tafel ihn per iframe einbinden kann."""
    solo = html.replace("</head>", """<style>body.solo{margin:0!important;padding:0!important;background:none!important}
body.solo .screen{display:none!important}body.solo .screen.on{display:block!important;margin:0!important}</style>
<script>addEventListener('DOMContentLoaded',()=>{if(!location.hash)return;document.body.classList.add('solo');
const s=document.querySelectorAll('.screen')[+location.hash.slice(1)];if(s)s.classList.add('on');});</script></head>""", 1)
    solo_path = os.path.join(os.path.dirname(path), f".{base}_solo.html")
    open(solo_path, "w", encoding="utf-8").write(solo)
    return solo_path


def _jobs(board: str, count: int, stem: str) -> list[dict]:
    width = 64 + count * W + (count - 1) * 26
    return [{"url": "file://" + board, "w": width, "h": H + 140, "s": scale, "f": f"{stem}{suf}.png"}
            for scale, suf in ((2, ""), (1, "_klein"))]


def vergleich(paths: list[str]) -> int:
    """Je Bildschirm-Nummer eine Tafel mit demselben Bildschirm aus jedem Entwurf (A, B, C …)."""
    os.makedirs(SHOTS, exist_ok=True)
    drafts = []
    for p in paths:
        html = open(p, encoding="utf-8").read()
        base = os.path.splitext(os.path.basename(p))[0]
        drafts.append((p, screens(html), make_solo(p, html, base)))
    count = min(len(d[1]) for d in drafts)
    folder = os.path.dirname(paths[0])
    jobs, out, tmp = [], [], [d[2] for d in drafts]
    for i in range(count):
        title = re.sub(r"^\d+\s*·\s*", "", drafts[0][1][i])
        cells = [(os.path.relpath(solo, folder), i, f"{chr(65 + k)} · {os.path.basename(p).split('_')[-1][:-5].capitalize()}")
                 for k, (p, _n, solo) in enumerate(drafts)]
        board = os.path.join(folder, f".vergleich_{i + 1}.html")
        open(board, "w", encoding="utf-8").write(board_html("", cells, f"Seite {i + 1}/{count} · {title}"))
        jobs += _jobs(board, len(cells), os.path.join(SHOTS, f"vergleich_{i + 1:02d}"))
        out.append(os.path.join(SHOTS, f"vergleich_{i + 1:02d}.png"))
    return _render(jobs, out, tmp, f"{len(paths)} Entwürfe × {count} Seiten → {len(out)} Tafeln: ")


def _render(jobs: list[dict], out: list[str], tmp: list[str], msg: str) -> int:
    import json, subprocess
    js = """const {chromium}=require('playwright');(async()=>{const jobs=JSON.parse(process.argv[1]);const b=await chromium.launch();
const errs=new Set();for(const j of jobs){const p=await b.newPage({viewport:{width:j.w,height:j.h},deviceScaleFactor:j.s});
p.on('pageerror',e=>errs.add(String(e).slice(0,120)));for(const f of p.frames())f;await p.goto(j.url);await p.waitForTimeout(800);
await p.screenshot({path:j.f,fullPage:true});await p.close();}await b.close();console.log('JS-Fehler: '+([...errs].join('; ')||'keine'));})();"""
    r = subprocess.run(["node", "-e", js, json.dumps(jobs)], capture_output=True, text=True, timeout=300)
    errs = (r.stdout.strip() or r.stderr.strip()[-300:])
    for f in tmp + [j["url"][7:] for j in jobs]:
        try:
            os.remove(f)
        except OSError:
            pass
    print(msg + (" ".join(os.path.relpath(f) for f in out) if len(out) < 6 else f"{os.path.relpath(out[0])} … {os.path.basename(out[-1])}"))
    print(errs)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
