"""Wie schnell sind die Seiten da? Öffnet jede Seite wie ein Nutzer und misst, bis echter Inhalt steht.

    python dev/tempo.py [guest|owner|free|pro] [seite …] [--kalender 1.5] [--netz 120]

Spielt langsames Internet nach: --netz = Millisekunden je Anfrage, --kalender = Sekunden, die iCloud braucht.
„1. Mal“ = App gerade geöffnet (3 s Vorlauf), „wieder“ = App neu gestartet (Daten schon auf dem Handy).
Startet einen eigenen Test-Server. Ausgabe: Tabelle in Millisekunden, ✗ = langsamer als 450 ms.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
GRENZE = 450
# Name: (öffnen, fertig-wenn)
TOP = "[...document.querySelectorAll('.sheet-bg')].pop()"
DA = f"(() => {{ const p = {TOP}; return !!p && p.innerText.length > 40 && !/Lädt|Lade /.test(p.innerText) && !p.querySelector('.ldc'); }})()"
def VIEW(v): return f"(() => {{ const e = document.querySelector('#{v}'); return e.innerText.length > 40 && !e.querySelector('.ldc'); }})()"
SEITEN = {
    "kalender": ("todayPage('planung')", "!!document.querySelector('.calm-g:nth-child(2) .calm-d .c')"),
    "kalender+1": ("todayPage('planung');setTimeout(()=>document.querySelector('.calm [data-n]').click(),60)",
                   "document.querySelector('.calm-g:nth-child(2)')?.dataset.k?.endsWith('-' + (new Date().getMonth() + 1) % 12) && !!document.querySelector('.calm-g:nth-child(2) .calm-d')"),
    "listen": ("todayPage('listen')", DA), "erinnerungen": ("remPage()", DA), "mitschriften": ("notesPage()", DA),
    "lernen": ("lernPage()", DA), "finanzen": ("finPage()", DA), "licht": ("homePage()", DA),
    "routinen": ("routinesSheet()", DA), "morgenbrief": ("briefSheet()", DA), "abos": ("watchSheet()", DA),
    "dokumente": ("docsSheet()", DA), "geschenke": ("giftsPage()", DA), "ruhe": ("fokusPage()", DA),
    "unterwegs": ("abPage()", DA), "bericht": ("monthReport()", DA), "familie": ("familySheet()", DA),
    "datenschutz": ("privacyPage()", DA), "verlauf": ("show('history')", VIEW("history")),
    "einrichtung": ("show('setup')", VIEW("setup")), "profil": ("show('more')", VIEW("more")),
}

NODE = r"""
const {chromium} = require('playwright'), fs = require('fs'), path = require('path');
(async () => {
  const [who, S, netz, here] = [process.argv[2], JSON.parse(process.argv[3]), +process.argv[4], process.argv[5]];
  const U = 'http://127.0.0.1:8765', b = await chromium.launch(), out = {};
  const ck = JSON.parse(fs.readFileSync(path.join(here, '.cookies.json')));
  const c = await b.newContext({viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true, serviceWorkers: 'block', bypassCSP: true});
  await c.addCookies(Object.entries(ck[who]).map(([name, value]) => ({name, value, url: U})));
  await c.addInitScript(() => localStorage.setItem('ypa-wx-loc', 'no'));
  for (const runde of ['erst', 'wieder']){
    const p = await c.newPage(); p.on('pageerror', e => (out._fehler = out._fehler || []).push(String(e).slice(0, 120)));
    await p.route('**/app/api/**', async r => { await new Promise(f => setTimeout(f, netz)); await r.continue().catch(() => {}); });
    let t0 = Date.now(); await p.goto(U + '/app/'); await p.waitForFunction(() => (document.querySelector('#today') || {}).innerText?.length > 200, null, {polling: 20, timeout: 20000});
    (out.start = out.start || {})[runde] = Date.now() - t0;
    await p.waitForTimeout(2500);
    for (const [n, [auf, da]] of Object.entries(S)){
      const ms = await p.evaluate(async ([auf, da]) => { const t = performance.now(); try { (0, eval)(auf); } catch(e){ return -1; }
        while (performance.now() - t < 3500){ await new Promise(f => setTimeout(f, 10)); try { if ((0, eval)(da)) return Math.round(performance.now() - t); } catch(_){} } return -1; }, [auf, da]);
      (out[n] = out[n] || {})[runde] = ms; if (process.env.LAUT) console.error(runde, n, ms);
      await p.evaluate(() => { document.querySelectorAll('.sheet-bg').forEach(e => e.remove()); show('today'); }); await p.waitForTimeout(150);
    }
    await p.close();
  }
  console.log(JSON.stringify(out)); await b.close();
})();
"""


def tabelle(res: dict, grenze: int = GRENZE) -> list[str]:
    """Zeilen „Seite  1. Mal  wieder“ – langsamste zuerst."""
    f = lambda v: "–".rjust(6) if v is None or v < 0 else f"{v:>6}" + ("✗" if v > grenze else " ")  # noqa: E731
    rows = [(k, v.get("erst"), v.get("wieder")) for k, v in res.items() if isinstance(v, dict)]
    rows.sort(key=lambda r: -max(r[1] or 0, r[2] or 0))
    out = [f"{'Seite':<14}{'1. Mal':>7}{'wieder':>8}  (ms)"] + [f"{k:<14}{f(a)} {f(b)}" for k, a, b in rows]
    slow = [k for k, a, b in rows if max(a or 0, b or 0) > grenze]
    return out + [f"✗ langsam: {', '.join(slow)}" if slow else "✓ alles schnell"] + [f"JS-Fehler: {e}" for e in res.get("_fehler", [])]


def main(argv: list[str]) -> int:
    opt = lambda n, d: float(argv[argv.index(n) + 1]) if n in argv else d  # noqa: E731
    kal, netz = opt("--kalender", 1.5), opt("--netz", 120)
    words = [a for i, a in enumerate(argv) if not a.startswith("--") and not (i and argv[i - 1].startswith("--"))]
    who = next((w for w in words if w in ("guest", "owner", "free", "pro")), "guest")
    sel = [w for w in words if w in SEITEN] or list(SEITEN)
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/app/", timeout=2)
        print("Port 8765 ist belegt – erst den Test-Server beenden: pkill -f dev/server.py")
        return 1
    except OSError:
        pass
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py")], env={**os.environ, "YPA_LANGSAM": str(kal)},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            time.sleep(0.5)
            try:
                urllib.request.urlopen("http://127.0.0.1:8765/app/", timeout=2)
                break
            except OSError:
                continue
        r = subprocess.run(["node", "-e", NODE, "x", who, json.dumps({k: SEITEN[k] for k in sel}), str(netz), HERE],
                           stdout=subprocess.PIPE, stderr=None if os.environ.get("LAUT") else subprocess.PIPE, text=True, timeout=300)
    finally:
        srv.terminate()
    if not r.stdout.strip():
        print((r.stderr or "")[-800:])
        return 1
    print("\n".join(tabelle(json.loads(r.stdout.strip().split("\n")[-1]))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
