// Gedankenblasen für schwebende Karten (regie.py: KARTEN … blase="bilder/blasen/<name>.png"): fertige 3D-Formen aus tools/blasen/ + Schrift, die im Licht der Wolke liegt.
//   node tools/blasen.mjs projekte/<projekt>      liest bilder/blasen.json: {"mathe": {"text": "Mathe\nlernen!", "form": 0, "gr": 150, "dreh": -2}, …}  ->  bilder/blasen/<name>.png, kugel.png
// form 0…7 (wahlweise; sonst der Reihe nach), spiegeln: true = Form gespiegelt (Licht kommt dann von rechts, lieber andere Form nehmen); gr = Schriftgröße bei 1000 px Breite; schrift: "hand" (Handschrift) oder "app" (Inter); farbe = Schriftfarbe
import {createRequire} from 'module'; import fs from 'fs'; import path from 'path'; import {fileURLToPath} from 'url';
const require = createRequire('/opt/node22/lib/node_modules/'), {chromium} = require('playwright'), HIER = path.dirname(fileURLToPath(import.meta.url)), P = path.resolve(process.argv[2]), FORM = process.env.FORMEN || HIER + '/blasen';
const F = 'data:font/woff2;base64,' + fs.readFileSync(HIER + '/schriften/handschrift.woff2').toString('base64'), png = f => 'data:image/png;base64,' + fs.readFileSync(f).toString('base64'), masse = f => { const b = fs.readFileSync(f); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };
const Z = JSON.parse(fs.readFileSync(P + '/bilder/blasen.json')), aus = P + '/bilder/blasen'; fs.mkdirSync(aus, {recursive: true}); const b = await chromium.launch(), p = await b.newPage(); let i = 0;
for (const [n, z] of Object.entries(Z)) {
  const f = `${FORM}/form${z.form ?? i % 8}.png`, [w, h] = masse(f), hand = (z.schrift || 'app') === 'hand', gr = (z.gr || 130) * w / 1000; await p.setViewportSize({width: w, height: h}); i++;
  await p.setContent(`<!doctype html><meta charset=utf8><style>@font-face{font-family:H;src:url(${F})}*{margin:0;box-sizing:border-box}body{width:${w}px;height:${h}px;background:transparent;overflow:hidden}.b{position:absolute;inset:0;isolation:isolate}.b img{position:absolute;inset:0;width:100%;height:100%}
.t{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;mix-blend-mode:multiply;white-space:nowrap;text-align:center;font:${hand ? `400 ${gr}px/1.02 H` : `650 ${gr}px/1.13 'Inter Display','Inter',sans-serif`};letter-spacing:${hand ? 0 : -.022}em;color:${z.farbe || '#16244f'};transform:rotate(${z.dreh ?? 0}deg)}</style><div class=b><img src="${png(f)}"><div class=t>${z.text.split('\n').map(l => `<div>${l}</div>`).join('')}</div></div>`);
  await p.evaluate(() => Promise.all([document.fonts.ready, document.images[0].decode()])); await p.screenshot({path: `${aus}/${n}.png`, omitBackground: true});
}
fs.copyFileSync(FORM + '/kugel.png', aus + '/kugel.png'); await b.close(); console.log(Object.keys(Z).length, 'Gedankenblasen in', aus);
