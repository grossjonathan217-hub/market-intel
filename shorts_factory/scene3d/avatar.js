// Blocky toy-style avatars (and a goose) with procedural animation + live face texture.
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { emojiTexture } from './world.js';

const matCache = {};
function mat(c) { return matCache[c] || (matCache[c] = new THREE.MeshStandardMaterial({ color: c, roughness: .75 })); }
const geoCache = {};
// soft toy edges on every part (shared geometries, so it stays fast)
function rbox(w, h, d, r = .11, seg = 3) {
  const k = [w, h, d, r].map(v => v.toFixed(3)).join();
  return geoCache[k] || (geoCache[k] = Math.min(w, h, d) < .2 ? new THREE.BoxGeometry(w, h, d) : new RoundedBoxGeometry(w, h, d, seg, Math.min(r, Math.min(w, h, d) * .45)));
}
function box(w, h, d, c, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(rbox(w, h, d), typeof c === 'string' ? mat(c) : c);
  m.position.set(x, y, z); m.castShadow = true; m.receiveShadow = true; return m;
}

export class Avatar {
  constructor(spec, seed = 0) {
    this.spec = spec; this.seed = seed;
    this.root = new THREE.Group();
    this.kind = spec.kind === 'emoji' && spec.emoji === '🪿' ? 'goose' : (spec.kind || 'human');
    if (this.kind === 'goose') this.buildGoose();
    else if (this.kind === 'dog') this.buildDog();
    else if (this.kind === 'emoji') this.buildSprite();
    else this.buildHuman();
    this.faceKey = '';
  }

