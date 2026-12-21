// 3D-Hintergrund (Three.js) für ypa-Videos. Deterministisch: W3D.frame(t, zustand).
// zustand: {chaos: 0..1 (Gedanken-Karten fliegen herum), flug: 0..1 (Karten rasen auf die Kamera zu),
//           ring: 0..1 (leuchtender Orbit-Ring wie im Logo), loesen: 0..1 (Karten zerfallen zu Funken), farbe: [r,g,b] Nebel, dreh: Kamera-Drehung}
import * as THREE from './node_modules/three/build/three.module.min.js';

export function init(canvas, karten) {
  const r = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true, preserveDrawingBuffer: true});
  r.setSize(1080, 1920, false); r.setPixelRatio(1);
  const sc = new THREE.Scene(); const cam = new THREE.PerspectiveCamera(50, 1080 / 1920, .1, 200);
  sc.fog = new THREE.FogExp2(0x06113a, .018);
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  // Karten mit Canvas-Textur (Emoji + Text), abgerundet, leicht glänzend
  const tex = (txt) => { const c = document.createElement('canvas'); c.width = 768; c.height = 220; const g = c.getContext('2d');
    const rr = (x, y, w, h, q) => { g.beginPath(); g.roundRect(x, y, w, h, q); };
    const grd = g.createLinearGradient(0, 0, 768, 220); grd.addColorStop(0, '#1e2b5e'); grd.addColorStop(1, '#121a3a');
    rr(4, 4, 760, 212, 60); g.fillStyle = grd; g.fill(); g.lineWidth = 5; g.strokeStyle = '#ffffff33'; g.stroke();
    g.font = '600 84px Inter, "Noto Color Emoji"'; g.fillStyle = '#fff'; g.textBaseline = 'middle'; g.fillText(txt, 48, 114);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t; };
  const geo = new THREE.PlaneGeometry(3.5, 1);
  const K = karten.map((txt, i) => { const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({map: tex(txt), transparent: true, side: THREE.DoubleSide}));
    const a = rnd() * Math.PI * 2, rad = 2.5 + rnd() * 4;
    m.userData = {x: Math.cos(a) * rad, y: (rnd() - .5) * 13, z: -4 - rnd() * 14, p: rnd() * 6, v: .5 + rnd(), rot: (rnd() - .5) * .8};
    sc.add(m); return m; });
  // Funken / Sternenstaub
  const N = 1400, pos = new Float32Array(N * 3), basis = [];
  for (let i = 0; i < N; i++) basis.push([(rnd() - .5) * 40, (rnd() - .5) * 60, -rnd() * 60, rnd() * 6]);
  const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  const dot = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, '#fff'); gr.addColorStop(.3, '#9cc8ffaa'); gr.addColorStop(1, '#0000');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
  const punkte = new THREE.Points(pg, new THREE.PointsMaterial({size: .22, map: dot, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending}));
  sc.add(punkte);
  // Orbit-Ring (wie im Logo) + Glühen
  const ring = new THREE.Mesh(new THREE.TorusGeometry(2.4, .16, 32, 160, Math.PI * 1.7),
    new THREE.MeshBasicMaterial({color: 0x5ea8ff}));
  const kern = new THREE.Mesh(new THREE.SphereGeometry(.85, 48, 48), new THREE.MeshBasicMaterial({color: 0x7fb6ff}));
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({map: dot, color: 0x3d7dff, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false}));
  glow.scale.set(14, 14, 1); const logo = new THREE.Group(); logo.add(glow, ring, kern); logo.position.set(0, 0, -6); sc.add(logo);
  // Funken-Explosion beim Lösen
  const fun = Array.from({length: 600}, () => [rnd() - .5, rnd() - .5, rnd() - .5].map(v => v * 2));
  const fpos = new Float32Array(600 * 3); const fg = new THREE.BufferGeometry(); fg.setAttribute('position', new THREE.BufferAttribute(fpos, 3));
  const funken = new THREE.Points(fg, new THREE.PointsMaterial({size: .3, map: dot, color: 0xffe2a0, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending}));
  sc.add(funken);

  return function frame(t, s = {}) {
    const {chaos = 0, flug = 0, ring: rg = 0, ringY = 0, ringS = 1, loesen = 0, farbe = [6, 17, 58], dreh = 0, staub = 1} = s;
    sc.fog.color.setRGB(farbe[0] / 255, farbe[1] / 255, farbe[2] / 255, THREE.SRGBColorSpace);
    cam.position.set(Math.sin(t * .3) * .4 + dreh * 3, Math.cos(t * .23) * .3, 8 - dreh * 1.5); cam.lookAt(dreh * 2, 0, -6);
    K.forEach((m, i) => { const u = m.userData;
      const z = u.z + flug * ((t * 9 + i * 3) % 22);
      m.position.set(u.x + Math.sin(t * u.v + u.p) * .4, u.y * (.4 + .6 * chaos) + Math.cos(t * u.v * .8 + u.p) * .3, z);
      m.rotation.set(Math.sin(t * .7 + u.p) * .3, Math.sin(t * .5 + u.p) * .5, u.rot + Math.sin(t + u.p) * .1);
      const sc_ = Math.max(.001, chaos * (1 - loesen)); m.scale.setScalar(sc_); m.material.opacity = Math.min(1, chaos * 1.5) * (1 - loesen); });
    for (let i = 0; i < N; i++) { const b = basis[i]; pos[i * 3] = b[0]; pos[i * 3 + 1] = ((b[1] + t * (1 + flug * 20) * (.3 + b[3] * .1)) % 60 + 90) % 60 - 30; pos[i * 3 + 2] = b[2]; }
    pg.attributes.position.needsUpdate = true; punkte.material.opacity = staub;
    logo.visible = rg > .001; logo.scale.setScalar(Math.max(.001, rg * ringS)); logo.position.y = ringY; logo.rotation.set(.35, t * .8, t * .4); glow.material.opacity = .5 * rg;
    funken.visible = loesen > 0 && loesen < 1;
    fun.forEach((v, i) => { const k = loesen * 6; const K0 = K[i % K.length].position; fpos[i * 3] = K0.x + v[0] * k; fpos[i * 3 + 1] = K0.y + v[1] * k + loesen * 2; fpos[i * 3 + 2] = K0.z + v[2] * k; });
    fg.attributes.position.needsUpdate = true; funken.material.opacity = 1 - loesen;
    r.render(sc, cam);
  };
}
