// Blocky toy-style avatars (and a goose) with procedural animation + live face texture.
import * as THREE from 'three';
import { emojiTexture } from './world.js';

const matCache = {};
function mat(c) { return matCache[c] || (matCache[c] = new THREE.MeshStandardMaterial({ color: c, roughness: .75 })); }
function box(w, h, d, c, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), typeof c === 'string' ? mat(c) : c);
  m.position.set(x, y, z); m.castShadow = true; m.receiveShadow = true; return m;
}

export class Avatar {
  constructor(spec, seed = 0) {
    this.spec = spec; this.seed = seed;
    this.root = new THREE.Group();
    this.kind = spec.kind === 'emoji' && spec.emoji === '🪿' ? 'goose' : (spec.kind || 'human');
    if (this.kind === 'goose') this.buildGoose();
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

  buildHuman() {
    const s = this.spec;
    const skin = s.skin || '#f1c27d', shirt = s.shirt || '#4f8cff', pants = s.pants || '#2f3542', hair = s.hair || '#2b1b0e';
    const acc = s.acc || [];
    this.hips = new THREE.Group(); this.root.add(this.hips);
    this.legs = [];
    for (const sx of [-1, 1]) {
      const p = new THREE.Group(); p.position.set(sx * .5, 2, 0);
      p.add(box(.95, 1.7, .95, pants, 0, -.85, 0)); p.add(box(1.0, .35, 1.1, '#222', 0, -1.83, .05));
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
    if (acc.includes('apron')) this.torso.add(box(1.5, 1.7, .08, '#ffffff', 0, .85, .54));
    if (acc.includes('badge')) this.torso.add(box(.35, .35, .08, '#ffd23f', .5, 1.4, .54));
    if (acc.includes('scarf')) { this.torso.add(box(2.1, .4, 1.15, s.scarf || '#e63946', 0, 1.85, 0)); this.torso.add(box(.4, 1, .12, s.scarf || '#e63946', .5, 1.3, .56)); }
    this.arms = [];
    for (const sx of [-1, 1]) {
      const p = new THREE.Group(); p.position.set(sx * 1.5, 1.85, 0);
      p.add(box(.95, 1.1, .95, shirt, 0, -.5, 0)); p.add(box(.9, .95, .9, skin, 0, -1.5, 0));
      this.torso.add(p); this.arms.push(p);
    }
    if (s.prop) {
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: emojiTexture(s.prop) }));
      sp.scale.set(1.1, 1.1, 1); sp.position.set(0, -2.2, .5); this.arms[1].add(sp);
    }
    this.neckP = new THREE.Group(); this.neckP.position.y = 2; this.torso.add(this.neckP);
    // face texture on the +z side of the head
    this.faceCanvas = document.createElement('canvas'); this.faceCanvas.width = this.faceCanvas.height = 128;
    this.faceTex = new THREE.CanvasTexture(this.faceCanvas); this.faceTex.colorSpace = THREE.SRGBColorSpace;
    const sm = mat(skin), fm = new THREE.MeshStandardMaterial({ map: this.faceTex, roughness: .8 });
    const head = new THREE.Mesh(new THREE.BoxGeometry(1.3, 1.3, 1.3), [sm, sm, sm, sm, fm, sm]);
    head.position.y = .68; head.castShadow = true; this.neckP.add(head);
    const H = (w, h, d, x, y, z, c = hair) => this.neckP.add(box(w, h, d, c, x, .68 + y, z));
    const st = s.hair_style || 'short';
    if (['short', 'long', 'bun', 'curly', 'spiky'].includes(st)) { H(1.42, .32, 1.42, 0, .76, 0); H(1.42, .8, .26, 0, .3, -.6); H(.16, .5, 1.3, -.7, .45, -.05); H(.16, .5, 1.3, .7, .45, -.05); }
    if (st === 'long') { H(1.46, 1.9, .3, 0, -.35, -.66); H(.2, 1.5, .9, -.73, -.1, -.2); H(.2, 1.5, .9, .73, -.1, -.2); }
    if (st === 'bun') H(.62, .55, .62, 0, 1.15, -.3);
    if (st === 'curly') for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) H(.5, .45, .5, -.45 + i * .45, .95, -.45 + j * .45);
    if (st === 'spiky') for (let i = 0; i < 5; i++) { const c = new THREE.Mesh(new THREE.ConeGeometry(.22, .7, 4), mat(hair)); c.position.set(-.55 + i * .275, .68 + 1.2, -.1 + (i % 2) * .2); c.castShadow = true; this.neckP.add(c); }
    if (st === 'cap') { H(1.46, .42, 1.46, 0, .78, 0, s.cap || '#e63946'); H(1.2, .1, .8, 0, .6, .95, s.cap || '#e63946'); }
    if (st === 'beanie') { H(1.48, .7, 1.48, 0, .7, 0, s.cap || '#2a9d8f'); H(.4, .4, .4, 0, 1.2, 0, '#ffffff'); }
    if (st === 'police') { H(1.56, .55, 1.56, 0, .85, 0, '#1f3a8a'); H(1.3, .12, .7, 0, .58, .95, '#111111'); H(.3, .3, .06, 0, .88, .79, '#ffd23f'); }
    if (st === 'chef') { const c = new THREE.Mesh(new THREE.CylinderGeometry(.78, .7, 1.2, 12), mat('#ffffff')); c.position.y = .68 + 1.25; c.castShadow = true; this.neckP.add(c); }
    if (acc.includes('beard')) { H(1.32, .5, .3, 0, -.58, .58, s.beard || hair); H(.7, .14, .12, 0, -.2, .7, s.beard || hair); }
    if (acc.includes('headphones')) { H(1.6, .18, .34, 0, .86, 0, '#222222'); H(.3, .62, .62, -.78, .05, 0, s.cap || '#ff3d7f'); H(.3, .62, .62, .78, .05, 0, s.cap || '#ff3d7f'); }
    this.headHeight = 4.7;
    this.drawFace(0, 'neutral', false);
  }

  drawFace(mouth, mood, blink) {
    const q = Math.round(mouth * 4);
    const key = `${q}|${mood}|${blink}`;
    if (key === this.faceKey || !this.faceCanvas) return;
    this.faceKey = key;
    const g = this.faceCanvas.getContext('2d'), s = this.spec, acc = s.acc || [];
    g.fillStyle = s.skin || '#f1c27d'; g.fillRect(0, 0, 128, 128);
    const ey = mood === 'sad' ? 58 : 52;
    for (const ex of [40, 88]) {
      if (blink) { g.fillStyle = '#1a1a1a'; g.fillRect(ex - 9, ey + 4, 18, 4); continue; }
      const eh = mood === 'shock' ? 24 : 18;
      g.fillStyle = '#1a1a1a'; g.beginPath(); g.roundRect(ex - 7, ey - eh / 2, 14, eh, 6); g.fill();
      g.fillStyle = '#fff'; g.fillRect(ex - 4, ey - eh / 2 + 3, 4, 4);
      if (mood === 'sad') { g.strokeStyle = '#1a1a1a'; g.lineWidth = 4; g.beginPath(); g.moveTo(ex - 10, ey - 16 + (ex < 64 ? 4 : -4) * -1); g.lineTo(ex + 10, ey - 16 + (ex < 64 ? -4 : 4) * -1); g.stroke(); }
    }
    if (acc.includes('glasses')) {
      g.strokeStyle = '#222'; g.lineWidth = 5;
      for (const ex of [40, 88]) { g.beginPath(); g.roundRect(ex - 15, ey - 14, 30, 28, 8); g.stroke(); }
      g.beginPath(); g.moveTo(55, ey); g.lineTo(73, ey); g.stroke();
    }
    if (mood === 'happy' || acc.includes('blush')) { g.fillStyle = 'rgba(255,120,140,.6)'; g.beginPath(); g.ellipse(26, 76, 10, 6, 0, 0, 7); g.fill(); g.beginPath(); g.ellipse(102, 76, 10, 6, 0, 0, 7); g.fill(); }
    g.fillStyle = '#5a1a1a'; g.strokeStyle = '#3a1a1a'; g.lineWidth = 5; g.lineCap = 'round';
    if (q > 0) { const h = 6 + q * 6; g.beginPath(); g.roundRect(50, 86 - h / 2, 28, h, 7); g.fill(); }
    else if (mood === 'happy') { g.beginPath(); g.arc(64, 80, 16, .15 * Math.PI, .85 * Math.PI); g.fill(); }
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
    const blink = st.action === 'sleep' || ((t * 1.0) % 3.4) < .13;
    this.drawFace(m, st.action === 'cheer' ? 'happy' : st.action === 'panic' ? 'shock' : st.action === 'hungry' ? 'sad' : mood, blink);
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
    if (act === 'sleep') {
      armL = [0, -.1]; armR = [0, .1]; legSwing = 0; y = 0; headX = 0;
    }
    if (act && act !== 'sleep' && act !== 'cheer' && m <= .05) { /* action owns the body */ }
    else if (m > .05 && mood !== 'happy') { // talking gestures
      armR = [-.6 - Math.sin(t * 3.1) * .45 * (.5 + m), .35 + Math.sin(t * 2.3) * .25];
      if (Math.sin(t * .9) > .2) armL = [-.4 - Math.sin(t * 2.7) * .3, -.3];
      headX += Math.sin(t * 8.5) * .07 * (.4 + m); headY = Math.sin(t * 1.7) * .15;
    } else if (!st.walk && mood === 'neutral' && !st.dance) {
      armL = [Math.sin(t * 1.3) * .05, -.06]; armR = [-Math.sin(t * 1.3) * .05, .06]; headY = Math.sin(t * .7) * .18;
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
const NPC_SHIRT = ['#e74c3c', '#3498db', '#2ecc71', '#f1c40f', '#9b59b6', '#1abc9c', '#e67e22', '#ff6b9d', '#34495e', '#ffffff'];
const NPC_HAIR = ['#1a1a1a', '#3b2a1a', '#a0522d', '#e6c27a', '#d9d9d9', '#c0392b'];
const STYLES = ['short', 'long', 'bun', 'curly', 'spiky', 'cap', 'beanie', 'bald', 'short'];
export function randomSpec(r, snow) {
  const p = a => a[Math.floor(r() * a.length)];
  const s = { skin: p(NPC_SKIN), shirt: p(NPC_SHIRT), pants: p(['#2f3542', '#34495e', '#5d4037', '#1e272e', '#576574']), hair: p(NPC_HAIR), hair_style: p(STYLES), cap: p(NPC_SHIRT), acc: [] };
  if (r() < .25) s.acc.push('glasses');
  if (snow || r() < .15) { s.acc.push('sweater'); s.stripe = '#ffffff'; }
  return s;
}
