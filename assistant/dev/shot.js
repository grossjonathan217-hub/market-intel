// Screenshot der lokalen Test-App (vorher: python dev/server.py &).
// node dev/shot.js [owner|guest] "<JS nach dem Laden, z. B. show('todos')>" [name] [dark|light] [full]
// Gibt JS-Fehler und den Pfad aus. SHOT_MAX=3000 = längere Rückgabe des JS (Standard 300 Zeichen). Bilder landen in dev/shots/ (nicht im Repo).
const {chromium} = require('playwright'); const fs = require('fs'), path = require('path');
(async () => {
  const [who = 'owner', js = '', name = 'shot', theme, full] = process.argv.slice(2); const dark = theme === 'dark';
  const b = await chromium.launch();
  const c = await b.newContext({viewport: {width: +(process.env.SHOT_W || 390), height: 844}, hasTouch: true, isMobile: true, colorScheme: dark ? 'dark' : 'light'});
  const ck = JSON.parse(fs.readFileSync(path.join(__dirname, '.cookies.json')));
  await c.addCookies(Object.entries(ck[who]).map(([name, value]) => ({name, value, url: 'http://127.0.0.1:8765'})));
  const p = await c.newPage(); const errs = [];
  p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.accept());
  await p.goto('http://127.0.0.1:8765/app/'); await p.waitForTimeout(1200);
  if (js) { const r = await p.evaluate(async ([code, max]) => { try { const AF = Object.getPrototypeOf(async function(){}).constructor; const v = /\breturn\b|;|\bawait\b/.test(code) ? await new AF(code)() : await eval(code); return v === undefined ? '' : String(v).slice(0, max); } catch (e) { return 'FEHLER: ' + e.message; } }, [js, +(process.env.SHOT_MAX || 300)]); if (r) console.log(r); }
  await p.waitForTimeout(700);
  const dir = path.join(__dirname, 'shots'); fs.mkdirSync(dir, {recursive: true});
  const out = path.join(dir, name + '.png'); await p.screenshot({path: out, fullPage: !!full});
  console.log(out); console.log(errs.length ? 'JS-Fehler: ' + errs.join(' | ') : 'keine JS-Fehler'); await b.close();
})();
