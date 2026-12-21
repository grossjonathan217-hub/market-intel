// Ruhige, hochwertige 3D-Welt (Three.js): Glas-Karten, Metall-iPhone mit Live-Bildschirm, Logo-Ring, Himmel, Glühwürmchen, Bloom.
// init(canvas, {karten:[text], zeichneBildschirm(ctx, t)}) -> frame(t, zustand)
// zustand: {cam:[x,y,z], blick:[x,y,z], himmelOben:'#hex', himmelUnten:'#hex', kugel:0..1, chaos:0..1, ordnung:0..1, ring:0..1,
//           phone:0..1, phonePos:[x,y,z], phoneDreh:[rx,ry], karten2:[{i, sicht, pos:[x,y,z], dreh}], glueh:0..1, sterne:0..1, bloom}
import * as THREE from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js';
import {RenderPass} from 'three/addons/postprocessing/RenderPass.js';
import {UnrealBloomPass} from 'three/addons/postprocessing/UnrealBloomPass.js';
import {OutputPass} from 'three/addons/postprocessing/OutputPass.js';

export function init(canvas, opt) {
  const W = 1080, H = 1920;
  const r = new THREE.WebGLRenderer({canvas, antialias: true, preserveDrawingBuffer: true});
  r.setSize(W, H, false); r.setPixelRatio(1); r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = .95;
  const sc = new THREE.Scene(); const cam = new THREE.PerspectiveCamera(38, W / H, .1, 300);
  const pm = new THREE.PMREMGenerator(r); sc.environment = pm.fromScene(new RoomEnvironment(), .04).texture;
  let seed = 5; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

  // Himmel: große Kugel mit Verlauf
  const himmel = new THREE.Mesh(new THREE.SphereGeometry(150, 32, 32), new THREE.ShaderMaterial({side: THREE.BackSide, depthWrite: false,
    uniforms: {oben: {value: new THREE.Color('#0b1440')}, unten: {value: new THREE.Color('#020308')}},
    vertexShader: 'varying vec3 p; void main(){ p = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: 'uniform vec3 oben; uniform vec3 unten; varying vec3 p; void main(){ float k = smoothstep(-.35,.6,p.y); gl_FragColor = vec4(mix(unten,oben,k),1.); }'}));
  sc.add(himmel);

  const punktTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, '#fff'); gr.addColorStop(.25, '#ffffffaa'); gr.addColorStop(1, '#fff0');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
  const punkte = (n, farbe, groesse, verteil) => { const pos = new Float32Array(n * 3), basis = Array.from({length: n}, verteil);
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const p = new THREE.Points(g, new THREE.PointsMaterial({size: groesse, map: punktTex, color: farbe, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending}));
    sc.add(p); return {p, pos, basis, g}; };
  const sterne = punkte(900, 0xcfe0ff, .35, () => [(rnd() - .5) * 120, rnd() * 60 - 8, -40 - rnd() * 60, rnd() * 6]);
  const staub = punkte(260, 0x9cc8ff, .09, () => [(rnd() - .5) * 14, (rnd() - .5) * 20, (rnd() - .5) * 12 - 2, rnd() * 6]);
  const glueh = punkte(140, 0xffd27a, .22, () => [(rnd() - .5) * 9, (rnd() - .5) * 14, (rnd() - .5) * 6, rnd() * 6]);

  // Gedanken-Kugel
  const kugel = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 64), new THREE.MeshPhysicalMaterial({color: 0x9cc4ff, emissive: 0x1c46d8, emissiveIntensity: .55,
    roughness: .15, metalness: 0, clearcoat: 1, iridescence: 1, iridescenceIOR: 1.5}));
  const kugelGlow = new THREE.Sprite(new THREE.SpriteMaterial({map: punktTex, color: 0x4d86ff, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false}));
  kugelGlow.scale.set(4.2, 4.2, 1); const kopf = new THREE.Group(); kopf.add(kugelGlow, kugel); sc.add(kopf);

  // Logo-Ring
  const ring = new THREE.Mesh(new THREE.TorusGeometry(1.9, .11, 32, 200, Math.PI * 1.72), new THREE.MeshStandardMaterial({color: 0x6fb0ff, emissive: 0x3d7dff, emissiveIntensity: 1.1, metalness: .3, roughness: .2}));
  sc.add(ring);

  // Glas-Karten mit Text
  const textTex = (txt) => { const c = document.createElement('canvas'); c.width = 900; c.height = 260; const g = c.getContext('2d');
    let fs = 92; do { g.font = `600 ${fs}px Inter, "Noto Color Emoji"`; fs -= 4; } while (g.measureText(txt).width > 790 && fs > 40); g.fillStyle = '#e8eefc'; g.textBaseline = 'middle'; g.shadowColor = '#000a'; g.shadowBlur = 16; g.fillText(txt, 60, 134);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; };
  const glas = new THREE.MeshPhysicalMaterial({color: 0xb8ccff, transmission: 1, thickness: .5, roughness: .28, ior: 1.4, metalness: 0, clearcoat: .6,
    attenuationColor: new THREE.Color(0x2a3f8a), attenuationDistance: .8, iridescence: .5, envMapIntensity: .35, transparent: true});
  const kGeo = new RoundedBoxGeometry(3.3, .95, .14, 6, .2);
  const karten = opt.karten.map(txt => { const g = new THREE.Group();
    const box = new THREE.Mesh(kGeo, glas.clone()); const lab = new THREE.Mesh(new THREE.PlaneGeometry(3.3, .95), new THREE.MeshBasicMaterial({map: textTex(txt), transparent: true, toneMapped: false}));
    lab.position.z = .08; g.add(box, lab); g.userData = {a: rnd() * 6.28, r: 1.7 + rnd() * 1.1, y: (rnd() - .5) * 4.5, v: .12 + rnd() * .12, p: rnd() * 6.28};
    sc.add(g); return g; });

  // iPhone: Metallrahmen + Glas + Live-Bildschirm
  const phone = new THREE.Group();
  // Modernes Pro-Smartphone (ohne Herstellerlogo): eloxierter Metallrahmen, dünner Rand, Insel, Tasten, Kamera-Plateau hinten
  const metall = new THREE.MeshPhysicalMaterial({color: 0x24365e, metalness: 1, roughness: .32, clearcoat: .8, clearcoatRoughness: .2, envMapIntensity: 1.1});
  const korpus = new THREE.Mesh(new RoundedBoxGeometry(2.3, 4.85, .26, 10, .36), metall);
  const rundform = (w, h, q) => { const s = new THREE.Shape(), x = -w / 2, y = -h / 2; s.moveTo(x + q, y); s.lineTo(x + w - q, y); s.quadraticCurveTo(x + w, y, x + w, y + q);
    s.lineTo(x + w, y + h - q); s.quadraticCurveTo(x + w, y + h, x + w - q, y + h); s.lineTo(x + q, y + h); s.quadraticCurveTo(x, y + h, x, y + h - q); s.lineTo(x, y + q); s.quadraticCurveTo(x, y, x + q, y); return s; };
  const rand = new THREE.Mesh(new THREE.ShapeGeometry(rundform(2.24, 4.79, .33), 16), new THREE.MeshPhysicalMaterial({color: 0x020203, roughness: .05, clearcoat: 1}));
  rand.position.z = .1305;
  const scv = document.createElement('canvas'); scv.width = 585; scv.height = 1266; const sctx = scv.getContext('2d');
  const sTex = new THREE.CanvasTexture(scv); sTex.colorSpace = THREE.SRGBColorSpace; sTex.anisotropy = 8;
  const schirmGeo = new THREE.ShapeGeometry(rundform(2.16, 4.71, .3), 16);
  const uv = schirmGeo.attributes.uv; for (let i = 0; i < uv.count; i++) uv.setXY(i, (uv.getX(i) + 1.08) / 2.16, (uv.getY(i) + 2.355) / 4.71);
  const schirm = new THREE.Mesh(schirmGeo, new THREE.MeshBasicMaterial({map: sTex, toneMapped: false})); schirm.position.z = .131;
  const insel = new THREE.Mesh(new THREE.ShapeGeometry(rundform(.6, .17, .085), 8), new THREE.MeshBasicMaterial({color: 0x000000}));
  insel.position.set(0, 2.355 - .19, .135); insel.renderOrder = 2;
  const glanz = new THREE.Mesh(new THREE.ShapeGeometry(rundform(2.16, 4.71, .3), 16), new THREE.MeshPhysicalMaterial({color: 0xffffff, transparent: true, opacity: .06, roughness: 0, metalness: 0, clearcoat: 1}));
  glanz.position.z = .132;
  const taste = (x, y, h) => { const m = new THREE.Mesh(new RoundedBoxGeometry(.05, h, .09, 3, .02), metall); m.position.set(x, y, 0); return m; };
  const tasten = [taste(-1.165, 1.55, .2), taste(-1.165, 1.05, .38), taste(-1.165, .6, .38), taste(1.165, 1.0, .62), taste(1.162, -.55, .34)];
  // Rückseite: breites Kamera-Plateau mit drei Linsen + Blitz
  const plateau = new THREE.Mesh(new RoundedBoxGeometry(2.16, .98, .07, 6, .03), metall); plateau.position.set(0, 1.75, -.15);
  const linse = (x, y) => { const g = new THREE.Group();
    const ring = new THREE.Mesh(new THREE.CylinderGeometry(.2, .2, .06, 48), new THREE.MeshPhysicalMaterial({color: 0x1a2236, metalness: 1, roughness: .2})); ring.rotation.x = Math.PI / 2;
    const glas_ = new THREE.Mesh(new THREE.CircleGeometry(.15, 48), new THREE.MeshPhysicalMaterial({color: 0x050814, roughness: .02, clearcoat: 1, iridescence: 1, iridescenceIOR: 1.8}));
    glas_.position.z = -.032; glas_.rotation.y = Math.PI; g.add(ring, glas_); g.position.set(x, y, -.2); return g; };
  const blitz = new THREE.Mesh(new THREE.CircleGeometry(.06, 24), new THREE.MeshBasicMaterial({color: 0xfff3d6})); blitz.position.set(.82, 1.95, -.191); blitz.rotation.y = Math.PI;
  phone.add(korpus, rand, schirm, insel, ...tasten, plateau, linse(-.68, 1.98), linse(-.24, 1.98), linse(-.46, 1.55), blitz); sc.add(phone);

  const licht = new THREE.DirectionalLight(0xffffff, 1.2); licht.position.set(3, 5, 6); sc.add(licht, new THREE.AmbientLight(0x8899ff, .25));

  const comp = new EffectComposer(r); comp.addPass(new RenderPass(sc, cam));
  const bloom = new UnrealBloomPass(new THREE.Vector2(W / 2, H / 2), .45, .5, .86); comp.addPass(bloom); comp.addPass(new OutputPass());

  const upd = (o, t, f) => { for (let i = 0; i < o.basis.length; i++) { const v = f(o.basis[i], t); o.pos[i * 3] = v[0]; o.pos[i * 3 + 1] = v[1]; o.pos[i * 3 + 2] = v[2]; } o.g.attributes.position.needsUpdate = true; };

  return function frame(t, s = {}) {
    const c = s.cam || [0, 0, 12], b = s.blick || [0, 0, 0];
    cam.position.set(...c); cam.lookAt(...b);
    himmel.material.uniforms.oben.value.set(s.himmelOben || '#0b1440'); himmel.material.uniforms.unten.value.set(s.himmelUnten || '#020308');
    sterne.p.material.opacity = s.sterne ?? 1;
    upd(sterne, t, (q, t) => [q[0], q[1], q[2]]); sterne.p.material.size = .35 + .05 * Math.sin(t * 2);
    staub.p.material.opacity = s.staub ?? 1; staub.p.material.transparent = true;
    upd(staub, t, (q, t) => [q[0] + Math.sin(t * .3 + q[3]) * .3, ((q[1] + t * .25 + 10) % 20 + 20) % 20 - 10, q[2]]);
    const gl = s.glueh || 0; glueh.p.material.opacity = gl;
    upd(glueh, t, (q, t) => [q[0] + Math.sin(t * .5 + q[3]) * .8, q[1] + Math.cos(t * .4 + q[3] * 2) * .6 + gl * 1.5, q[2] + Math.sin(t * .3 + q[3]) * .5]);
    // Kugel
    const ku = s.kugel || 0; kopf.visible = ku > .001; kopf.scale.setScalar(Math.max(.001, ku * (1 + .04 * Math.sin(t * 1.6)))); kopf.position.set(...(s.kugelPos || [0, 0, 0]));
    kugel.material.emissiveIntensity = .45 + .15 * Math.sin(t * 1.6); kugelGlow.material.opacity = .32 * ku;
    // Ring
    const rg = s.ring || 0; ring.visible = rg > .001; ring.scale.setScalar(Math.max(.001, rg)); ring.position.set(...(s.ringPos || [0, 0, 0]));
    ring.rotation.set(.25 + Math.sin(t * .4) * .1, t * .35, -.6 + t * .15);
    // Karten: Chaos (Orbit) -> Ordnung (Ring) / ausgeblendet
    const ch = s.chaos || 0, ord = s.ordnung || 0, kp = s.kugelPos || [0, 0, 0];
    const nO = s.nOrbit ?? karten.length;
    karten.forEach((g, i) => { if (i >= nO) { g.visible = false; return; } const u = g.userData; const n = nO;
      const a = u.a + t * u.v * (1 + ch * .8); const p1 = [kp[0] + Math.cos(a) * u.r, kp[1] + u.y + Math.sin(t * .5 + u.p) * .3, kp[2] + Math.sin(a) * u.r];
      const b2 = i / n * Math.PI * 2 + t * .2; const p2 = [kp[0] + Math.cos(b2) * 3.2, kp[1] + Math.sin(b2) * .5, kp[2] + Math.sin(b2) * 3.2];
      g.position.set(...p1.map((v, k) => v + (p2[k] - v) * ord)); g.lookAt(cam.position);
      g.rotateZ((Math.sin(t * .6 + u.p) * .18) * (1 - ord));
      const sicht = Math.max(ch, ord) * (1 - (s.kartenWeg || 0)); g.visible = sicht > .01; g.scale.setScalar(Math.max(.001, sicht * .55)); });
    // Karten aus dem Handy (eigene Liste)
    (s.karten2 || []).forEach(k => { const g = karten[k.i]; g.visible = k.sicht > .01; g.scale.setScalar(Math.max(.001, k.sicht * (k.gr || .75)));
      g.position.set(...k.pos); g.lookAt(cam.position); g.rotateY(k.dreh || 0); });
    // Handy
    const ph = s.phone || 0; phone.visible = ph > .001;
    if (phone.visible) { phone.position.set(...(s.phonePos || [0, 0, 0])); const d = s.phoneDreh || [0, 0]; phone.rotation.set(d[0], d[1], d[2] || 0);
      phone.scale.setScalar(Math.max(.001, ph)); opt.zeichneBildschirm(sctx, t); sTex.needsUpdate = true; }
    bloom.strength = s.bloom ?? .45;
    comp.render();
  };
}
