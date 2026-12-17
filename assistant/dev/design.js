// Stapel-Screenshots für dev/design.py: ein Browser, viele Aufnahmen.
// node dev/design.js auftrag.json  → gibt pro Aufnahme eine Zeile JSON aus.
const {chromium} = require('playwright'); const fs = require('fs'), path = require('path');
(async () => {
  const job = JSON.parse(fs.readFileSync(process.argv[2]));
  const ck = JSON.parse(fs.readFileSync(path.join(__dirname, '.cookies.json')));
  const b = await chromium.launch();
  for (const s of job.shots) {
    const c = await b.newContext({viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true, colorScheme: s.dark ? 'dark' : 'light'});
    await c.addCookies(Object.entries(ck[s.who || 'guest']).map(([name, value]) => ({name, value, url: 'http://127.0.0.1:8765'})));
    const p = await c.newPage(); const errs = [];
    p.on('pageerror', e => errs.push(e.message)); p.on('dialog', d => d.accept());
    await p.goto('http://127.0.0.1:8765/app/'); await p.waitForTimeout(1000);
    const res = await p.evaluate(async ({css, cls, js, stil}) => {
      localStorage.setItem('ypa-onb-hide', '1');
      if (cls) document.body.classList.add(...cls.split(',').filter(Boolean));
      if (css) { const st = document.createElement('style'); st.id = 'dz'; st.textContent = css; document.body.appendChild(st); }
      const wait = (ms) => new Promise(r => setTimeout(r, ms));
      try { const AF = Object.getPrototypeOf(async function(){}).constructor; await new AF('wait', js)(wait); } catch (e) { return {err: 'FEHLER im Seiten-JS: ' + e.message}; }
      await wait(500);
      if (!stil) return {};
      const keys = ['font-family','font-size','font-weight','line-height','letter-spacing','color','background-color','background-image','margin','padding','border-radius','border','box-shadow','text-align','opacity','backdrop-filter'];
      const out = [...document.querySelectorAll(stil)].filter(e => e.offsetParent !== null || e === document.body).slice(0, 3).map(e => {
        const cs = getComputedStyle(e), r = e.getBoundingClientRect(), o = {};
        for (const k of keys) { let v = cs.getPropertyValue(k); if (k === 'font-family') v = v.split(',')[0];
          if (v && !v.startsWith('0px none') && !(k === 'text-align' && v === 'start') && !(k === 'opacity' && v === '1') && !['none','normal','0px','auto','rgba(0, 0, 0, 0)','0px none rgb(0, 0, 0)'].includes(v)) o[k] = v.length > 90 ? v.slice(0, 90) + '…' : v; }
        o.box = `${Math.round(r.x)},${Math.round(r.y)} ${Math.round(r.width)}×${Math.round(r.height)}`;
        o.text = (e.innerText || '').trim().slice(0, 40); return o; });
      return {stil: out};
    }, s);
    if (process.env.DZ_DEBUG) console.error('scrollY vor Bild', await p.evaluate(() => scrollY));
    if (s.out) await p.screenshot({path: s.out});
    console.log(JSON.stringify({label: s.label, out: s.out, errs: errs.concat(res.err ? [res.err] : []), stil: res.stil}));
    await c.close();
  }
  await b.close();
})();