  buildSprite() {
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: emojiTexture(this.spec.emoji) }));
    sp.scale.set(3.5, 3.5, 1); sp.position.y = 1.8; this.root.add(sp); this.sprite = sp;
    this.headHeight = 2;
  }

  buildGoose() {
    const W = '#f7f7f2', O = '#ff9a1f';
    const body = new THREE.Group(); this.root.add(body); this.body = body;
    body.add(box(1.8, 1.4, 2.6, W, 0, 1.9, 0));
    body.add(box(1.2, .8, .8, W, 0, 2.2, -1.5)); // tail
    this.neck = new THREE.Group(); this.neck.position.set(0, 2.3, 1.1); body.add(this.neck);
    this.neck.add(box(.6, 2.0, .6, W, 0, 1.0, 0));
    this.head = new THREE.Group(); this.head.position.set(0, 2.1, 0); this.neck.add(this.head);
    this.head.add(box(.8, .7, 1.0, W, 0, 0, .1));
    this.beak = box(.5, .25, .7, O, 0, -.1, .9); this.head.add(this.beak);
    for (const sx of [-1, 1]) this.head.add(box(.12, .16, .16, '#111', sx * .41, .12, .3));
    this.wings = [];
    for (const sx of [-1, 1]) { const w = new THREE.Group(); w.position.set(sx * .9, 2.4, 0); w.add(box(.2, 1.0, 2.0, '#e8e8e0', sx * .1, -.4, 0)); body.add(w); this.wings.push(w); }
    this.legs = [];
    for (const sx of [-1, 1]) { const l = new THREE.Group(); l.position.set(sx * .45, 1.2, .2); l.add(box(.2, 1.2, .2, O, 0, -.6, 0)); l.add(box(.6, .1, .7, O, 0, -1.15, .2)); body.add(l); this.legs.push(l); }
    this.headHeight = 4.4;
  }

  buildDog() {
    const F = this.spec.fur || '#d99a4e', L = '#fff3df', D = '#6b3f1d';
    const g = new THREE.Group(); this.root.add(g); this.body = g; g.scale.setScalar(1.25);
    g.add(box(1.1, .95, 1.7, F, 0, 1.15, 0)); g.add(box(.8, .5, .3, L, 0, 1.0, .8));
    this.legs = [];
    for (const [x, z] of [[-.35, .6], [.35, .6], [-.35, -.6], [.35, -.6]]) { const l = new THREE.Group(); l.position.set(x, .8, z); l.add(box(.32, .8, .34, F, 0, -.4, 0)); l.add(box(.34, .2, .42, L, 0, -.72, .04)); g.add(l); this.legs.push(l); }
    this.head = new THREE.Group(); this.head.position.set(0, 1.75, .85); g.add(this.head);
    this.head.add(box(1.25, 1.1, 1.0, F, 0, .25, .1)); this.head.add(box(.62, .45, .5, L, 0, .02, .75)); this.head.add(box(.28, .21, .21, '#1a1a1a', 0, .2, 1.0));
    for (const sx of [-1, 1]) {
      this.head.add(box(.3, .75, .5, D, sx * .72, .3, .05));
      const ball = (r, c, x, y, z, k = 1) => { const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 16), mat(c)); m.scale.set(1, k, .5); m.position.set(x, y, z); this.head.add(m); }; ball(.17, '#141414', sx * .31, .4, .6, 1.2); ball(.06, '#ffffff', sx * .31 + .05, .48, .68); ball(.035, '#ffffff', sx * .31 - .05, .33, .68);
    }
    this.tongue = box(.26, .2, .42, '#ff6b81', 0, -.2, .95); this.head.add(this.tongue);
    g.add(box(1.0, .16, 1.0, '#e63946', 0, 1.5, .55));
    this.tail = new THREE.Group(); this.tail.position.set(0, 1.5, -.85); this.tail.add(box(.22, .8, .22, F, 0, .35, 0)); g.add(this.tail);
    this.headHeight = 2.7;
  }

  buildHuman() {
    const s = this.spec;
    const skin = s.skin || '#f1c27d', shirt = s.shirt || '#4f8cff', pants = s.pants || '#2f3542', hair = s.hair || '#2b1b0e';
    const acc = s.acc || [];
    this.hips = new THREE.Group(); this.root.add(this.hips);
    this.legs = [];
    for (const sx of [-1, 1]) {
      const p = new THREE.Group(); p.position.set(sx * .5, 2, 0);
      p.add(box(.95, 1.7, .95, pants, 0, -.85, 0)); p.add(box(1.0, .3, 1.12, s.shoes || '#262a33', 0, -1.78, .06)); p.add(box(1.04, .14, 1.18, '#f2f2f2', 0, -1.95, .07));
      this.hips.add(p); this.legs.push(p);
    }
    this.torso = new THREE.Group(); this.torso.position.y = 2; this.hips.add(this.torso);
    let torsoMat = mat(shirt);
    if (acc.includes('sweater')) {
      const c = document.createElement('canvas'); c.width = 64; c.height = 64; const g = c.getContext('2d');
      g.fillStyle = shirt; g.fillRect(0, 0, 64, 64); g.fillStyle = s.stripe || '#ffffff';
      for (let y = 10; y < 64; y += 14) g.fillRect(0, y, 64, 5);
      const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.magFilter = THREE.NearestFilter;
      torsoMat = new THREE.MeshStandardMaterial({ map: t, roughness: .9 });
    }
    this.torso.add(box(2, 2, 1, torsoMat, 0, 1, 0));
    // clothing details: collar, belt with buckle, pocket, sleeve cuffs, white shoe soles
    const shade = (c, k) => '#' + new THREE.Color(c).multiplyScalar(k).getHexString();
    this.torso.add(box(1.0, .2, 1.06, shade(shirt, .62), 0, 1.93, 0)); this.torso.add(box(2.04, .24, 1.05, shade(pants, .5), 0, .12, 0)); this.torso.add(box(.36, .26, .1, '#e8c25a', 0, .12, .52));
    if (!acc.includes('apron') && !acc.includes('jacket') && !acc.includes('sweater') && !acc.includes('badge') && !acc.includes('pizzabag')) this.torso.add(box(.46, .44, .06, shade(shirt, .8), .5, 1.38, .51));
    if (acc.includes('jacket')) for (const sx of [-1, 1]) { this.torso.add(box(.4, .34, .08, shade(s.jacket || '#1f6fd6', .78), sx * .68, .62, .56)); this.torso.add(box(.12, 1.95, .06, '#f4f7ff', sx * .36, 1, .55)); }
    if (acc.includes('badge')) { for (const y of [1.55, 1.1, .65]) this.torso.add(box(.12, .12, .06, '#e8c25a', 0, y, .52)); for (const sx of [-1, 1]) this.torso.add(box(.5, .1, .8, '#e8c25a', sx * .74, 2.02, 0)); }
    if (acc.includes('jacket')) for (const sx of [-1, 1]) this.torso.add(box(.68, 2.06, 1.1, s.jacket || '#1f6fd6', sx * .68, 1, 0));
    if (acc.includes('pizzabag')) { this.torso.add(box(1.9, 1.8, 1.0, '#c1121f', 0, 1.05, -1.05)); this.torso.add(box(1.95, .22, 1.05, '#ffffff', 0, 1.35, -1.05)); for (const sx of [-1, 1]) this.torso.add(box(.22, 2.04, 1.12, '#7a0a14', sx * .6, 1, 0)); }
    if (acc.includes('chain')) { for (const sx of [-1, 1]) { const q = box(.13, .85, .1, '#ffc400', sx * .27, 1.62, .55); q.rotation.z = -sx * .55; this.torso.add(q); } const md = new THREE.Mesh(new THREE.CylinderGeometry(.3, .3, .14, 20), mat('#ffc400')); md.rotation.x = Math.PI / 2; md.position.set(0, 1.12, .58); this.torso.add(md); }
    if (acc.includes('apron')) this.torso.add(box(1.5, 1.7, .08, '#ffffff', 0, .85, .54));
    if (acc.includes('badge')) this.torso.add(box(.35, .35, .08, '#ffd23f', .5, 1.4, .54));
    if (acc.includes('scarf')) { this.torso.add(box(2.1, .4, 1.15, s.scarf || '#e63946', 0, 1.85, 0)); this.torso.add(box(.4, 1, .12, s.scarf || '#e63946', .5, 1.3, .56)); }
    this.arms = [];
    for (const sx of [-1, 1]) {
      const p = new THREE.Group(); p.position.set(sx * 1.5, 1.85, 0);
      p.add(box(.95, 1.1, .95, shirt, 0, -.5, 0)); p.add(box(.9, .95, .9, skin, 0, -1.5, 0)); p.add(box(1.0, .2, 1.0, shade(shirt, .72), 0, -1.0, 0));
      this.torso.add(p); this.arms.push(p);
    }
    if (s.prop) {
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: emojiTexture(s.prop) }));
      sp.scale.set(1.1, 1.1, 1); sp.position.set(0, -2.2, .5); this.arms[1].add(sp);
    }
    this.neckP = new THREE.Group(); this.neckP.position.y = 2; this.torso.add(this.neckP);
    // face texture on the +z side of the head
    this.faceCanvas = document.createElement('canvas'); this.faceCanvas.width = this.faceCanvas.height = 512;
    this.faceTex = new THREE.CanvasTexture(this.faceCanvas); this.faceTex.colorSpace = THREE.SRGBColorSpace; this.faceTex.anisotropy = 8;
    const sm = mat(skin), fm = new THREE.MeshStandardMaterial({ map: this.faceTex, roughness: .8 });
    const head = new THREE.Mesh(rbox(1.3, 1.3, 1.3, .3, 7), [sm, sm, sm, sm, fm, sm]);
    head.position.y = .68; head.castShadow = true; this.neckP.add(head);
    const H = (w, h, d, x, y, z, c = hair) => this.neckP.add(box(w, h, d, c, x, .68 + y, z));
    const st = s.hair_style || 'short';
    if (['short', 'long', 'bun', 'curly', 'spiky'].includes(st)) { H(1.42, .32, 1.42, 0, .76, 0); H(1.42, .8, .26, 0, .3, -.6); H(.16, .5, 1.3, -.7, .45, -.05); H(.16, .5, 1.3, .7, .45, -.05); }
    if (st === 'long') { H(1.46, 1.9, .3, 0, -.35, -.66); H(.2, 1.5, .9, -.73, -.1, -.2); H(.2, 1.5, .9, .73, -.1, -.2); }
    if (st === 'bun') H(.62, .55, .62, 0, 1.15, -.3);
    if (st === 'curly') for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) H(.5, .45, .5, -.45 + i * .45, .95, -.45 + j * .45);
    if (st === 'spiky') for (let i = 0; i < 5; i++) { const c = new THREE.Mesh(new THREE.ConeGeometry(.22, .7, 4), mat(hair)); c.position.set(-.55 + i * .275, .68 + 1.2, -.1 + (i % 2) * .2); c.castShadow = true; this.neckP.add(c); }
    if (st === 'messy') { H(1.44, .36, 1.44, 0, .74, 0); H(1.44, .8, .26, 0, .3, -.6); for (const sx of [-1, 1]) H(.18, .55, 1.2, sx * .7, .45, -.05); for (let i = 0; i < 6; i++) { const q = box(.55, .5, .5, hair, -.5 + (i % 3) * .5, .68 + .98, i < 3 ? .42 : -.2); q.rotation.set(.3 * (i % 2 ? 1 : -1), .5 * i, .35 * ((i % 3) - 1)); this.neckP.add(q); } }
    if (st === 'cap') { H(1.46, .42, 1.46, 0, .78, 0, s.cap || '#e63946'); H(1.2, .1, .8, 0, .6, .95, s.cap || '#e63946'); }
    if (st === 'beanie') { H(1.48, .7, 1.48, 0, .7, 0, s.cap || '#2a9d8f'); H(.4, .4, .4, 0, 1.2, 0, '#ffffff'); }
    if (st === 'police') { H(1.56, .55, 1.56, 0, .85, 0, '#1f3a8a'); H(1.3, .12, .46, 0, .62, .84, '#111111'); H(.3, .3, .06, 0, .88, .79, '#ffd23f'); }
    if (st === 'chef') { const c = new THREE.Mesh(new THREE.CylinderGeometry(.78, .7, 1.2, 12), mat('#ffffff')); c.position.y = .68 + 1.25; c.castShadow = true; this.neckP.add(c); }
    if (acc.includes('beard')) { H(1.32, .36, .3, 0, -.66, .56, s.beard || hair); for (const sx of [-1, 1]) H(.16, .5, .3, sx * .6, -.42, .56, s.beard || hair); H(.6, .11, .12, 0, -.085, .7, s.beard || hair); }
    if (acc.includes('headphones')) { H(1.6, .18, .34, 0, .86, 0, '#222222'); H(.3, .62, .62, -.78, .05, 0, s.cap || '#ff3d7f'); H(.3, .62, .62, .78, .05, 0, s.cap || '#ff3d7f'); }
    this.neckP.scale.setScalar(1.13); // slightly big head = cuter, reads better on a phone
    this.hand = new THREE.Object3D(); this.hand.position.set(0, -2.05, .1); this.arms[1].add(this.hand);
    this.spoon = new THREE.Group(); this.spoon.visible = false; this.arms[1].add(this.spoon); this.spoon.position.set(0, -2.0, .2);
    { const c = box(.14, .14, 2.0, '#dfe6ee', 0, 0, .7), b = new THREE.Mesh(new THREE.SphereGeometry(.42, 12, 8), mat('#dfe6ee')); b.scale.set(1, .35, 1.3); b.position.z = 1.95; this.spoon.add(c, b); }
    this.headHeight = 4.75;
    this.drawFace(0, 'neutral', false);
  }

  drawFace(mouth, mood, blink) {
    const q = Math.round(mouth * 4);
    const key = `${q}|${mood}|${blink}`;
    if (key === this.faceKey || !this.faceCanvas) return;
    this.faceKey = key;
    const g = this.faceCanvas.getContext('2d'); g.setTransform(4, 0, 0, 4, 0, 0); const s = this.spec, acc = s.acc || [];
    g.fillStyle = s.skin || '#f1c27d'; g.fillRect(0, 0, 128, 128);
    const ey = mood === 'sad' ? 58 : 54;
    const hairC = s.hair_style === 'bald' ? (s.beard || '#6b5a4a') : (s.hair || '#2b1b0e');
    for (const ex of [38, 90]) {
      const L = ex < 64;
      if (blink === true || (blink === 'one' && L)) { g.fillStyle = '#1a1a1a'; g.fillRect(ex - 10, ey + 4, 20, 5); }
      else {
        const eh = mood === 'shock' ? 32 : 25, ew = mood === 'shock' ? 21 : 17;
        g.fillStyle = '#16181d'; g.beginPath(); g.roundRect(ex - ew / 2, ey - eh / 2, ew, eh, 8); g.fill();
        g.fillStyle = '#fff'; g.beginPath(); g.arc(ex - 2.5, ey - eh / 2 + 7, 4, 0, 7); g.fill();
        if (mood === 'sad') { g.fillStyle = '#7ec8ff'; g.beginPath(); g.ellipse(L ? ex - 9 : ex + 9, ey + 20, 4, 7, 0, 0, 7); g.fill(); }
      }
      // brows: sad = inner ends up, angry = inner ends down, shock = high
      const inn = L ? 1 : -1, tilt = mood === 'sad' ? -7 : mood === 'angry' ? 8 : 0, by = ey - (mood === 'shock' ? 30 : mood === 'angry' ? 17 : 23);
      g.strokeStyle = hairC; g.lineWidth = 6; g.lineCap = 'round';
      g.beginPath(); g.moveTo(ex - inn * 11, by - tilt * .5); g.lineTo(ex + inn * 11, by + tilt); g.stroke();
    }
    if (acc.includes('glasses')) {
      g.strokeStyle = '#222'; g.lineWidth = 5;
      for (const ex of [38, 90]) { g.beginPath(); g.roundRect(ex - 18, ey - 17, 36, 34, 10); g.stroke(); }
      g.beginPath(); g.moveTo(56, ey); g.lineTo(72, ey); g.stroke();
    }
    if (mood === 'happy' || mood === 'happy_calm' || acc.includes('blush')) { g.fillStyle = 'rgba(255,120,140,.6)'; g.beginPath(); g.ellipse(26, 76, 10, 6, 0, 0, 7); g.fill(); g.beginPath(); g.ellipse(102, 76, 10, 6, 0, 0, 7); g.fill(); }
    g.fillStyle = '#5a1a1a'; g.strokeStyle = '#3a1a1a'; g.lineWidth = 5; g.lineCap = 'round';
    if (q > 0) { const h = 6 + q * 6; g.beginPath(); g.roundRect(50, 86 - h / 2, 28, h, 7); g.fill(); }
    else if (mood === 'angry') { g.beginPath(); g.moveTo(52, 92); g.lineTo(76, 92); g.stroke(); }
    else if (mood === 'happy' || mood === 'happy_calm') { g.beginPath(); g.arc(64, 80, 16, .15 * Math.PI, .85 * Math.PI); g.fill(); }
    else if (mood === 'sad') { g.beginPath(); g.arc(64, 100, 13, 1.2 * Math.PI, 1.8 * Math.PI); g.stroke(); }
    else if (mood === 'shock') { g.beginPath(); g.ellipse(64, 90, 8, 11, 0, 0, 7); g.fill(); }
    else { g.beginPath(); g.arc(64, 80, 13, .2 * Math.PI, .8 * Math.PI); g.stroke(); }
    this.faceTex.needsUpdate = true;
  }

  // st: {t, mouth, mood, walk (0/1), dance, cheer}
  animate(st) {
    const t = st.t + this.seed * 1.37, m = st.mouth || 0;
    const mood = st.mood || 'neutral';
    if (this.kind === 'emoji') { this.sprite.position.y = 1.8 + Math.abs(Math.sin(t * 5)) * (mood === 'happy' ? 1 : .15); return; }
    if (this.kind === 'goose') {
      const hop = mood === 'happy' ? Math.abs(Math.sin(t * 6)) * 1.2 : 0;
      this.body.position.y = hop;
      this.neck.rotation.x = Math.sin(t * 3) * .12 + (st.walk ? .5 : 0) + m * .6;
      this.head.rotation.x = -this.neck.rotation.x * .7;
      this.beak.position.z = .9; this.beak.scale.y = 1 + m * 2 + (st.honk ? Math.abs(Math.sin(t * 20)) * 2 : 0);
      const flap = mood === 'happy' || st.honk || st.walk ? Math.sin(t * 16) * .6 : Math.sin(t * 2) * .05;
      this.wings[0].rotation.z = -Math.abs(flap); this.wings[1].rotation.z = Math.abs(flap);
      if (st.action === 'run' || st.action === 'panic') st.walk = true;
      const w = st.walk ? Math.sin(t * (st.action ? 18 : 12)) * .6 : 0;
      this.legs[0].rotation.x = w; this.legs[1].rotation.x = -w;
      this.body.rotation.z = st.walk ? Math.sin(t * 12) * .08 : 0;
      return;
    }
    if (this.kind === 'dog') {
      const run = st.walk || st.action === 'run', w = run ? Math.sin(t * 16) * .7 : 0, dr = st.action === 'drink';
      this.legs.forEach((l, i) => { l.rotation.x = (i === 0 || i === 3 ? w : -w); });
      this.tail.rotation.set(.5, 0, Math.sin(t * (dr || mood === 'happy' ? 22 : 9)) * .6);
      this.head.rotation.x = dr ? .62 + Math.sin(t * 13) * .14 : Math.sin(t * 1.7) * .08 - .1;
      this.head.rotation.z = dr ? 0 : Math.sin(t * .9) * .22;
      this.head.position.y = dr ? 1.45 : 1.75;
      this.tongue.visible = true; this.tongue.position.z = dr ? .95 + Math.sin(t * 13) * .12 : .95;
      this.body.position.y = mood === 'happy' ? Math.abs(Math.sin(t * 8)) * .4 : 0;
      return;
    }
    const blink = st.eyes === 'closed' ? true : st.eyes === 'one' ? 'one' : st.action === 'sleep' || ((t * 1.0) % 3.4) < .13;
    this.drawFace(m, ['cheer', 'laugh'].includes(st.action) ? 'happy' : st.action === 'flail' ? 'shock' : st.action === 'panic' ? 'shock' : st.action === 'hungry' ? 'sad' : mood, blink);
    let y = 0, armL = [0, 0], armR = [0, 0], legSwing = 0, headX = 0, headY = 0, torsoX = 0, rootRZ = 0;
    const breathe = Math.sin(t * 2.2) * .025;
    if (st.walk) {
      legSwing = Math.sin(t * 9) * .75; armL = [-legSwing * .9, 0]; armR = [legSwing * .9, 0]; y = Math.abs(Math.cos(t * 9)) * .18;
    }
    if (mood === 'happy') {
      y = Math.abs(Math.sin(t * 6.5)) * 1.3;
      armL = [Math.sin(t * 13) * .25, -2.6]; armR = [Math.sin(t * 13 + 1) * .25, 2.6];
      legSwing = y > .3 ? .25 : 0; headX = -.15;
    } else if (mood === 'sad') {
      headX = .38; torsoX = .1; armL = [.05, .05]; armR = [.05, -.05];
    } else if (mood === 'shock') {
      headX = -.2; torsoX = -.12; armL = [-.6, -1.0]; armR = [-.6, 1.0]; y = Math.max(0, Math.sin(t * 2.5)) * .15;
    } else if (st.dance) {
      y = Math.abs(Math.sin(t * 5)) * .5; rootRZ = Math.sin(t * 5) * .12;
      armL = [Math.sin(t * 5) * .5 - .5, -1.6 - Math.sin(t * 5) * .6]; armR = [-Math.sin(t * 5) * .5 - .5, 1.6 - Math.sin(t * 5) * .6];
      legSwing = Math.sin(t * 5) * .3;
    }
    const act = st.action;
    if (act === 'run' || act === 'panic') {
      const f = act === 'panic' ? 15 : 13;
      legSwing = Math.sin(t * f) * 1.0; y = Math.abs(Math.cos(t * f)) * .35; torsoX = .18;
      armL = act === 'panic' ? [-2.6 + Math.sin(t * 20) * .3, -.4] : [-legSwing, 0];
      armR = act === 'panic' ? [-2.6 + Math.cos(t * 20) * .3, .4] : [legSwing, 0];
    } else if (act === 'pedal') {
      y = -.55; legSwing = 0;
      armL = [-1.1, -.1]; armR = [-1.1, .1]; torsoX = .25;
    } else if (act === 'knit') {
      armL = [-1.15 + Math.sin(t * 9) * .12, .45]; armR = [-1.15 - Math.sin(t * 9) * .12, -.45]; headX = .3;
    } else if (act === 'eat') {
      const k = (Math.sin(t * 4) + 1) / 2; armR = [-2.2 * k - .3, .55 * k]; headX = -.05;
    } else if (act === 'game') {
      armL = [-1.25 + Math.sin(t * 17) * .05, .35]; armR = [-1.25 + Math.cos(t * 15) * .05, -.35]; headX = .32;
    } else if (act === 'hungry') {
      armL = [-.7, .5]; armR = [-.7, -.5]; headX = .3; torsoX = .12;
    } else if (act === 'shiver') {
      armL = [-.9, .8]; armR = [-.9, -.8]; this.root.position.x += Math.sin(t * 60) * .04;
    } else if (act === 'wait') {
      armR = [-1.6, .3]; headX = .25; headY = Math.sin(t * .8) * .2;
    } else if (act === 'cheer') {
      y = Math.abs(Math.sin(t * 6.5)) * 1.2; armL = [Math.sin(t * 13) * .25, -2.6]; armR = [Math.sin(t * 13 + 1) * .25, 2.6]; headX = -.15;
    }
    if (act === 'laugh') { y = Math.abs(Math.sin(t * 9)) * .22; torsoX = .12 + Math.sin(t * 9) * .1; armL = [-.9, .75]; armR = [-.9, -.75]; headX = -.2; }
    if (act === 'flail') { y = Math.abs(Math.sin(t * 8)) * .35; armL = [-2.7 + Math.sin(t * 19) * .35, -.35]; armR = [-2.7 + Math.cos(t * 19) * .35, .35]; headY = Math.sin(t * 6) * .4; }
    if (act === 'taste') { armR = [-1.95 + Math.sin(t * 5) * .06, -.42]; headX = .16; }
    if (st.hold && m <= .05 && !['cheer', 'flail', 'taste', 'run', 'panic'].includes(act)) armR = [-1.0 + Math.sin(t * 1.4) * .05, .12];
    if (st.hold && act === 'laugh') armR = [-1.3, .3];
    if (st.open) { const k = Math.min(1, Math.max(0, (st.openT - .9) / .5)); armR = [-1.35 - 1.3 * k, .1 + .1 * k]; }
    if (st.spoon) armR = [-2.3 + Math.sin(t * 7) * .25, .3];
    if (st.lookUp) headX = -.42;
    if (act === 'sleep') {
      armL = [0, -.1]; armR = [0, .1]; legSwing = 0; y = 0; headX = 0;
    }
    if (st.open || st.spoon || (act && act !== 'sleep' && act !== 'cheer' && m <= .05)) { /* action owns the body */ }
    else if (m > .05 && mood !== 'happy') { // talking gestures
      armR = [-.6 - Math.sin(t * 3.1) * .45 * (.5 + m), .35 + Math.sin(t * 2.3) * .25];
      if (st.hold) { armL = armR.map((v, i) => i ? -v : v); armR = [-1.0, .12]; }
      else if (Math.sin(t * .9) > .2) armL = [-.4 - Math.sin(t * 2.7) * .3, -.3];
      headX += Math.sin(t * 8.5) * .07 * (.4 + m); headY = Math.sin(t * 1.7) * .15;
    } else if (!st.walk && ['neutral', 'happy_calm', 'angry'].includes(mood) && !st.dance) {
      armL = [Math.sin(t * 1.3) * .05, -.06]; if (!st.hold) armR = [-Math.sin(t * 1.3) * .05, .06]; headY = Math.sin(t * .7) * .18;
    }
    this.hips.position.y = y;
    this.legs[0].rotation.x = legSwing; this.legs[1].rotation.x = -legSwing;
    if (act === 'pedal') { this.legs[0].rotation.x = -1.2 + Math.sin(t * 11) * .6; this.legs[1].rotation.x = -1.2 - Math.sin(t * 11) * .6; }
    this.arms[0].rotation.set(armL[0], 0, armL[1]); this.arms[1].rotation.set(armR[0], 0, armR[1]);
    this.torso.rotation.x = torsoX; this.torso.scale.y = 1 + breathe;
    this.neckP.rotation.set(headX, headY, 0);
    this.root.rotation.z = rootRZ;
    this.root.rotation.x = st.action === 'sleep' ? -Math.PI / 2 : 0;
    if (st.action === 'sleep') this.root.position.y = .55;
  }
}

