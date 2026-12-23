// Filmt die echte, laufende App Bild für Bild (30 fps, 402x874 pt wie ein 6,3"-iPhone, 3-fach) mit Statusleiste, Dynamic Island und Home-Balken.
//   node video/tools/app_film.mjs <projekt> [szene …] [--sicher]        (danach app_pruefen.py; App läuft über tools/app_server.py)
//   Zum Ansehen: --probe (jedes 15. Bild) oder --teil=3.2-4.1 (nur diese Sekunden der Szene neu, der Rest bleibt)
// <projekt>/app_film.mjs exportiert: default {port, cookies, zeit, fps, vorher, szenen: {name: {wer, sek, uhr, css, vor, bild, heben}}}
//   vor():  einmal in der Seite (async).  bild(t): in der Seite, je Bild; t in Sekunden. Helfer in der Seite: K.einmal(id, wenn, fn), K.ease(x), K.feder(x), K.seg(t,a,b)
//   heben:  {id: {sel, t, weg: [von, bis], rand}}  -> freigestelltes Element el_<id>.png (4-fach) bei Zeit t; im Zeitraum weg ist es auf dem Bildschirm unsichtbar
//           {id: {sel, live: [von, bis], r}}  -> bewegliches Element (r: Eckenradius in pt, z. B. für Zeilen einer Liste, die selbst keine runden Ecken haben): Lage je Bild in meta.json (el.<id>.live), der Compositor schneidet es direkt aus dem laufenden Bild
//   finger: [{t, sel}, {von, bis, xy}]  -> dezenter Tipp-Punkt: tippt bei t auf ein Element bzw. zieht die Seite mit
//   frei:   true = durchsichtiger Hintergrund (PNG, z. B. Uhr des Sperrbildschirms über einem Clip)
//   html:   statt der App eine eigene Seite (Sperrbildschirm, Home-Bildschirm)
//   F.status = {id: [uhrzeit, balken]}: Seiten OHNE Statusleiste aufnehmen und build/app/status_<id>.png einzeln – der Compositor legt sie fest über alle Übergänge (wie beim echten iPhone)
// Ergebnis: <projekt>/build/app/<szene>/0000.jpg und meta.json (Lage der Elemente in pt)
import {createRequire} from 'module'; const {chromium} = createRequire(import.meta.url)('playwright');
import fs from 'fs'; import os from 'os'; import path from 'path'; import {pathToFileURL} from 'url';
const projekt = path.resolve(process.argv[2]), nur = process.argv.slice(3).filter(x => !x.startsWith('--')), probe = process.argv.includes('--probe'), sicher = process.argv.includes('--sicher'), teil = process.argv.find(x => x.startsWith('--teil='))?.slice(7).split('-').map(Number);
const F = (await import(pathToFileURL(path.join(projekt, 'app_film.mjs')))).default, fps = F.fps || 30, url = `http://127.0.0.1:${F.port || 8765}`;
const ck = JSON.parse(fs.readFileSync(F.cookies)); const B = path.join(projekt, 'build', 'app'); fs.mkdirSync(B, {recursive: true});
const ios = (uhr, hell, app, status = true, balken = true) => (app ? `<div id="ios-kante" style="position:fixed;left:0;top:0;width:402px;height:66px;z-index:2147483645;pointer-events:none;backdrop-filter:blur(9px);background:linear-gradient(rgba(3,8,28,.86),rgba(3,8,28,.55));-webkit-mask:linear-gradient(#000 55%,transparent)"></div>` : '') + (!status ? '' : `<div id="ios-oben" style="position:fixed;left:0;top:0;width:402px;height:62px;z-index:2147483646;pointer-events:none;color:${hell || '#fff'};font:600 17px/1 Inter,-apple-system,sans-serif">
 <div style="position:absolute;left:0;top:23px;width:138px;text-align:center;letter-spacing:-.2px">${uhr}</div>
 <div style="position:absolute;left:138.5px;top:14px;width:125px;height:36.5px;border-radius:19px;background:#000"></div>
 <svg style="position:absolute;left:293px;top:23px" width="78" height="14" viewBox="0 0 78 14" fill="currentColor"><rect x="0" y="8" width="3.2" height="4.6" rx="1"/><rect x="5" y="5.6" width="3.2" height="7" rx="1"/><rect x="10" y="3" width="3.2" height="9.6" rx="1"/><rect x="15" y=".4" width="3.2" height="12.2" rx="1"/>
 <path d="M33.6 2.6c2.4 0 4.6.95 6.2 2.5.12.12.32.12.44 0l1.2-1.2a.33.33 0 0 0 0-.47 11.2 11.2 0 0 0-15.7 0 .33.33 0 0 0 0 .47l1.2 1.2c.12.12.32.12.44 0a8.9 8.9 0 0 1 6.2-2.5zm0 3.9c1.3 0 2.55.48 3.5 1.36.13.12.33.12.45 0l1.2-1.22a.34.34 0 0 0 0-.48 7.5 7.5 0 0 0-10.3 0 .34.34 0 0 0 0 .48l1.2 1.22c.12.12.32.12.45 0a5.2 5.2 0 0 1 3.5-1.36zm2.3 3.1a.33.33 0 0 0 0-.48 3.6 3.6 0 0 0-4.6 0 .33.33 0 0 0 0 .48l2.07 2.1c.13.12.34.12.46 0z"/>
 <rect x="48.6" y=".9" width="24" height="11.6" rx="3.6" fill="none" stroke="currentColor" stroke-opacity=".4"/><path d="M74 4.8v3.9c.8-.33 1.3-1.1 1.3-1.95S74.800 5.130 74 4.800z" fill-opacity=".45"/><rect x="50.200" y="2.500" width="20.800" height="8.400" rx="2.300"/></svg></div>` + (!balken ? '' : `
 <div id="ios-unten" style="position:fixed;left:129.500px;bottom:8px;width:143px;height:5px;border-radius:3px;background:${hell || '#fff'};z-index:2147483646;pointer-events:none"></div>`));
