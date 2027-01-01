"""Entwürfe (statische HTML-Mockups) in Bilder verwandeln – ohne Test-Server.

Eine Entwurfs-Datei enthält Handy-Bildschirme als <section class="screen" data-name="Heute"> … </section>
(je 390×844). Das Werkzeug nimmt jeden Bildschirm einzeln auf und baut Tafeln (mehrere nebeneinander, mit Titel).

  python dev/entwurf.py dev/entwuerfe/a.html                 alle Bildschirme + Tafeln (je 5 pro Tafel)
  python dev/entwurf.py dev/entwuerfe/a.html --pro-tafel 4   4 pro Tafel
  python dev/entwurf.py dev/entwuerfe/a.html --liste         nur die Namen der Bildschirme (Text)
Ausgabe: dev/shots/<datei>_tafelN.png (groß, für den Nutzer) und _klein.png (zum Selbst-Ansehen, spart Token).
"""
import os, re, sys

DEV = os.path.dirname(os.path.abspath(__file__)); SHOTS = os.path.join(DEV, "shots")
W, H = 390, 844


def screens(html: str) -> list[str]:
    """Namen aller Bildschirme in der Reihenfolge der Datei."""
    return re.findall(r'<section[^>]*class="[^"]*\bscreen\b[^"]*"[^>]*data-name="([^"]+)"', html)


def board_html(src: str, names: list[str], title: str) -> str:
    """Tafel: die genannten Bildschirme nebeneinander, darüber der Titel, darunter die Namen."""
    cells = "".join(f'<figure><div class="ph"><iframe src="{src}#{i}" scrolling="no"></iframe></div><figcaption>{n}</figcaption></figure>'
                    for i, n in names)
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
    # Einzelansicht: #N zeigt nur Bildschirm N (ohne Rand), damit die Tafel ihn per iframe einbinden kann
    solo = html.replace("</head>", """<style>body.solo{margin:0!important;padding:0!important;background:none!important}
body.solo .screen{display:none!important}body.solo .screen.on{display:block!important;margin:0!important}</style>
<script>addEventListener('DOMContentLoaded',()=>{if(!location.hash)return;document.body.classList.add('solo');
const s=document.querySelectorAll('.screen')[+location.hash.slice(1)];if(s)s.classList.add('on');});</script></head>""", 1)
    solo_path = os.path.join(os.path.dirname(path), f".{base}_solo.html")
    open(solo_path, "w", encoding="utf-8").write(solo)
    import json, subprocess
    jobs, out = [], []
    for k in range(0, len(names), per):
        part = list(enumerate(names))[k:k + per]
        n = k // per + 1
        board = os.path.join(os.path.dirname(path), f".{base}_tafel{n}.html")
        open(board, "w", encoding="utf-8").write(board_html(os.path.basename(solo_path), part, f"{title} · {n}/{-(-len(names) // per)}"))
        width = 64 + len(part) * W + (len(part) - 1) * 26
        for scale, suf in ((2, ""), (1, "_klein")):
            jobs.append({"url": "file://" + board, "w": width, "h": H + 140, "s": scale,
                         "f": os.path.join(SHOTS, f"{base}_tafel{n}{suf}.png")})
        out.append(os.path.join(SHOTS, f"{base}_tafel{n}.png"))
    js = """const {chromium}=require('playwright');(async()=>{const jobs=JSON.parse(process.argv[1]);const b=await chromium.launch();
const errs=new Set();for(const j of jobs){const p=await b.newPage({viewport:{width:j.w,height:j.h},deviceScaleFactor:j.s});
p.on('pageerror',e=>errs.add(String(e).slice(0,120)));for(const f of p.frames())f;await p.goto(j.url);await p.waitForTimeout(800);
await p.screenshot({path:j.f,fullPage:true});await p.close();}await b.close();console.log('JS-Fehler: '+([...errs].join('; ')||'keine'));})();"""
    r = subprocess.run(["node", "-e", js, json.dumps(jobs)], capture_output=True, text=True, timeout=300)
    errs = (r.stdout.strip() or r.stderr.strip()[-300:])
    for f in [solo_path] + [j["url"][7:] for j in jobs]:
        try:
            os.remove(f)
        except OSError:
            pass
    print(f"{len(names)} Bildschirme → {len(out)} Tafeln: " + " ".join(os.path.relpath(f) for f in out))
    print(errs)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
