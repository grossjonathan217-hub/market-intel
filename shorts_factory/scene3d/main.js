// Entry: loads the timeline exported by make_short.py and exposes
// window.renderFrame(f) for the headless renderer (render3d.js).
import * as THREE from 'three';
import { World, ZONES, BG, rng } from './world.js';
import { Avatar, randomSpec } from './avatar.js';
import { Director } from './director.js';

const W = 720, H = 1280;
const renderer = new THREE.WebGLRenderer({ canvas: document.getElementById('c'), antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(W, H, false);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, W / H, .1, 2000);
const $ = id => document.getElementById(id);

let solids = [];
const ray = new THREE.Raycaster();
let TL, world, director, cast = {}, npcs = [], curBeat = -1, stage = new THREE.Vector3(), layout = {};

async function setup() {
  const q = new URLSearchParams(location.search);
  TL = await (await fetch(q.get('tl') || '/timeline.json')).json();
  await document.fonts.load('900 40px Inter'); await document.fonts.load('40px "Noto Color Emoji"');
  world = new World(scene, TL.seed || 1);
  let i = 0;
  for (const id of TL.cast_ids) { const a = new Avatar(TL.cast[id], i++); scene.add(a.root); a.root.visible = false; cast[id] = a; }
  const r = rng(99 + (TL.seed || 0));
  const snowy = TL.beats.some(b => (b.bg || '').startsWith('snow'));
  for (let k = 0; k < 16; k++) {
    const a = new Avatar(randomSpec(r, snowy), 10 + k); a.root.scale.setScalar(.92 + r() * .1);
    a.home = { ang: r() * Math.PI * 2, rad: 9 + r() * 10, lane: -10 - r() * 14, speed: 2 + r() * 1.6, phase: r() * 40, x0: (r() - .5) * 30 };
    scene.add(a.root); npcs.push(a);
  }
  director = new Director(TL, cast);
  // camera collision: everything solid except characters, ground-level decals, sky and effects
  for (const a of [...Object.values(cast), ...npcs]) a.root.traverse(o => { o.userData.nc = true; });
  solids = [];
  scene.traverse(o => {
    if (!o.isMesh || o.userData.nc || o === world.sky || o.material.transparent) return;
    const g = o.geometry; if (!g.boundingBox) g.computeBoundingBox();
    if (g.boundingBox.max.y - g.boundingBox.min.y < .6) return; // floors, roads, water
    solids.push(o);
  });
  window.TOTAL_FRAMES = Math.floor(TL.total * TL.fps);
  window.ready = true;
}

function beatAt(t) {
  if (t < TL.beats[0].start) return TL.beats[0];
  for (const b of TL.beats) if (t >= b.start && t < b.end) return b;
  return TL.beats[TL.beats.length - 1];
}

function moodOf(b, id) {
  const m = b.mood || {};
  if (typeof m === 'string') return m;
  return m[id] || m['*'] || 'neutral';
}

function enterBeat(b) {
  stage = world.applyEnv(b.bg, b).clone();
  renderer.toneMappingExposure = world.exposure || 1;
  const on = b.on_screen || [];
  layout = {};
  const n = on.length, sp = n >= 5 ? 3.0 : 3.4;
  on.forEach((id, i) => {
    const x = (i - (n - 1) / 2) * sp;
    const z = (id === b.focus ? 1.0 : 0) - Math.abs(x) * .12;
    layout[id] = new THREE.Vector3(stage.x + x, 0, stage.z + z);
  });
  for (const [id, a] of Object.entries(cast)) a.root.visible = !!layout[id];
  director.enterBeat(b, stage, layout);
}

function placeNPCs(t, b) {
  const zone = (BG[b.bg] || {}).zone;
  const env = world.env;
  const happy = b.energy === 'happy';
  npcs.forEach((a, k) => {
    if (zone === 'room' || (k > 9 && zone !== 'plaza' && !happy)) { a.root.visible = false; return; }
    a.root.visible = true;
    const h = a.home;
    let pos, yaw, st = { t, mood: 'neutral' };
    if (happy) {
      const ang = Math.PI + (k / 15 - .5) * 2.6;
      pos = new THREE.Vector3(stage.x + Math.sin(ang) * (8 + (k % 3) * 2.5), 0, stage.z - 4 - Math.abs(Math.cos(ang)) * 6 - (k % 3) * 2);
      yaw = Math.atan2(stage.x - pos.x, stage.z + 8 - pos.z);
      st.mood = 'happy';
    } else if (env === 'party') {
      pos = new THREE.Vector3(stage.x + Math.cos(h.ang) * h.rad, 0, stage.z - 12 + Math.sin(h.ang) * 6);
      yaw = Math.sin(t + k) * .5; st.dance = true;
    } else if (env === 'blackout' && zone === 'plaza') {
      pos = new THREE.Vector3(stage.x + h.x0, 0, stage.z + h.lane * .7);
      yaw = Math.sin(k) * 2; st.mood = k % 2 ? 'sad' : 'shock';
    } else {
      const span = 50, d = ((t * h.speed + h.phase) % (2 * span));
      const dir = d < span ? 1 : -1, x = d < span ? d - span / 2 : span * 1.5 - d;
      pos = new THREE.Vector3(stage.x + x, 0, stage.z + h.lane);
      yaw = dir * Math.PI / 2; st.walk = true;
      if (zone === 'station') { pos = new THREE.Vector3(stage.x + h.x0, 0, stage.z + h.lane * .6); yaw = Math.PI; st.walk = false; st.dance = b.energy === 'high'; }
    }
    a.root.position.copy(pos); a.root.rotation.y = yaw;
    a.animate(st);
  });
}

function placeCast(t, b, f) {
  const bt = t - b.start;
  const shotFacing = director.facing || {};
  for (const [id, a] of Object.entries(cast)) {
    if (!layout[id]) continue;
    const p = layout[id].clone();
    let yaw = shotFacing[id] ?? 0, walk = false;
    if ((b.enter || []).includes(id) && bt < 1.4) {
      const u = Math.min(1, bt / 1.4), side = p.x >= stage.x ? 1 : -1;
      p.x += side * 14 * (1 - u); yaw = side > 0 ? -Math.PI / 2 : Math.PI / 2; walk = u < 1;
    }
    const wf = director.walkOffset(id, t);
    if (wf) { p.add(wf.offset); yaw = wf.yaw; walk = true; }
    a.root.position.copy(p); a.root.rotation.y = yaw;
    const mouth = (TL.mouth[id] || [])[f] || 0;
    const honk = (TL.honks || []).some(h => t >= h && t < h + .6);
    a.animate({ t, mouth, mood: moodOf(b, id), walk, honk: a.kind === 'goose' && honk, dance: world.env === 'party' && b.energy === 'high' && mouth < .05 && moodOf(b, id) === 'neutral' });
  }
}

function ease(x) { x = Math.max(0, Math.min(1, x)); return 1 - Math.pow(1 - x, 3); }

function overlay(t, b) {
  const bt = t - b.start;
  $('bar').style.width = (W * t / TL.total) + 'px';
  const card = $('card');
  if (b.label) {
    const p = ease(bt / .2);
    card.style.opacity = 1; card.style.transform = `translateX(-50%) translateY(${(1 - p) * -170}px)`;
    const sub = b.sub && bt > .12 ? `<br><div class="s" style="opacity:${ease((bt - .12) / .2)}">${b.sub}</div>` : '';
    card.innerHTML = `<div class="l" style="background:${b.label_color || '#ff3d6e'}">${b.label}</div>${sub}`;
  } else card.style.opacity = 0;
  const icons = b.icons || [];
  const ic = $('icons');
  if (icons.length && bt < 2.6) {
    ic.innerHTML = icons.map((e, i) => { const p = ease((bt - .2 - i * .12) / .3); const out = bt > 2.2 ? ease((bt - 2.2) / .4) : 0; return `<span style="transform:scale(${Math.max(0, p - out)}) translateY(${Math.sin(t * 3 + i) * 6}px)">${e}</span>`; }).join('');
  } else ic.innerHTML = '';
  // one big word at a time (trend style)
  let word = null, who = null;
  for (const ln of TL.lines) {
    if (t < ln.start - .05 || t > ln.end + .25) continue;
    for (const w of ln.words) if (t >= w[1] - .04) { word = w; who = ln.who; }
  }
  const el = $('word');
  if (word) {
    const txt = word[0].replace(/["“”]/g, '');
    const age = t - word[1];
    const sc = 1.18 - .18 * ease(age / .09);
    el.textContent = txt.toLowerCase();
    el.style.fontSize = (txt.length > 11 ? 70 : txt.length > 8 ? 82 : 96) + 'px';
    el.style.transform = `scale(${sc})`;
    el.style.opacity = 1;
  } else el.style.opacity = 0;
  const wh = $('who');
  if (word && who !== 'narrator') {
    const c = who === 'crowd' ? { name: 'EVERYONE', caption: '#f2ff26' } : TL.cast[who];
    wh.textContent = c.name.toUpperCase(); wh.style.background = c.caption || '#5ef2ff'; wh.style.opacity = 1;
  } else wh.style.opacity = 0;
  // transitions: whip-pan between beats, quick zoom-blur on every camera cut
  const cv = document.getElementById('c');
  const last = b.index === TL.beats.length - 1, W2 = .11;
  let tx = 0, blur = 0, sc = 1;
  if (!last && t > b.end - W2) { const k = (t - (b.end - W2)) / W2; tx = -k * k * 300; blur = k * 16; sc = (360 + Math.abs(tx)) / 360; }
  else if (b.index > 0 && bt < W2) { const k = 1 - bt / W2; tx = k * k * 300; blur = k * 16; sc = (360 + Math.abs(tx)) / 360; }
  else { const sh = director.curShot; if (sh && t - sh.start < .07 && sh.start > b.start + .01) { const k = 1 - (t - sh.start) / .07; sc = 1 + .05 * k; blur = 3 * k; } }
  cv.style.transform = `translateX(${tx}px) scale(${sc})`;
  cv.style.filter = blur > .2 ? `blur(${blur}px)` : 'none';
  $('flash').style.opacity = b.index > 0 && bt < .05 ? .25 * (1 - bt / .05) : 0;
}

window.renderFrame = (f) => {
  const t = f / TL.fps;
  const b = beatAt(t);
  if (b.index !== curBeat) { curBeat = b.index; enterBeat(b); }
  director.update(t, b);
  placeCast(t, b, f);
  placeNPCs(t, b);
  const cam = director.camera(t, b);
  // keep the camera out of buildings/props: pull it in front of the first obstacle
  const blocked = () => { const d = cam.pos.clone().sub(cam.look), l = d.length(); if (l < .5) return null; d.normalize(); ray.set(cam.look, d); ray.far = l; const h = ray.intersectObjects(solids, false)[0]; return h ? { h, d } : null; };
  let bl = blocked();
  // far shots: rise above the obstacle; close shots: step in front of it
  for (let k = 0; bl && k < 8 && cam.pos.distanceTo(cam.look) > 22; k++) { cam.pos.y += 6; bl = blocked(); }
  if (bl) cam.pos.copy(cam.look).addScaledVector(bl.d, Math.max(1.2, bl.h.distance - .8));
  camera.position.copy(cam.pos); camera.fov = cam.fov; camera.updateProjectionMatrix();
  camera.lookAt(cam.look);
  if (cam.roll) camera.rotateZ(cam.roll);
  world.update(t, stage, camera.position, cam.look);
  renderer.render(scene, camera);
  overlay(t, b);
  return true;
};

setup();
