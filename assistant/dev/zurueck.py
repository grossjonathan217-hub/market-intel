"""Prüft alle Zurück-Pfeile: öffnet jede Seite/jedes Blatt der App, tippt auf ‹ und meldet, was nicht zugeht.

    python dev/zurueck.py [owner|guest|free|pro] [muster]
    python dev/zurueck.py guest heute|einrichtung|cockpit|profil|listen  alle Antipp-Flächen dieses Tabs durchgehen

Startet den Test-Server bei Bedarf selbst. Gesucht werden Funktionen ohne Pflicht-Argumente,
die listPage(…), pageBar(…) oder sheet(…) aufrufen. Ausgabe: nur Fehler + Zusammenfassung.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HTML = os.path.join(ROOT, "app", "web", "index.html")
OPEN = re.compile(r"listPage\(|pageBar\(|\bsheet\(")
DEF = re.compile(r"^(?:window\.(\w+)\s*=\s*(?:async\s*)?\(\s*\)\s*=>|(?:async\s+)?function\s+(\w+)\s*\(\s*\)\s*\{)", re.M)
SKIP = {"start", "logout", "renderToday", "renderMore", "renderAdmin", "loadToday", "refreshHint"}


def openers(text: str, muster: str = "") -> list[str]:
    """Funktionen ohne Argumente, die eine Seite oder ein Blatt öffnen."""
    hits = list(DEF.finditer(text))
    out = []
    for i, m in enumerate(hits):
        name = m.group(1) or m.group(2)
        body = text[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(text)][:6000]
        if name in SKIP or name.startswith("admin") and "guest" in sys.argv:
            continue
        if OPEN.search(body) and (not muster or muster.lower() in name.lower()):
            out.append(name)
    return sorted(set(out))


NODE = r"""
const {chromium} = require('playwright'); const fs = require('fs'), path = require('path');
(async () => {
  const [who, names] = [process.argv[2], JSON.parse(process.argv[3])];
  const b = await chromium.launch();
  const c = await b.newContext({viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true});
  const ck = JSON.parse(fs.readFileSync(path.join(process.argv[4], '.cookies.json')));
  await c.addCookies(Object.entries(ck[who]).map(([name, value]) => ({name, value, url: 'http://127.0.0.1:8765'})));
  const p = await c.newPage(); p.on('dialog', d => d.dismiss().catch(() => {}));
  await p.goto('http://127.0.0.1:8765/app/'); await p.waitForTimeout(1500);
  await p.evaluate(() => localStorage.setItem('ypa-wx-loc', 'no'));
  const res = [];
  const TAB = names[0] && names[0].startsWith('@@') ? names[0].slice(2) : '';
  if (TAB){   // alle Antipp-Flächen eines Tabs (und was sie öffnen)
    await p.evaluate((t) => show(t), TAB); await p.waitForTimeout(4000);
    await p.evaluate(() => document.querySelectorAll('details').forEach(d => d.open = true)); await p.waitForTimeout(800);
    const L = await p.evaluate((t) => [...new Set([...document.querySelectorAll('#' + t + ' [onclick]')].map(e => e.getAttribute('onclick')))].filter(x => !/^(show\(|toggle|seenNew\('[a-z]+'\)$|localStorage|this\.|event)/.test(x) && !/(logout|delete|Delete|del[A-Z]|remove|leave|switchUsage|cancel|kuendig)/i.test(x)), TAB);
    names.splice(0, 1, ...L.map(x => '@' + x));
  }
  for (const n of names){
    await p.evaluate(() => document.querySelectorAll('.sheet-bg, .ablk-bg').forEach(x => x.remove()));
    if (n.startsWith('@')){   // Code aus einem onclick
      await p.evaluate((t) => { document.querySelectorAll('.sheet-bg, .ablk-bg').forEach(x => x.remove()); if (current !== t) show(t); }, TAB); await p.waitForTimeout(500);
      const r0 = await p.evaluate(async (code) => { try { await Promise.race([Promise.resolve(eval(code)), new Promise(r => setTimeout(r, 2500))]); return 'ok'; } catch(e){ return 'Fehler: ' + e.message; } }, n.slice(1));
      await p.waitForTimeout(700);
      const nb = await p.evaluate(() => document.querySelectorAll('.sheet-bg').length);
      if (!nb){ const cur = await p.evaluate(() => current);
        if (cur === TAB){ res.push([n, r0 === 'ok' ? 'leer' : r0]); continue; }
        const bk = p.locator('#view .back:visible, .back:visible').first();
        if (!(await bk.count())){ res.push([n, 'Seite „' + cur + '“ ohne Zurück-Knopf']); continue; }
        try { await bk.click({timeout: 1500}); } catch(e){ res.push([n, 'Zurück-Knopf nicht antippbar (verdeckt?)']); continue; }
        await p.waitForTimeout(600);
        const c2 = await p.evaluate(() => current); res.push([n, c2 !== cur ? 'ok' : 'GEHT NICHT ZURÜCK']); continue; }
      const bk = p.locator('.sheet-bg').last().locator('[data-x], .bk').first();
      if (!(await bk.count())){ res.push([n, 'kein Zurück-Pfeil']); continue; }
      try { await bk.click({timeout: 1500}); } catch(e){ res.push([n, 'Pfeil nicht antippbar (verdeckt?)']); continue; }
      await p.waitForTimeout(600);
      res.push([n, (await p.evaluate(() => document.querySelectorAll('.sheet-bg').length)) < nb ? 'ok' : 'GEHT NICHT ZU']); continue;
    }
    const r = await p.evaluate(async (n) => { try { const f = window[n] || eval(n); if (typeof f !== 'function') return 'fehlt';
      await Promise.race([Promise.resolve(f()), new Promise(r => setTimeout(r, 2500))]); return 'ok'; } catch(e){ return 'Fehler: ' + e.message; } }, n).catch(e => 'Fehler: ' + e.message);
    await p.waitForTimeout(500);
    const before = await p.evaluate(() => document.querySelectorAll('.sheet-bg').length);
    if (!before){ res.push([n, r === 'ok' ? 'leer' : r]); continue; }
    const bk = p.locator('.sheet-bg').last().locator('[data-x], .bk').first();
    if (!(await bk.count())){ res.push([n, 'kein Zurück-Pfeil']); continue; }
    try { await bk.click({timeout: 1500}); } catch(e){ res.push([n, 'Pfeil nicht antippbar (verdeckt?)']); continue; }
    await p.waitForTimeout(600);
    const after = await p.evaluate(() => document.querySelectorAll('.sheet-bg').length);
    res.push([n, after < before ? 'ok' : 'GEHT NICHT ZU']);
  }
  console.log(JSON.stringify(res)); await b.close();
})();
"""


def server_up() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/app/", timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


def main(argv: list[str]) -> int:
    who = argv[0] if argv and argv[0] in ("owner", "guest", "free", "pro") else "guest"
    muster = next((a for a in argv if a not in ("owner", "guest", "free", "pro")), "")
    tabs = {"heute": "today", "einrichtung": "setup", "cockpit": "cockpit", "profil": "more", "listen": "todos"}
    names = ["@@" + tabs[muster]] if muster in tabs else openers(open(HTML, encoding="utf-8").read(), muster)
    proc = None
    if not server_up():
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            time.sleep(0.5)
            if server_up() and os.path.exists(os.path.join(HERE, ".cookies.json")):
                break
    try:
        js = os.path.join(HERE, ".zurueck.js")
        open(js, "w").write(NODE)
        out = subprocess.run(["node", js, who, json.dumps(names), HERE], capture_output=True, text=True, timeout=900)
        res = json.loads((out.stdout.strip().splitlines() or ["[]"])[-1])
    finally:
        if proc:
            proc.terminate()
    bad = [(n, s) for n, s in res if s not in ("ok", "leer")]
    for n, s in bad:
        print(f"✗ {n}: {s}")
    ok = sum(1 for _, s in res if s == "ok")
    print(f"{ok} Seiten gehen mit ‹ zu · {len(bad)} Probleme · {len(res) - ok - len(bad)} ohne Seite ({who})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
