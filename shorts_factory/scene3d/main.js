// Entry: loads the timeline exported by make_short.py and exposes
// window.renderFrame(f) for the headless renderer (render3d.js).
import * as THREE from 'three';
import { World, ZONES, BG, rng, emojiTexture } from './world.js';
import { Avatar, randomSpec } from './avatar.js';
import { Director } from './director.js';
import { Concept } from './concepts.js';
import { Post } from './post.js';
import { applyBlox, plasticAvatar, nameTag, username, RIM } from './blox.js';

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

let solids = [], insertSprite;
const bubbles = [], _v = new THREE.Vector3();
const STYLE = new URLSearchParams(location.search).get('style') || 'blox';
const ray = new THREE.Raycaster();
let post = null; const TITLES = () => TL.titles !== false; // no titles = only the spoken word on screen
let concept = null; const live = {}, spots = [];
let TL, world, director, cast = {}, npcs = [], curBeat = -1, stage = new THREE.Vector3(), layout = {};

async function setup() {
  const q = new URLSearchParams(location.search);
  TL = await (await fetch(q.get('tl') || '/timeline.json')).json();
  await document.fonts.load('900 40px Inter'); await document.fonts.load('600 40px Fredoka'); await document.fonts.load('500 40px Fredoka'); await document.fonts.load('40px "Noto Color Emoji"');
  world = new World(scene, TL.seed || 1);
  if (STYLE === 'blox') applyBlox(scene, renderer, world, new Set());
  let i = 0;
  for (const id of TL.cast_ids) { const a = new Avatar(TL.cast[id], i++); scene.add(a.root); a.root.visible = false; cast[id] = a; }
  const r = rng(99 + (TL.seed || 0));
  const snowy = TL.beats.some(b => (b.bg || '').startsWith('snow'));
  for (let k = 0; k < 30; k++) {
    const a = new Avatar(randomSpec(r, snowy), 10 + k); a.root.scale.setScalar(.92 + r() * .1);
    a.home = { ang: r() * Math.PI * 2, rad: 9 + r() * 10, lane: -10 - r() * 14, speed: 2 + r() * 1.6, phase: r() * 40, x0: (r() - .5) * 30 };
    scene.add(a.root); npcs.push(a);
  }
  if (STYLE === 'blox') {
    const ru = rng(7 + (TL.seed || 0));
    for (const [id, a] of Object.entries(cast)) { plasticAvatar(a.root); if (a.kind === 'dog') { a.tagY = 3.6; continue; } a.tagY = a.kind === 'human' ? 6.15 : a.headHeight + 1.3; if (!TITLES()) continue; const tg = nameTag(TL.cast[id].name); tg.position.y = a.tagY; a.root.add(tg); }
    for (const a of npcs) { plasticAvatar(a.root); a.tagY = 6.15; if (TL.npc_tags === false) continue; const tg = nameTag(username(ru), '#e8f1ff'); tg.position.y = a.tagY; tg.material.opacity = .7; tg.scale.multiplyScalar(.8); a.root.add(tg); }
    // chat bubbles for every spoken character line
    for (const ln of TL.lines) {
      const a = cast[ln.who]; if (!a) continue;
      const txt = ln.words.map(w => w[0]).join(' ').replace(/[“”"]/g, '');
      bubbles.push({ ln, a, txt });
    }
  }
  director = new Director(TL, cast);
  if (TL.concept) { world.neon.visible = false; concept = new Concept(TL, scene, cast, npcs, world); renderer.toneMapping = THREE.NeutralToneMapping; }
  if (TL.concept) { // film quality: real 1080x1920 pixels plus post processing
    renderer.setPixelRatio(1.5); renderer.setSize(W, H, false); post = new Post(renderer, W * 1.5, H * 1.5);
    world.sun.shadow.mapSize.set(2048, 2048);
  }
  if (!TITLES()) for (const id of ['bar', 'barbg', 'card', 'part', 'who', 'bub', 'icons', 'stk', ...(TL.words ? [] : ['word'])]) $(id).style.display = 'none';
  director.live = live; director.concept = concept; director.npcs = npcs;
  insertSprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: emojiTexture('🍜') }));
  insertSprite.visible = false; scene.add(insertSprite); director.insertSprite = insertSprite;
  insertSprite.userData.nc = true;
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

