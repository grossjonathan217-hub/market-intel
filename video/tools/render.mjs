// Rendert <projekt>/szene.html Bild für Bild (deterministisch: window.frame(t)) zu build/bild.mp4.
// node video/tools/render.mjs <projekt> [--fps 30] [--blatt 0.5,3,8,...]   (--blatt: nur Kontaktbogen build/blatt.jpg)
import {createRequire} from 'module'; const {chromium} = createRequire(import.meta.url)('playwright');
import fs from 'fs'; import path from 'path'; import {spawn} from 'child_process';
const args = process.argv.slice(2); const projekt = path.resolve(args[0]);
const opt = (k, d) => { const i = args.indexOf(k); return i > 0 ? args[i + 1] : d; };
const fps = +opt('--fps', 30); const blatt = opt('--blatt', null);
const Z = JSON.parse(fs.readFileSync(path.join(projekt, 'build/zeiten.json')));
const W = 1080, H = 1920;
const b = await chromium.launch({args: ['--allow-file-access-from-files', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']});
const p = await (await b.newContext({viewport: {width: W, height: H}, deviceScaleFactor: 1})).newPage();
const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('console', m => m.type() === 'error' && errs.push(m.text()));
await p.addInitScript(z => { window.Z = z; }, Z);
await p.goto('file://' + path.join(projekt, 'szene.html'));
await p.evaluate(() => document.fonts.ready); await p.waitForFunction(() => window.bereit !== false, null, {timeout: 60000}); await p.waitForTimeout(300);
// Soundeffekt-Marken der Szene (window.toene() -> [{t, typ}]) für baue.py
fs.writeFileSync(path.join(projekt, 'build/sfx.json'), JSON.stringify(await p.evaluate(() => window.toene ? window.toene() : [])));
const zeige = async t => { await p.evaluate(t => window.frame(t), t); return p.screenshot({type: 'jpeg', quality: 92}); };
if (blatt) {  // Kontaktbogen zur Kontrolle: wenige Bilder, klein, in einem Bild
  const ts = blatt.split(',').map(Number); const dir = path.join(projekt, 'build/blatt'); fs.rmSync(dir, {recursive: true, force: true}); fs.mkdirSync(dir, {recursive: true});
  for (const [i, t] of ts.entries()) fs.writeFileSync(path.join(dir, `${String(i).padStart(2, '0')}.jpg`), await zeige(t));
  const cols = Math.min(ts.length, 5);
  await new Promise(r => spawn('ffmpeg', ['-loglevel', 'error', '-y', '-pattern_type', 'glob', '-i', path.join(dir, '*.jpg'),
    '-vf', `scale=270:-1,tile=${cols}x${Math.ceil(ts.length / cols)}:padding=6`, '-frames:v', '1', path.join(projekt, 'build/blatt.jpg')], {stdio: 'inherit'}).on('close', r));
  console.log(path.join(projekt, 'build/blatt.jpg'));
} else {
  const n = Math.ceil(Z.dauer * fps);
  const ff = spawn('ffmpeg', ['-loglevel', 'error', '-y', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', path.join(projekt, 'build/bild.mp4')], {stdio: ['pipe', 'inherit', 'inherit']});
  for (let i = 0; i < n; i++) {
    const buf = await zeige(i / fps);
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % (fps * 5) === 0) console.log(`${(i / fps).toFixed(0)} s / ${Z.dauer.toFixed(0)} s`);
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
}
console.log(errs.length ? 'JS-Fehler: ' + [...new Set(errs)].join(' | ') : 'keine JS-Fehler');
await b.close();
