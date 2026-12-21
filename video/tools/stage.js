// Gemeinsame Bausteine für ypa-Szenen (1080x1920). Alles ist eine reine Funktion der Zeit t,
// damit render.mjs jedes Bild exakt reproduzieren kann. Zeiten der Sprechzeilen: window.Z (build/zeiten.json).
const S = (() => {
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, k) => a + (b - a) * k;
  const prog = (t, a, b) => clamp((t - a) / (b - a));
  const ease = {
    out: k => 1 - Math.pow(1 - k, 3),
    inOut: k => k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2,
    in: k => k * k * k,
    back: k => { const c = 1.7; return 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2); },
  };
  const zeile = id => (window.Z.zeilen.find(z => z.id === id) || {start: 0, ende: 0});
  const st = id => zeile(id).start, en = id => zeile(id).ende;
  // Erscheinen: Deckkraft + Bewegung zwischen a und a+d
  const rein = (el, t, a, d = .45, {y = 40, x = 0, s = 1, e = ease.out} = {}) => {
    const k = e(prog(t, a, a + d)); const o = prog(t, a, a + d * .6);
    el.style.opacity = o; el.style.transform = `translate(${(1 - k) * x}px, ${(1 - k) * y}px) scale(${lerp(s, 1, k)})`; return k;
  };
  // Sterne (fester Zufall, funkeln mit t)
  let sterne = null;
  const himmel = (canvas, t) => {
    const c = canvas.getContext('2d'); const W = canvas.width, H = canvas.height;
    if (!sterne) { let r = 7; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
      sterne = Array.from({length: 170}, () => ({x: rnd() * W, y: rnd() * H, g: .6 + rnd() * 1.8, p: rnd() * 6.28, v: .5 + rnd() * 1.5})); }
    c.clearRect(0, 0, W, H);
    for (const s of sterne) { c.globalAlpha = .25 + .6 * (.5 + .5 * Math.sin(t * s.v + s.p)); c.fillStyle = '#cfe0ff';
      c.beginPath(); c.arc(s.x, (s.y - t * 6 * s.g + H) % H, s.g, 0, 6.29); c.fill(); }
    c.globalAlpha = 1;
  };
  // Wortgenaue Untertitel: höchstens `max` Wörter, aktuelles Wort hervorgehoben
  const untertitel = (el, t, {max = 3, nur = null} = {}) => {
    const z = window.Z.zeilen.find(z => (!nur || nur.includes(z.id)) && t >= z.start - .05 && t <= z.ende + .35);
    if (!z) { el.style.opacity = 0; return; }
    const w = z.woerter, gruppen = [];
    for (let i = 0; i < w.length;) { let j = i + 1; while (j < w.length && j - i < max && !/[,.:?!]$/.test(w[j - 1].w)) j++; gruppen.push(w.slice(i, j)); i = j; }
    const g = gruppen.find(g => t < g[g.length - 1].e + .05) || gruppen[gruppen.length - 1];
    const key = z.id + g[0].s;
    if (el.dataset.k !== key) { el.dataset.k = key; el.innerHTML = g.map(x => `<span>${x.w}</span>`).join(' '); }
    [...el.children].forEach((s, i) => { const a = t >= g[i].s - .03; s.className = (a ? 'an' : '') + (t >= g[i].s - .03 && t < g[i].e + .05 ? ' jetzt' : ''); });
    const k = ease.back(prog(t, g[0].s - .08, g[0].s + .12)); el.style.opacity = 1; el.style.transform = `scale(${lerp(.85, 1, k)})`;
  };
  return {clamp, lerp, prog, ease, st, en, rein, himmel, untertitel};
})();