let now = 0;
const actIn = (b, act, who) => { let q = null; for (const a of TL.acts || []) if (a.beat === b.index && a.act === act && a.t <= now && (who === undefined || a.who === who || a.who === 'all')) q = a; return q; };
function moodOf(b, id) {
  const ma = actIn(b, 'mood', id); if (ma) return ma.mood;
  const m = b.mood || {};
  if (typeof m === 'string') return m;
  return m[id] || m['*'] || 'neutral';
}

function enterBeat(b) {
  stage = world.applyEnv(b.bg, b).clone(); if (concept) world.neon.visible = false;
  renderer.toneMappingExposure = world.exposure || 1;
  { const E = world.env || ''; RIM.value.set(E === 'dusk' ? '#ff8a4a' : E === 'sunset' ? '#ffc08a' : '#cfe8ff').multiplyScalar(E === 'dusk' ? .5 : .34); }
  if (STYLE === 'blox') { const e = world.env || ''; scene.environmentIntensity = e === 'blackout' ? 0 : /night|party|gaming|firework|snow_night/.test(e) ? .04 : /vivid|sunset/.test(e) ? .22 : .12; }
  const on = b.on_screen || [];
  layout = {};
  const n = on.length, sp = n >= 5 ? 3.0 : 3.4;
  on.forEach((id, i) => {
    const x = (i - (n - 1) / 2) * sp;
    const z = (id === b.focus ? 1.0 : 0) - Math.abs(x) * .12;
    layout[id] = new THREE.Vector3(stage.x + x, 0, stage.z + z);
    if (b.pos && b.pos[id]) layout[id].set(stage.x + b.pos[id][0], 0, stage.z + b.pos[id][1]);
  });
  for (const [id, a] of Object.entries(cast)) a.root.visible = !!layout[id];
  director.enterBeat(b, stage, layout);
}

function actionAt(t, scope) {
  let r = null;
  for (const x of TL.actions || []) if (t >= x.start && t < x.end && (!scope || x.scope === scope)) r = x;
  return r;
}

// where a character really stands at time t (blocks, side steps, jumps)
function basePos(id, t, b) {
  const p = layout[id].clone(); let walk = false, air = false, yaw = null;
  const low = (b.low || []).includes(id);
  if (b.high && !low) p.y = concept ? concept.height(id) : 0;
  if (low && concept && concept.type === 'lava') p.y = Math.sin(t * 2.4 + p.x) * .05;
  for (const a of TL.acts || []) if (a.act === 'step' && a.beat === b.index && a.who === id && a.t <= t) { const u = Math.min(1, (t - a.t) / .55); p.x += a.dx * u; if (u < 1) { walk = true; yaw = a.dx > 0 ? Math.PI / 2 : -Math.PI / 2; } }
  const j = concept && actIn(b, 'jump', id);
  if (j) { const q = concept.jump(p, j, t, stage); if (q) { p.copy(q.p); air = q.air; if (!q.air) concept.burst(new THREE.Vector3(q.to.x, .8, q.to.z), q.since, '#ff5a1a', 60, 11, .34); } }
  return { p, walk, air, yaw };
}

