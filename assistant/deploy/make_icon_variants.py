"""Erzeugt die Premium-/Pro-Varianten des Komet-Symbols (Gold, Silber) als SVG und PNG in app/web/icons/.

Gleiches Logo wie komet.svg – nur die Farben werden getauscht.
Aufruf: python deploy/make_icon_variants.py   (PNGs braucht Playwright mit Chromium)
"""
import os
import re
import subprocess

DIR = os.path.join(os.path.dirname(__file__), "..", "app", "web", "icons")
SRC = open(os.path.join(DIR, "komet.svg"), encoding="utf-8").read()
# Farbe im Original -> Rolle
ROLE = {"#4a8cff": "glow", "#86c4ff": "r1", "#5d9cf8": "r2", "#3a66e6": "r3", "#6eaeff": "d1", "#4c8ef3": "d2",
        "#4d8dff": "ba", "#4d8ef5": "bb", "#3f7cff": "h1", "#2f5fe0": "h2", "#1b2f80": "h3", "#9cc4ff": "s1",
        "#a9ccff": "s2", "#6f8fd6": "sm", "#5b78b8": "dots"}
VARIANTS = {
    "gold": {"r1": "#fff0b8", "r2": "#f3c75a", "r3": "#c98a1e", "glow": "#ffc94a", "ba": "#ffc24a", "d1": "#ffe38f",
             "d2": "#e9b440", "bb": "#f0b840", "h1": "#ffbf3f", "h2": "#d9962a", "h3": "#5a3d10", "s1": "#ffe7a6",
             "s2": "#fff0c4", "sm": "#d6b46a", "dots": "#a88a4e"},
    "silber": {"r1": "#ffffff", "r2": "#d6dbe5", "r3": "#8f98ab", "glow": "#cfd8ea", "ba": "#dfe6f3", "d1": "#f2f5fa",
               "d2": "#c3cad8", "bb": "#e0e6f0", "h1": "#dfe8ff", "h2": "#aab4c8", "h3": "#2a3350", "s1": "#eef2fa",
               "s2": "#f6f8fc", "sm": "#a4acbc", "dots": "#7a8090"},
}
PNG_JS = """
const {chromium}=require('playwright');const [svg,out,size]=process.argv.slice(1);
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:+size,height:+size}});
await p.setContent(`<style>html,body{margin:0}svg{display:block;width:${size}px;height:${size}px}</style>`+require('fs').readFileSync(svg,'utf8'));
await p.screenshot({path:out});await b.close();})();
"""

for name, pal in VARIANTS.items():
    svg = SRC
    for col, role in ROLE.items():
        svg = re.sub(re.escape(col), pal[role], svg, flags=re.IGNORECASE)
    path = os.path.join(DIR, f"komet-{name}.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    for size in (180, 192, 512):
        subprocess.run(["node", "-e", PNG_JS, path, os.path.join(DIR, f"komet-{name}-{size}.png"), str(size)], check=True)
    print("fertig:", name)
