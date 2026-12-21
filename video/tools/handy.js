// Realistisches Pro-Smartphone in CSS-3D (ohne Herstellerlogo): Titanrahmen mit echter Dicke (gestapelte Schichten),
// schwarzer Rand, Dynamic-Island-artige Aussparung, Statusleiste, Seitentasten, Rückseite mit Kamera-Plateau.
// const h = Handy(eltern, {b: 620}); h.inhalt = 390x844-Bereich unter der Statusleiste (App-Koordinaten);
// h.setze({x, y, z, s, rx, ry, rz}) – x/y = Mittelpunkt in px. Eltern brauchen perspective.
window.Handy = function (eltern, {b = 620, farbe = 'titan', uhr = '9:41'} = {}) {
  const h = Math.round(b * 2.17), r = b * .158, dick = b * .105, N = 22;
  const F = {
    titan: ['#f3f4f6', '#a9aeb6', '#e6e8ec', '#7f858e', '#d9dce1'],
    nacht: ['#5a6378', '#1d2230', '#3d4557', '#12151d', '#4b5468'],
    blau: ['#9fb4d9', '#3c4f78', '#7f95c0', '#26344f', '#8ea3cb'],
  }[farbe];
  const mk = (cls, css, el = 'div') => { const d = document.createElement(el); if (cls) d.className = cls; if (css) d.style.cssText = css; return d; };
  const root = mk('handy', `position:absolute;left:0;top:0;width:${b}px;height:${h}px;transform-style:preserve-3d;will-change:transform;`);
  // Kanten: gestapelte Schichten = massiver Rahmen
  const schichten = [];
  for (let i = 0; i < N; i++) {
    const z = -dick / 2 + dick * i / (N - 1);
    const L = mk('', `position:absolute;inset:0;border-radius:${r}px;transform:translateZ(${z}px);`);
    root.appendChild(L); schichten.push(L);
  }
  // Seitentasten (links: Aktion, Lauter, Leiser; rechts: Seite, Kamera-Taste)
  const taste = (seite, y, hh) => { for (let i = 0; i < 6; i++) {
    const z = -dick * .22 + dick * .44 * i / 5;
    const t = mk('', `position:absolute;top:${y * h}px;height:${hh * h}px;width:${b * .012}px;${seite < 0 ? 'left' : 'right'}:${-b * .009}px;border-radius:${b * .006}px;transform:translateZ(${z}px);`);
    t.dataset.taste = 1; root.appendChild(t); schichten.push(t); } };
  taste(-1, .165, .045); taste(-1, .235, .075); taste(-1, .33, .075); taste(1, .25, .11); taste(1, .62, .06);
  // Vorderseite
  const pad = b * .02, rand = b * .017;
  const vorne = mk('vorne', `position:absolute;inset:0;border-radius:${r}px;transform:translateZ(${dick / 2 + .6}px);backface-visibility:hidden;padding:${pad}px;`);
  const bezel = mk('', `width:100%;height:100%;border-radius:${r - pad}px;background:#030303;padding:${rand}px;box-shadow:inset 0 0 0 1.5px #1a1a1a;`);
  const sw = b - 2 * (pad + rand), sh = h - 2 * (pad + rand), k = sw / 390;
  const scr = mk('', `position:relative;width:100%;height:100%;border-radius:${r - pad - rand}px;overflow:hidden;background:#040917;`);
  const innen = mk('', `position:absolute;left:0;top:0;width:390px;height:${sh / k}px;transform:scale(${k});transform-origin:0 0;font-family:Inter,system-ui,sans-serif;color:#fff;`);
  const sbH = 46, ka = (sh / k - sbH) / 844;
  const inhalt = mk('', `position:absolute;left:${(390 - 390 * ka) / 2}px;top:${sbH}px;width:390px;height:844px;transform:scale(${ka});transform-origin:0 0;overflow:hidden;`);
  const status = mk('', `position:absolute;left:0;top:0;width:390px;height:${sbH}px;display:flex;align-items:center;justify-content:space-between;padding:4px 30px 0 44px;font-weight:600;font-size:16.5px;letter-spacing:-.2px;z-index:5;`);
  status.innerHTML = `<span class="uhr">${uhr}</span><span style="display:flex;gap:6px;align-items:center">
    <svg width="18" height="12" viewBox="0 0 18 12"><rect x="0" y="8" width="3" height="4" rx="1" fill="#fff"/><rect x="5" y="5.5" width="3" height="6.5" rx="1" fill="#fff"/><rect x="10" y="3" width="3" height="9" rx="1" fill="#fff"/><rect x="15" y="0" width="3" height="12" rx="1" fill="#fff"/></svg>
    <svg width="17" height="12" viewBox="0 0 17 12"><path d="M8.5 2.2c2.5 0 4.8 1 6.5 2.6l1.2-1.3A11 11 0 0 0 8.5.4 11 11 0 0 0 .8 3.5L2 4.8a9.2 9.2 0 0 1 6.5-2.6zm0 3.6c1.5 0 2.9.6 3.9 1.5l1.2-1.3a7.4 7.4 0 0 0-10.2 0l1.2 1.3c1-.9 2.4-1.5 3.9-1.5zm0 3.6c.6 0 1.1.2 1.5.6L8.5 11.6 7 10a2.1 2.1 0 0 1 1.5-.6z" fill="#fff"/></svg>
    <svg width="27" height="13" viewBox="0 0 27 13"><rect x=".5" y=".5" width="23" height="12" rx="3.8" fill="none" stroke="#fff" stroke-opacity=".45"/><rect x="2.2" y="2.2" width="17" height="8.6" rx="2.3" fill="#fff"/><path d="M25 4.3v4.4c.9-.3 1.5-1.2 1.5-2.2s-.6-1.9-1.5-2.2z" fill="#fff" fill-opacity=".5"/></svg></span>`;
  const insel = mk('', `position:absolute;left:${195 - 62}px;top:11px;width:124px;height:36px;border-radius:18px;background:#000;z-index:6;box-shadow:inset 0 0 0 1px #0c0c0c;`);
  insel.innerHTML = `<div style="position:absolute;right:13px;top:11px;width:14px;height:14px;border-radius:50%;background:radial-gradient(circle at 40% 35%,#2b3a66,#0b0f1d 60%,#000);"></div>`;
  const spiegel = mk('', `position:absolute;inset:0;pointer-events:none;z-index:9;mix-blend-mode:screen;`);
  innen.append(inhalt, status, insel); scr.append(innen, spiegel); bezel.appendChild(scr); vorne.appendChild(bezel); root.appendChild(vorne);
  // Rückseite: mattes Glas, breites Kamera-Plateau oben mit drei Linsen, Blitz, Sensor
  const hinten = mk('hinten', `position:absolute;inset:0;border-radius:${r}px;transform:translateZ(${-dick / 2 - .6}px) rotateY(180deg);backface-visibility:hidden;overflow:hidden;`);
  const plat = mk('', `position:absolute;left:${b * .028}px;right:${b * .028}px;top:${b * .028}px;height:${h * .245}px;border-radius:${r * .82}px ${r * .82}px ${b * .07}px ${b * .07}px;`);
  const linse = (x, y) => { const d = b * .235, l = mk('', `position:absolute;left:${x - d / 2}px;top:${y - d / 2}px;width:${d}px;height:${d}px;border-radius:50%;
    background:radial-gradient(circle at 50% 50%, #000 0 30%, #0d1430 33%, #1b2a5a 40%, #05070d 47%, #2a2f38 50%, #6d737d 53%, #1b1e24 58%, #9aa0aa 64%, #3a3f48 70%, #c9cdd3 76%, #50555e 82%, transparent 83%);
    box-shadow:0 ${b * .01}px ${b * .03}px #0008;`);
    l.innerHTML = `<div style="position:absolute;left:38%;top:34%;width:12%;height:9%;border-radius:50%;background:#7aa0ff;filter:blur(2px);opacity:.75"></div>
      <div style="position:absolute;left:52%;top:52%;width:6%;height:6%;border-radius:50%;background:#d06bff;filter:blur(1.5px);opacity:.6"></div>`; return l; };
  plat.append(linse(b * .2, h * .062), linse(b * .2, h * .182), linse(b * .43, h * .122),
    mk('', `position:absolute;left:${b * .76}px;top:${h * .045}px;width:${b * .085}px;height:${b * .085}px;border-radius:50%;background:radial-gradient(circle,#fff6d8,#e7d39a 45%,#8f877a 70%,#5d5a55);`),
    mk('', `position:absolute;left:${b * .78}px;top:${h * .175}px;width:${b * .06}px;height:${b * .06}px;border-radius:50%;background:radial-gradient(circle,#1b1b22,#000 70%,#555 72%,#222);`),
    mk('', `position:absolute;left:${b * .8}px;top:${h * .118}px;width:${b * .02}px;height:${b * .02}px;border-radius:50%;background:#222;`));
  hinten.appendChild(plat); root.appendChild(hinten);
  eltern.appendChild(root);
  const schatten = mk('', `position:absolute;left:0;top:0;width:${b * 1.1}px;height:${b * .22}px;border-radius:50%;background:radial-gradient(closest-side,#000a,#0000);filter:blur(18px);`);
  eltern.insertBefore(schatten, root);

  const metall = (w) => `linear-gradient(${w}deg, ${F[0]} 0%, ${F[1]} 18%, ${F[2]} 34%, ${F[3]} 55%, ${F[4]} 78%, ${F[1]} 100%)`;
  function setze({x = 540, y = 960, z = 0, s = 1, rx = 0, ry = 0, rz = 0, schattenY = null, schattenO = .8} = {}) {
    root.style.transform = `translate3d(${x - b / 2}px, ${y - h / 2}px, ${z}px) rotateX(${rx}deg) rotateY(${ry}deg) rotateZ(${rz}deg) scale(${s})`;
    // Licht wandert mit der Drehung: Glanz auf Rahmen, Kanten und Display
    const w = ((ry % 360) + 540) % 360 - 180, hell = .55 + .45 * Math.cos((w - 25) * Math.PI / 180);
    vorne.style.background = metall(115 + ry * 1.4);
    hinten.style.background = `linear-gradient(${150 - ry}deg, ${F[2]}, ${F[4]} 45%, ${F[1]} 100%)`;
    plat.style.background = `linear-gradient(${120 - ry}deg, ${F[0]}, ${F[3]} 60%, ${F[2]})`;
    plat.style.boxShadow = `0 ${b * .006}px ${b * .02}px #0006, inset 0 1px 1px #fff8`;
    hinten.style.boxShadow = `inset 0 0 0 ${b * .012}px ${F[3]}, inset 0 0 0 ${b * .016}px ${F[0]}88`;
    schichten.forEach((L, i) => { const k_ = (i % N) / (N - 1); const ton = Math.round(110 + 110 * hell * (0.75 + .25 * Math.sin(k_ * Math.PI)));
      L.style.background = L.dataset.taste ? `rgb(${ton * .9},${ton * .9},${ton * .95})` : `rgb(${ton * .86},${ton * .88},${ton * .92})`; });
    const gx = 50 - ry * 1.6, gy = 30 + rx * 1.2;
    spiegel.style.background = `linear-gradient(${118 + ry * .4}deg, transparent ${gx - 30}%, rgba(255,255,255,.10) ${gx - 8}%, rgba(255,255,255,.02) ${gx + 4}%, transparent ${gx + 14}%),
      radial-gradient(140% 60% at ${gx}% ${gy - 40}%, rgba(255,255,255,.06), transparent 60%)`;
    const sy = schattenY ?? (y + h * s * .5 + 40);
    schatten.style.transform = `translate(${x - b * .55}px, ${sy - b * .11}px) scale(${s * (1 - Math.abs(Math.sin(rx * Math.PI / 180)) * .3)})`;
    schatten.style.opacity = schattenO;
  }
  setze();
  return {root, inhalt, innen, status, schatten, setze, b, h};
};