// crowds directed by the script: "npc" per beat or line
function placeCrowd(t, b) {
  const a0 = actIn(b, 'npc'), mode = a0 ? a0.npc : b.npc;
  if (!mode || world.zone === 'room') { npcs.forEach(a => { a.root.visible = false; }); return; }
  const C = stage, high = !!b.high, nj = actIn(b, 'npcjump');
  const pop4 = concept && concept.type === 'balloon';
  npcs.forEach((a, k) => {
    const h = a.home, ring = Math.floor(k / 10), i = k % 10;
    a.root.visible = true;
    const st = { t, mood: 'neutral', hold: pop4 && concept.holding('npc' + k, t) };
    let pos, yaw;
    if (mode === 'queue') {
      const q = a.rank ?? k; if (q >= 15) { a.root.visible = false; return; }
      pos = new THREE.Vector3(C.x - 13 + q * 2.35 - (t * .5 % .3), 0, C.z - 2); yaw = -Math.PI / 2 + .35; st.mood = q < 4 ? 'happy_calm' : q > 9 ? 'shock' : 'neutral';
    } else if (mode === 'run') {
      const sp = 8 + (k % 5) * 1.3, span = 56, d = ((t * sp + h.phase * 3) % span) - span / 2, lane = (k % 6) * 3.1 - 12;
      const dir = k % 2 ? 1 : -1; pos = new THREE.Vector3(C.x + dir * d, 0, C.z + lane); yaw = dir * Math.PI / 2; st.action = 'panic';
    } else {
      const ang = Math.PI + (i / 9 - .5) * (high ? 2.7 : 2.35 + ring * .3) + (high ? ring * .13 : (h.phase % 1) * .08), R = high ? 11.5 + ring * 5.2 : 8.6 + ring * 4 + (h.phase % 1.4);
      pos = new THREE.Vector3(C.x + Math.sin(ang) * R, 0, C.z - 1 + Math.cos(ang) * R * .85);
      yaw = Math.atan2(C.x - pos.x, C.z + 7 - pos.z);
      if (mode === 'away') { yaw += Math.PI; }
      if (mode === 'laugh') st.action = 'laugh';
      if (mode === 'scared') { st.mood = 'shock'; }
      if (mode === 'panic' || mode === 'panic_still') st.action = 'flail';
      if (mode === 'cheer' || mode === 'soup_party') st.action = 'cheer';
      if (high) pos.y = concept.height(k);
    }
    if (nj) { const q = concept.jump(pos, { t: nj.t + (h.phase % 1) * 1.3 + ring * .15, to: [pos.x * .72 + C.x * .28 - C.x, (pos.z - C.z) * .72 + 1.5] }, t, stage); if (q) { pos = q.p; if (!q.air) concept.burst(new THREE.Vector3(q.to.x, .8, q.to.z), q.since, '#ff4a22', 12, 8, .3); st.action = 'cheer'; } }
    const pp = concept && concept.last && (TL.acts || []).find(x => x.act === 'pop' && x.who === 'npc' + k);
    if (pp && t > pp.t && t < pp.t + 8) { st.mood = 'sad'; st.action = null; }
    if (concept && concept.type === 'balloon' && actIn(b, 'release', 'all')) { st.action = 'cheer'; }
    a.spoon.visible = !!actIn(b, 'spoon', 'npc' + k); if (a.spoon.visible) st.spoon = true;
    a.root.position.copy(pos); a.root.rotation.y = yaw; a.animate(st); if (nj || high) a.root.position.y = pos.y;
    if (high) spots.push({ x: nj ? C.x + Math.sin(Math.PI + (i / 9 - .5) * 2.7 + ring * .13) * (11.5 + ring * 5.2) : pos.x, z: nj ? C.z - 1 + Math.cos(Math.PI + (i / 9 - .5) * 2.7 + ring * .13) * (11.5 + ring * 5.2) * .85 : pos.z, h: concept.height(k), w: 2.7 });
  });
}

function placeNPCs(t, b) {
  if (TL.concept) return placeCrowd(t, b);
  const zone = (BG[b.bg] || {}).zone;
  const env = world.env;
  const happy = b.energy === 'happy';
  const act = happy ? { action: 'cheer' } : (zone === 'room' ? null : actionAt(t, 'all'));
  const A = act ? act.action : null;
  const N = npcs.length;
  npcs.forEach((a, k) => {
    const h = a.home;
    const crowdAll = !!A;
    if (zone === 'room' && !A) { a.root.visible = false; return; }
    if (!crowdAll && k >= 14) { a.root.visible = false; return; }
    a.root.visible = true;
    let pos, yaw = 0, st = { t, mood: 'neutral' };
    const C = zone === 'room' ? stage.clone().add(new THREE.Vector3(0, 0, -6)) : stage;
    if (A === 'queue') { // a long line snaking away from the hero
      const d = 4 + k * 1.9, x = C.x + 3 + d * .55, z = C.z - 3 - Math.sin(d * .18) * 4 - d * .25;
      pos = new THREE.Vector3(x + Math.sin(t * 2 + k) * .05, 0, z); yaw = -Math.PI / 2 - .4; st.action = 'wait';
    } else if (A === 'run' || A === 'panic') {
      const ang = h.ang, sp = 5 + (k % 4), span = 60, d = ((t * sp + h.phase * 3) % span) - span / 2;
      pos = new THREE.Vector3(C.x + Math.cos(ang) * d, 0, C.z - 6 + Math.sin(ang) * d * .6);
      yaw = Math.atan2(Math.cos(ang), Math.sin(ang) * .6); st.action = A;
    } else if (A === 'sleep') {
      pos = new THREE.Vector3(C.x + ((k % 8) - 3.5) * 3.2, 0, C.z - 4 - Math.floor(k / 8) * 4.2); yaw = 0; st.action = 'sleep';
    } else if (A === 'pedal' && world.bikes.visible) {
      const bk = world.bikes.children[k % world.bikes.children.length];
      if (k < world.bikes.children.length) { pos = bk.position.clone().add(new THREE.Vector3(0, .9, -.2)); yaw = 0; st.action = 'pedal'; }
      else { pos = new THREE.Vector3(C.x + ((k % 10) - 4.5) * 3, 0, C.z - 22 - Math.floor(k / 10) * 3); yaw = 0; st.action = 'cheer'; }
    } else if (A) { // dance, cheer, game, eat, knit, wait, hungry, shiver, walk, pedal (in place)
      const ring = Math.floor(k / 10), i = k % 10;
      const ang = Math.PI + (i / 9 - .5) * (2.2 + ring * .4);
      const R = 9 + ring * 4.5;
      pos = new THREE.Vector3(C.x + Math.sin(ang) * R, 0, C.z - 2 + Math.cos(ang) * R * .8);
      yaw = Math.atan2(C.x - pos.x, C.z + 10 - pos.z);
      st.action = A === 'dance' ? null : A; st.dance = A === 'dance'; if (A === 'walk') { st.walk = true; }
      if (A === 'cheer') st.mood = 'happy';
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
      if (zone === 'station') { pos = new THREE.Vector3(stage.x + h.x0, 0, stage.z + h.lane * .6); yaw = Math.PI; st.walk = false; }
    }
    a.root.position.copy(pos); a.root.rotation.y = yaw;
    a.animate(st);
  });
}