const helfer = () => {
  const alt = new WeakMap(), da = new Set();
  window.K = {
    einmal(id, wenn, fn) { if (wenn && !da.has(id)) { da.add(id); return fn(); } },
    seg: (t, a, b) => Math.max(0, Math.min(1, (t - a) / (b - a))), ease: x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2, aus: x => 1 - Math.pow(1 - x, 4),
    feder: x => x <= 0 ? 0 : 1 - Math.exp(-6.2 * x) * Math.cos(9.5 * x),
    finger(L, t) {      // dezenter Fingertipp, damit man sieht, wie die App bedient wird: {t, sel} tippt auf ein Element, {von, bis, xy} zieht die Seite mit
      let d = document.getElementById('finger'), o = 0, g = 1; if (!d) { document.body.insertAdjacentHTML('beforeend', '<div id="finger" style="position:fixed;left:-26px;top:-26px;width:52px;height:52px;border-radius:50%;z-index:2147483000;pointer-events:none;background:radial-gradient(circle,rgba(255,255,255,.46) 0,rgba(255,255,255,.34) 60%,rgba(255,255,255,.20) 100%);box-shadow:0 0 0 1.5px rgba(255,255,255,.62),0 3px 14px rgba(0,0,0,.38)"></div>'); d = document.getElementById('finger'); d.ort = {}; }
      L.forEach((x, i) => { const a = x.t ?? x.von, e = x.t ?? x.bis, w = x.t !== undefined; if (t < a - .46 || t > e + .42) return; const r = w && t < a ? document.querySelector(x.sel)?.getBoundingClientRect() : null; if (r?.width) d.ort[i] = [r.x + r.width / 2, r.y + r.height / 2]; if (!w) d.ort[i] = [x.xy[0], x.xy[1] - scrollY]; if (!d.ort[i]) return;
        const da = K.seg(t, a - .46, a - .14), dr = K.seg(t, a - .14, a), weg = K.seg(t, e + .06, e + .42); o = da * (1 - weg); g = 1.4 - .4 * K.aus(da) - .2 * dr + .42 * K.aus(weg); d.style.transform = `translate(${d.ort[i][0].toFixed(2)}px,${d.ort[i][1].toFixed(2)}px) scale(${g.toFixed(3)})`; });
      d.style.opacity = o; },
    neue() { for (const a of document.getAnimations()) if (!alt.has(a)) { try { a.pause(); a.currentTime = 0; } catch (e) {} alt.set(a, 0); } },       // gerade in bild() gestartete Animationen beginnen exakt bei 0 (sonst laufen sie in Echtzeit davon)
    schritt(ms) { for (const a of document.getAnimations()) { if (!alt.has(a)) { try { a.pause(); } catch (e) {} alt.set(a, +a.currentTime || 0); } const z = alt.get(a) + ms; alt.set(a, z); try { a.currentTime = z; } catch (e) {} } },
  };
};
// Diese Schalter sorgen dafür, dass jedes Bild vollständig gezeichnet ist (sonst fehlen gelegentlich Kacheln)
const starte = () => chromium.launch({args: ['--disable-partial-raster', '--disable-checker-imaging', '--run-all-compositor-stages-before-draw', '--disable-new-content-rendering-timeout', '--disable-threaded-animation', '--disable-threaded-scrolling', '--disable-low-res-tiling', '--force-gpu-mem-available-mb=3000']}); const b = await starte(), namen = Object.keys(F.szenen).filter(n => !nur.length || nur.includes(n)).sort((x, y) => F.szenen[y].sek - F.szenen[x].sek);
async function drehe(name, b) {
  const s = F.szenen[name], ordner = path.join(B, name); if (!teil) fs.rmSync(ordner, {recursive: true, force: true}); fs.mkdirSync(ordner, {recursive: true});
  const c = await b.newContext({viewport: {width: 402, height: 874}, deviceScaleFactor: 3, hasTouch: true, isMobile: true, colorScheme: 'dark', bypassCSP: true, timezoneId: 'Europe/Berlin', locale: 'de-DE'});
  const p = await c.newPage(), fehler = []; p.on('pageerror', e => fehler.push(e.message.slice(0, 160))); p.on('dialog', d => d.accept());
  await p.clock.install({time: new Date(s.zeit || F.zeit)});
  if (s.html) { fs.writeFileSync(path.join(ordner, '..', name + '.html'), s.html(projekt)); await p.goto(pathToFileURL(path.join(B, name + '.html')).href); await p.evaluate(helfer); await p.waitForTimeout(500); }
  else {
    const cdp = await c.newCDPSession(p); await cdp.send('Emulation.setSafeAreaInsetsOverride', {insets: {top: 62, bottom: 34, left: 0, right: 0}});
    await c.addCookies(Object.entries(ck[s.wer || 'guest']).map(([name, value]) => ({name, value, url})));
    await p.goto(url + '/app/'); await p.waitForFunction(() => typeof show === 'function', null, {timeout: 20000}); await p.evaluate(helfer);
    await p.evaluate(() => localStorage.setItem('ypa-onb-hide', '1')); await p.waitForTimeout(900);
  }
  if (s.css || F.css) await p.addStyleTag({content: (F.css || '') + (s.css || '')});
  if (s.vor) await p.evaluate(s.vor); await p.waitForTimeout(700); if (F.nach && !s.html) await p.evaluate(F.nach);
  await p.evaluate(h => { document.getElementById('ios-oben')?.remove(); document.getElementById('ios-unten')?.remove(); document.body.insertAdjacentHTML('beforeend', h); }, ios(s.uhr ?? F.uhr ?? '7:12', s.hell, !s.html, !F.status));
  await p.evaluate(`window.__bild = ${(s.bild || (() => {})).toString()}`);
  await p.clock.pauseAt(new Date(await p.evaluate(() => Date.now()) + 50));                             // ab hier vergeht die Zeit in der App nur noch Bild für Bild (sonst laufen Timer in Echtzeit, z. B. verschwinden Hinweise zu früh)
  const meta = {fps, bilder: Math.round(s.sek * fps), el: {}}, H = s.heben || {};
  for (let f = 0; f < meta.bilder; f++) {
    const t = f / fps;
    if (f) await p.clock.runFor(1000 / fps | 0);
    await p.evaluate(({t, ms, L}) => { K.schritt(ms); const z = window.__bild(t); K.neue(); if (L) K.finger(L, t); return z; }, {t, ms: f ? 1000 / fps : 0, L: s.finger});
    for (const [id, h] of Object.entries(H)) if (Math.round(h.t * fps) === f) {
      const el = p.locator(h.sel).first(); if (!await el.count()) { fehler.push('fehlt: ' + h.sel); continue; }
      const r = await el.evaluate(e => { e.style.opacity = ''; const q = e.getBoundingClientRect(), z = getComputedStyle(e); return {x: q.x, y: q.y, w: q.width, h: q.height, r: parseFloat(z.borderTopLeftRadius) || 0}; });
      if (h.r) r.r = h.r; meta.el[id] = r; if (h.weg) r.weg = h.weg; const m = h.rand ?? 0;
      await p.evaluate(sel => { const e = document.querySelector(sel); const st = document.createElement('style'); st.id = 'frei'; st.textContent = 'html,body{background:transparent!important}body *{visibility:hidden!important}html::before,html::after,body::before,body::after,body *::before,body *::after{visibility:hidden!important}[data-frei],[data-frei] *{visibility:visible!important}[data-frei]::before,[data-frei]::after,[data-frei] *::before,[data-frei] *::after{visibility:visible!important}'; e.setAttribute('data-frei', '1'); document.head.appendChild(st); }, h.sel);
      await p.screenshot({path: path.join(B, `el_${id}.png`), omitBackground: true, clip: {x: r.x - m, y: r.y - m, width: r.w + 2 * m, height: r.h + 2 * m}});
      await p.evaluate(() => { document.getElementById('frei')?.remove(); document.querySelectorAll('[data-frei]').forEach(e => e.removeAttribute('data-frei')); });
    }
    for (const [id, h] of Object.entries(H)) if (h.live && t >= h.live[0] && t <= h.live[1]) {
      const r = await p.locator(h.sel).first().evaluate(e => { const q = e.getBoundingClientRect(); return [q.x, q.y, q.width, q.height, parseFloat(getComputedStyle(e).borderTopLeftRadius) || 0].map(v => +v.toFixed(2)); }); if (h.r) r[4] = h.r;
      (meta.el[id] ||= {x: r[0], y: r[1], w: r[2], h: r[3], r: r[4], live: {}}).live[f] = r;
    }
    await p.evaluate(({H, t}) => { for (const h of H) { const e = document.querySelector(h.sel); if (!e || !h.weg) continue; if (t >= h.weg[0] && t < h.weg[1]) { e.style.opacity = '0'; e.dataset.weg = 1; } else if (e.dataset.weg) { e.style.opacity = ''; delete e.dataset.weg; } } }, {H: Object.values(H), t});
    if (teil ? t >= teil[0] && t <= teil[1] : !probe || f % 15 === 0 || f === meta.bilder - 1) {                          // mit --sicher: so lange aufnehmen, bis zwei Bilder gleich groß sind (fehlende Kacheln ändern die Größe deutlich); doppelt so langsam
      const wie = s.frei ? {omitBackground: true} : {type: 'jpeg', quality: 95}; let a = await p.screenshot(wie);
      for (let v = 0; v < 6 && sicher; v++) { const n = await p.screenshot(wie), gleich = Math.abs(n.length - a.length) < .002 * a.length; a = n; if (gleich) break; if (v === 5) fehler.push('Bild ' + f + ' unruhig'); }
      fs.writeFileSync(path.join(ordner, String(f).padStart(4, '0') + (s.frei ? '.png' : '.jpg')), a);
    }
  }
  fs.writeFileSync(path.join(ordner, 'meta.json'), JSON.stringify(meta, null, 1)); await c.close();
  console.log(name, meta.bilder, 'Bilder', fehler.length ? 'FEHLER: ' + [...new Set(fehler)].join(' | ').slice(0, 400) : 'ok');
}
if (F.status && (!nur.length || nur.includes('status'))) for (const [id, [uhr, balken]] of Object.entries(F.status)) {   // Statusleiste, Dynamic Island und Home-Balken einzeln, durchsichtig
  const c = await b.newContext({viewport: {width: 402, height: 874}, deviceScaleFactor: 3}), p = await c.newPage(); await p.setContent('<!doctype html><body style="margin:0;background:transparent"></body>'); await p.evaluate(h => document.body.insertAdjacentHTML('beforeend', h), ios(uhr, '#fff', false, true, balken));
  await p.waitForTimeout(300); await p.screenshot({path: path.join(B, `status_${id}.png`), omitBackground: true}); await c.close();
}
// je Kern ein eigener Browser (in einem gemeinsamen zeichnet nur ein Prozess, das dauert doppelt so lange); längste Szenen zuerst
await b.close(); await Promise.all(Array.from({length: Math.min(namen.length, Number(process.env.PROZESSE) || os.cpus().length)}, async () => { const eigen = await starte(); while (namen.length) await drehe(namen.shift(), eigen); await eigen.close(); }));
