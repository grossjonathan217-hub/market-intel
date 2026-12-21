// Echte App-Bildschirme vom lokalen Test-Server (assistant/dev/server.py) in hoher Auflösung.
// node video/tools/aufnahme.mjs <app-checkout>/assistant <zielordner>
// Ergebnis: heute_oben.png, heute.png (ganze Seite ohne Menüleiste), chat_bg.png (je 390 pt breit, 3x)
import {createRequire} from 'module'; const {chromium} = createRequire(import.meta.url)('playwright');
import fs from 'fs'; import path from 'path';
const [appDir, ziel] = process.argv.slice(2); fs.mkdirSync(ziel, {recursive: true});
const ck = JSON.parse(fs.readFileSync(path.join(appDir, 'dev/.cookies.json')));
const b = await chromium.launch();
const c = await b.newContext({viewport: {width: 390, height: 844}, deviceScaleFactor: 3, hasTouch: true, isMobile: true, colorScheme: 'dark'});
await c.addCookies(Object.entries(ck.guest).map(([name, value]) => ({name, value, url: 'http://127.0.0.1:8765'})));
const p = await c.newPage();
const shot = async (n, full = false) => { await p.waitForTimeout(900); await p.screenshot({path: path.join(ziel, n + '.png'), fullPage: full}); console.log(n); };
await p.goto('http://127.0.0.1:8765/app/'); await p.waitForTimeout(1500);
// "Erste Schritte" ausblenden, damit die Heute-Seite wie im Alltag aussieht
await p.evaluate(() => { const a = [...document.querySelectorAll('a,button,span')].find(e => e.textContent.trim() === 'Ausblenden'); a && a.click(); });
await p.evaluate(() => show('today')); await shot('heute_oben');
await p.addStyleTag({content: '#tabs{display:none!important}'}); await shot('heute', true);
await p.addStyleTag({content: '#tabs{display:flex!important}'});
await p.evaluate(() => show('chat'));
// leerer Chat ohne den Hinweis „Neuer Chat“: Hintergrund für nachgebaute Chat-Blasen
await p.addStyleTag({content: '#msgs{visibility:hidden!important}'});
await shot('chat_bg');
await b.close();