// ---- lights that follow the script ("the grid goes down", "the lights flicker back on")
let envDefaults = null;
function applyLights(t, b) {
  const ev = (TL.lights || []).filter(e => e.t >= b.start && e.t < b.end);
  if (!ev.length) return;
  let state = ev[0].state === 'off' ? 'on' : 'off', since = -9;
  for (const e of ev) if (t >= e.t) { state = e.state; since = t - e.t; }
  let on = state === 'on';
  if (on && since >= 0 && since < .8) on = Math.sin(since * 47) > -.2 && Math.sin(since * 23) > -.5; // flicker
  world.bldMat.emissiveIntensity = on ? 1.1 : 0;
  world.bldMat.emissive.set(on ? '#ffd27a' : '#000000');
  world.pools.visible = on; world.lampHeadMat.color.set(on ? '#fff0c0' : '#555a66');
  world.transMat.emissiveIntensity = on ? .8 : 0;
  renderer.toneMappingExposure = (world.exposure || 1) * (on ? 1.05 : .85);
  if (STYLE === 'blox') scene.environmentIntensity = on ? .04 : 0;
}

// ---- game-style chat bubble over the speaker (screen space, always readable, never under the title card)
function chat(t) {
  const el = $('bub');
  const x = bubbles.find(x => t >= x.ln.start - .1 && t < x.ln.end + .5);
  const sh = director.curShot;
  if (!x || (sh && sh.type === 'insert')) { el.style.opacity = 0; return; }
  const a = t - x.ln.start + .1;
  _v.copy(x.a.root.position); _v.y += (x.a.tagY || 6) + .2; _v.project(camera);
  let px = (_v.x * .5 + .5) * W, py = (-_v.y * .5 + .5) * H;
  const onScreen = x.a.root.visible && _v.z < 1 && px > 0 && px < W && py < H;
  if (!onScreen) { px = W / 2; py = 520; }
  if (el.dataset.t !== x.txt) { el.textContent = x.txt; el.dataset.t = x.txt; }
  py = Math.max(275 + el.offsetHeight, Math.min(700, py)); { const hw = el.offsetWidth / 2 + 22; px = Math.max(hw, Math.min(W - hw, px)); }
  if (el.dataset.t !== x.txt) { el.textContent = x.txt; el.dataset.t = x.txt; }
  const k = a < .16 ? .5 + .5 * Math.sin(Math.min(1, a / .16) * Math.PI / 2) * 1.06 : 1;
  el.style.left = px + 'px'; el.style.top = py + 'px';
  el.style.transform = `translate(-50%, -100%) scale(${k})`; el.style.opacity = 1;
}

