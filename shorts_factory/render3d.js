#!/usr/bin/env node
// Headless 3D renderer: timeline.json + audio.wav -> 1080x1920 MP4.
//   node render3d.js <timeline.json> <audio.wav> <out.mp4> [--workers 3] [--preview] [--frames a:b]
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path'), { spawn } = require('child_process');

const args = process.argv.slice(2);
const [tlPath, wav, out] = args;
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const preview = args.includes('--preview');
const workers = parseInt(opt('--workers', '3'));
const ROOT = path.join(__dirname, 'scene3d');
const TYPES = { '.js': 'text/javascript', '.html': 'text/html', '.json': 'application/json' };

function serve() {
  return new Promise(res => {
    const srv = http.createServer((q, s) => {
      const url = decodeURIComponent(q.url.split('?')[0]);
      const p = url === '/timeline.json' ? tlPath : path.join(ROOT, url);
      fs.readFile(p, (e, d) => {
        if (e) { s.writeHead(404); return s.end(); }
        s.writeHead(200, { 'Content-Type': TYPES[path.extname(p)] || 'application/octet-stream' }); s.end(d);
      });
    }).listen(0, () => res(srv));
  });
}

function ff(argv) {
  const p = spawn('ffmpeg', ['-y', '-loglevel', 'error', ...argv], { stdio: ['pipe', 'inherit', 'inherit'] });
  p.done = new Promise((r, j) => p.on('close', c => c ? j(new Error('ffmpeg ' + c)) : r()));
  return p;
}

async function renderRange(port, a, b, segOut, id) {
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--disable-gpu-vsync'] });
  const page = await browser.newPage({ viewport: { width: 720, height: 1280 }, deviceScaleFactor: preview ? .75 : 1.5 });
  page.on('pageerror', e => console.error('[page]', e.message));
  page.on('console', m => { if (m.type() === 'error') console.error('[console]', m.text()); });
  await page.goto(`http://localhost:${port}/index.html?tl=/timeline.json`);
  await page.waitForFunction('window.ready === true', null, { timeout: 120000 });
  // render the frames before `a` silently so per-beat state is identical (cheap: no capture)
  // warm-up: the very first WebGL frame of a page can come out blank
  for (const w of [Math.max(0, a - 1), a]) { await page.evaluate(f => window.renderFrame(f), w); await page.screenshot({ type: 'jpeg' }); }
  const fps = JSON.parse(fs.readFileSync(tlPath)).fps;
  const enc = ff(['-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(fps), '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', preview ? '28' : '17', '-maxrate', '7500k', '-bufsize', '15000k', '-pix_fmt', 'yuv420p', segOut]);
  const t0 = Date.now();
  for (let f = a; f < b; f++) {
    await page.evaluate(f => window.renderFrame(f), f);
    const buf = await page.screenshot({ type: 'jpeg', quality: 96 });
    if (!enc.stdin.write(buf)) await new Promise(r => enc.stdin.once('drain', r));
    if ((f - a) % 150 === 0) console.log(`  [w${id}] ${f - a}/${b - a}  ${((Date.now() - t0) / Math.max(1, f - a)).toFixed(0)} ms/frame`);
  }
  enc.stdin.end(); await enc.done; await browser.close();
}

async function stills(list) {
  const srv = await serve(), port = srv.address().port;
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: 720, height: 1280 }, deviceScaleFactor: .5 });
  page.on('pageerror', e => console.error('[page]', e.message));
  await page.goto(`http://localhost:${port}/index.html?tl=/timeline.json`);
  await page.waitForFunction('window.ready === true', null, { timeout: 120000 });
  for (const f of list) { await page.evaluate(f => window.renderFrame(f), f); await page.screenshot({ path: `${out}_${String(f).padStart(5, '0')}.png` }); }
  await browser.close(); srv.close();
}

(async () => {
  if (args.includes('--stills')) return stills(opt('--stills').split(',').map(Number));
  const TL = JSON.parse(fs.readFileSync(tlPath));
  const total = Math.floor(TL.total * TL.fps);
  let [a0, b0] = (opt('--frames', `0:${total}`)).split(':').map(Number);
  const srv = await serve(), port = srv.address().port;
  const n = Math.max(1, workers), chunk = Math.ceil((b0 - a0) / n), segs = [];
  const jobs = [];
  for (let i = 0; i < n; i++) {
    const a = a0 + i * chunk, b = Math.min(b0, a + chunk);
    if (a >= b) break;
    const seg = `${out}.part${i}.mp4`; segs.push(seg);
    jobs.push(renderRange(port, a, b, seg, i));
  }
  await Promise.all(jobs);
  srv.close();
  const list = `${out}.parts.txt`;
  fs.writeFileSync(list, segs.map(s => `file '${path.resolve(s)}'`).join('\n'));
  const off = (a0 / TL.fps).toFixed(3);
  const mux = ff(['-f', 'concat', '-safe', '0', '-i', list, '-ss', off, '-i', wav, '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out]);
  mux.stdin.end(); await mux.done;
  segs.forEach(s => fs.unlinkSync(s)); fs.unlinkSync(list);
  console.log('done:', out);
})().catch(e => { console.error(e); process.exit(1); });