const NPC_SKIN = ['#f1c27d', '#ffdbac', '#e0ac69', '#c68642', '#8d5524', '#6b4226'];
const NPC_SHIRT = ['#ff3b4e', '#1f8fff', '#19c55f', '#ffc61a', '#8f4dff', '#00c2b2', '#ff7a1a', '#ff5fa2', '#3d4f7a', '#ffffff'];
const NPC_HAIR = ['#1a1a1a', '#3b2a1a', '#a0522d', '#e6c27a', '#d9d9d9', '#c0392b'];
const STYLES = ['short', 'long', 'bun', 'curly', 'spiky', 'cap', 'beanie', 'messy', 'messy', 'short'];
export function randomSpec(r, snow) {
  const p = a => a[Math.floor(r() * a.length)];
  const s = { skin: p(NPC_SKIN), shirt: p(NPC_SHIRT), pants: p(['#2f3542', '#34495e', '#5d4037', '#1e272e', '#576574']), hair: p(NPC_HAIR), hair_style: p(STYLES), cap: p(NPC_SHIRT), acc: [] };
  if (r() < .2) s.acc.push('glasses');
  if (r() < .35) { s.acc.push('jacket'); s.jacket = p(NPC_SHIRT); }
  if (snow || r() < .15) { s.acc.push('sweater'); s.stripe = '#ffffff'; }
  return s;
}