// ---- word-synced stickers
function stickers(t) {
  const el = $('stk');
  let html = '';
  (TL.stickers || []).forEach((s, i) => {
    const a = t - s.t;
    if (a < 0 || a > 1.15) return;
    const pop = a < .12 ? 1.35 * (a / .12) : 1 + .35 * Math.exp(-(a - .12) * 14) * Math.cos((a - .12) * 30);
    const fade = a > .95 ? 1 - (a - .95) / .2 : 1;
    const x = i % 2 ? 76 : 24, rot = (i % 2 ? 1 : -1) * (8 + 4 * Math.sin(i));
    html += `<span style="left:${x}%;transform:translate(-50%,-50%) scale(${Math.max(0, pop)}) rotate(${rot}deg);opacity:${fade}">${s.emoji}</span>`;
  });
  el.innerHTML = html;
}

function placeCast(t, b, f) {
  const bt = t - b.start;
  const shotFacing = director.facing || {};
  spots.length = 0;
  for (const [id, a] of Object.entries(cast)) {
    if (!layout[id]) continue;
    const bp = basePos(id, t, b), p = bp.p;
    live[id] = p.clone();
    if (b.high && !(b.low || []).includes(id)) spots.push({ x: layout[id].x, z: layout[id].z, h: concept.height(id), w: 3 });
    let yaw = shotFacing[id] ?? 0, walk = bp.walk;
    if (bp.yaw !== null) yaw = bp.yaw;
    if ((b.enter || []).includes(id) && bt < (concept ? .8 : 1.4)) {
      const u = Math.min(1, bt / (concept ? .8 : 1.4)), side = p.x >= stage.x ? 1 : -1;
      p.x += side * 14 * (1 - u); yaw = side > 0 ? -Math.PI / 2 : Math.PI / 2; walk = u < 1;
    }
    const wf = director.walkOffset(id, t);
    if (wf) { p.add(wf.offset); yaw = wf.yaw; walk = true; }
    a.root.position.copy(p); a.root.rotation.y = yaw;
    const mouth = (TL.mouth[id] || [])[f] || 0;
    const honk = (TL.honks || []).some(h => t >= h && t < h + .6);
    const ca = actionAt(t, 'cast') || actionAt(t, 'all');
    let cact = ca ? ca.action : null;
    if (ca && ca.scope === 'all' && !['dance', 'cheer', 'pedal', 'game', 'knit', 'eat'].includes(cact)) cact = null;
    if (moodOf(b, id) === 'sad' && cact === 'dance') cact = null; // "...except me"
    if (cact === 'queue' || cact === 'wait' && mouth > .05) cact = null;
    const st = { t, mouth, mood: moodOf(b, id), walk, action: cact, honk: a.kind === 'goose' && honk, dance: world.env === 'party' && b.energy === 'high' && mouth < .05 && moodOf(b, id) === 'neutral' };
    if (concept) {
      if (concept.type === 'balloon') { st.hold = concept.holding(id, t); const rl = concept.last('release', id, t); st.open = !!rl && rl.beat === b.index; st.openT = rl ? t - rl.t + (rl.who === 'all' ? .9 : 0) : 0; st.lookUp = st.open && t - rl.t > .5; }
      st.eyes = (actIn(b, 'eyes', id) || {}).state;
      if (bp.air) st.action = 'flail';
      if (actIn(b, 'drink', id)) st.action = 'drink';
      const ta = actIn(b, 'taste', id); if (ta && t - ta.t < 3 && !actIn(b, 'soup')) st.action = 'taste';
      if (a.spoon) { a.spoon.visible = !!actIn(b, 'spoon', id) || (b.energy === 'happy' && concept.type === 'lava' && !bp.air && (b.low || []).includes(id)); st.spoon = a.spoon.visible && !bp.air; }
      if (a.kind === 'dog' && b.energy === 'happy') st.mood = 'happy';
      if (a.kind === 'dog' && !st.action && TL.part === 2) st.action = 'drink';
    }
    a.animate(st);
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
  if (TL.part) {
    const pt = $('part'), end = TL.total - t;
    if (t < 2.1 && !b.label) { pt.textContent = `PART ${TL.part}`; pt.className = ''; pt.style.opacity = 1; pt.style.transform = `translate(-50%, ${-200 * (1 - ease(t / .25)) - 200 * ease((t - 1.8) / .3)}px)`; }
    else if (TL.part < TL.parts && end < 1.35) { const k = ease((1.35 - end) / .22); pt.textContent = `PART ${TL.part + 1}  ➜`; pt.className = 'big'; pt.style.opacity = 1; pt.style.transform = `translate(-50%, 0) scale(${k * (1 + .04 * Math.sin(t * 12))})`; }
    else pt.style.opacity = 0;
  }
  const icons = (TL.stickers && TL.stickers.length) ? [] : (b.icons || []);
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
    el.textContent = TL.concept ? txt : txt.toLowerCase();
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
  cv.style.filter = (blur > .2 ? `blur(${blur}px) ` : '') + ((b.label || '').includes('YEARS AGO') ? 'sepia(.7) contrast(1.05)' : '') || 'none';
  $('flash').style.opacity = b.index > 0 && bt < .05 ? .25 * (1 - bt / .05) : 0;
}

window.renderFrame = (f) => {
  const t = f / TL.fps;
  const b = beatAt(t); now = t;
  if (b.index !== curBeat) { curBeat = b.index; enterBeat(b); }
  if (concept) concept.begin();
  for (const id of Object.keys(live)) delete live[id];
  for (const id of Object.keys(layout)) live[id] = basePos(id, t, b).p.clone();
  if (concept) concept.begin();
  director.update(t, b);
  placeCast(t, b, f);
  placeNPCs(t, b);
  applyLights(t, b);
  if (concept) { concept.setClock((actIn(b, 'clock') || {}).time || b.clock || (concept.type === 'lava' ? [9, 0] : [10, 10])); scene.updateMatrixWorld(); if (concept.type === 'balloon') concept.updateBalloons(t, b); else concept.updateLava(t, b, stage, spots); concept.end(); }
  const cam = director.camera(t, b);
  // keep the camera out of buildings/props: pull it in front of the first obstacle
  const blocked = () => { const d = cam.pos.clone().sub(cam.look), l = d.length(); if (l < .5) return null; d.normalize(); ray.set(cam.look, d); ray.far = l; const h = ray.intersectObjects(solids, false)[0]; return h ? { h, d } : null; };
  let bl = blocked();
  // far shots: rise above the obstacle; close shots: step in front of it
  for (let k = 0; bl && k < 8 && cam.pos.distanceTo(cam.look) > 22; k++) { cam.pos.y += 6; bl = blocked(); }
  if (bl) cam.pos.copy(cam.look).addScaledVector(bl.d, Math.max(1.2, bl.h.distance - .8));
  if (concept && concept.level !== undefined) cam.pos.y = Math.max(cam.pos.y, concept.level + .7);
  camera.position.copy(cam.pos); camera.fov = cam.fov; camera.updateProjectionMatrix();
  camera.lookAt(cam.look);
  if (cam.roll) camera.rotateZ(cam.roll);
  // insert shot prop
  const sh = director.curShot;
  if (sh && sh.type === 'insert') {
    if (insertSprite.userData.e !== sh.emoji) { insertSprite.material.map = emojiTexture(sh.emoji); insertSprite.material.needsUpdate = true; insertSprite.userData.e = sh.emoji; }
  }
  // name tags: hide when the camera is right in someone's face or the tag would touch the title card
  scene.updateMatrixWorld();
  for (const a of [...Object.values(cast), ...npcs]) { const tg = a.root.children.find(c => c.isSprite && c.renderOrder === 10); if (!tg) continue; _v.setFromMatrixPosition(tg.matrixWorld); _v.project(camera); tg.visible = camera.position.distanceTo(a.root.position) > 9 && (-_v.y * .5 + .5) * H > 290; }
  world.update(t, stage, camera.position, cam.look);
  if (post) {
    const B = { closeup: 12, medium: 8.5, low: 7, hero: 6, two: 7.5, ots: 9, hand: 12, balloon: 9, chain: 11, behind: 6, npc: 9, npcsad: 12, walk: 9, soup: 12, clock: 3, jump: 4, topdown: 5, up: 4, queue: 5, queue_back: 5, pot: 5, wide: 4 };
    const E = world.env || '', night = /dusk|night|interior/.test(E);
    post.render(scene, camera, { focus: Math.max(2, cam.pos.distanceTo(cam.look) - .5), blur: B[sh && sh.type] || 0, glow: night ? .36 : .16, thr: night ? 1.0 : 1.5 });
  } else renderer.render(scene, camera);
  overlay(t, b);
  stickers(t);
  if (TITLES()) chat(t);
  return true;
};

setup();
