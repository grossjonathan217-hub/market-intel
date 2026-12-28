// Preisschilder für den Spot (Karton mit Öse) -> bilder/schild_129.png …;  node schilder.mjs
import { createRequire } from 'module'; import path from 'path'; import { fileURLToPath } from 'url';
const { chromium } = createRequire(import.meta.url)('playwright'), D = path.dirname(fileURLToPath(import.meta.url));
const schild = (preis, alt, dunkel) => { const [f, t, l] = dunkel ? ['#101a3e', '#ffffff', 'rgba(255,255,255,.55)'] : ['#fbf4e6', '#1d1a1f', 'rgba(40,30,30,.5)'];
  return `<!doctype html><meta charset=utf8><style>*{margin:0;box-sizing:border-box}body{width:460px;height:640px;background:transparent;font-family:'Inter Display',Inter,sans-serif;color:${t};-webkit-font-smoothing:antialiased}
  .p{font-weight:800;letter-spacing:-.03em;line-height:1;white-space:nowrap}</style><svg width="460" height="640" style="position:absolute;inset:0"><defs>
  <filter id="k" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".8 .7" numOctaves="4" seed="7"/><feColorMatrix values="0 0 0 0 .5  0 0 0 0 .45  0 0 0 0 .4  0 0 0 ${dunkel ? .10 : .16} 0"/><feComposite in2="SourceGraphic" operator="in"/></filter>
  <linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="${dunkel ? .10 : .35}"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="${dunkel ? .18 : .06}"/></linearGradient>
  <mask id="m"><path d="M92 0H368Q384 0 395 11L449 65Q460 76 460 92V604Q460 640 424 640H36Q0 640 0 604V92Q0 76 11 65L65 11Q76 0 92 0Z" fill="#fff"/><circle cx="230" cy="54" r="17" fill="#000"/></mask></defs>
  <g mask="url(#m)"><rect width="460" height="640" fill="${f}"/><rect width="460" height="640" fill="${f}" filter="url(#k)"/><rect width="460" height="640" fill="url(#g)"/>
  <path d="M96 15H364Q380 15 390 25L435 70Q445 80 445 96V600Q445 625 420 625H40Q15 625 15 600V96Q15 80 25 70L70 25Q80 15 96 15Z" fill="none" stroke="${dunkel ? 'rgba(255,255,255,.22)' : 'rgba(200,90,50,.38)'}" stroke-width="2.5"/></g>
  <circle cx="230" cy="54" r="22" fill="none" stroke="#b98a45" stroke-width="11"/><circle cx="230" cy="54" r="22" fill="none" stroke="#f3d59a" stroke-width="2.5" stroke-dasharray="40 100" transform="rotate(-150 230 54)"/></svg>
  <div style="position:absolute;top:118px;width:100%;text-align:center;font-weight:600;font-size:31px;letter-spacing:.16em;color:${l}">KOPFHÖRER</div>
  <div style="position:absolute;top:${alt ? 296 : 250}px;width:100%;text-align:center"><span class="p" style="font-size:${preis.length > 2 ? 176 : 212}px">${preis}<span style="font-size:.62em;margin-left:.10em;letter-spacing:0">€</span></span></div>
  ${alt ? `<div style="position:absolute;top:200px;width:100%;text-align:center"><span class="p" style="font-size:78px;opacity:.72;position:relative">${alt} €<i style="position:absolute;left:-10px;right:-10px;top:52%;height:8px;border-radius:4px;background:#ff6a4d;transform:rotate(-9deg)"></i></span></div>` : ''}
  <div style="position:absolute;top:548px;width:100%;text-align:center;font-weight:500;font-size:24px;color:${l}">inkl. MwSt.</div>`; };
const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 460, height: 640 }, deviceScaleFactor: 2.4 });
for (const [n, a, d] of [['129'], ['119'], ['99'], ['79', '129', true]]) { await p.setContent(schild(n, a, d)); await p.waitForTimeout(150); await p.screenshot({ path: `${D}/bilder/schild_${n}.png`, omitBackground: true }); }
await b.close(); console.log('ok');
