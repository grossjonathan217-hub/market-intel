// Town "concepts": the absurd rule of a town made visible, driven by timed stage directions (TL.acts).
//   balloon : everybody holds a balloon (size = importance). acts: pop, release, return, free, drop, wobble
//   lava    : lava (or soup) covers the ground, everybody stands on blocks. acts: lava, soup, jump, npcjump, boil
// Everything is a pure function of time, so parallel render workers agree on every frame.
import * as THREE from 'three';
import { rng } from './world.js';
import { addStuds, addRim } from './blox.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const V = (x, y, z) => new THREE.Vector3(x, y, z);
const cl = x => Math.max(0, Math.min(1, x));
const smooth = x => { x = cl(x); return x * x * (3 - 2 * x); };
const UP = V(0, 1, 0);

export class Concept {
  constructor(TL, scene, cast, npcs, world) {
    Object.assign(this, { TL, scene, cast, npcs, world, type: TL.concept });
    this.acts = TL.acts || [];
    const r = this.r = rng(5 + (TL.seed || 0));
    this.g = new THREE.Group(); scene.add(this.g);
    if (this.type === 'balloon') this.buildBalloons(r);
    if (this.type === 'lava') this.buildLava(r);
    this.buildTownHall(); this.buildDecor();
    this.buildChunks();
    this.g.traverse(o => { o.userData.nc = true; });
  }

  last(act, who, t) { let q = null; for (const a of this.acts) if (a.t <= t && a.act === act && (who === undefined || a.who === who || (a.who === 'all' && who !== null))) q = a; return q; }
  first(act, who) { return this.acts.find(a => a.act === act && (a.who === who || a.who === 'all')); }

  // flowers, trees and bunting; one merged mesh, so it costs almost nothing
  buildDecor() {
    const lava = this.type === 'lava', geos = [], r = rng(21), C = ['#ff3b4e', '#ffc61a', '#1f8fff', '#ff5fa2', '#ffffff', '#8f4dff', '#19c55f'];
    const put = (g, c, x, y, z, ry = 0, rz = 0) => { g = g.toNonIndexed(); if (rz) g.rotateZ(rz); if (ry) g.rotateY(ry); g.translate(x, y, z); const n = g.attributes.position.count, k = new THREE.Color(c), a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set([k.r, k.g, k.b], i * 3); g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); geos.push(g); };
    const B = (w, h, d, c, x, y, z, ry, rz) => put(new THREE.BoxGeometry(w, h, d), c, x, y, z, ry, rz);
    B(7.4, .5, 2.6, '#f3ead9', 0, .25, -26.2); B(6.2, 1.0, 1.6, '#fff8ea', 0, .5, -26.7);
    if (!lava) for (const s of [-1, 1]) {
      B(8.6, 1.3, 1.7, '#2f9e44', s * 8.6, .75, -26.4); B(9, .5, 2.1, '#c98b5a', s * 8.6, .25, -26.4);
      for (let i = 0; i < 16; i++) B(.34, .34, .34, C[i % 5], s * 8.6 + (r() - .5) * 8, 1.5 + r() * .12, -26.4 + (r() - .5) * 1.4, r());
    }
    const tree = (x, z, k = 1) => { B(2.6 * k, 1.1, 2.6 * k, '#e8e1d3', x, .55, z); B(.7, 2.6 * k, .7, '#8a5a34', x, 1.9 * k, z); [[3.4, 1.7, 3.9], [2.8, 1.5, 5.3], [1.7, 1.2, 6.5]].forEach(([w, h, y], i) => B(w * k, h * k, w * k, ['#2f9e44', '#37b34f', '#49c763'][i], x, y * k, z, i * .4)); };
    for (const [x, z, k] of [[-16.5, -24, 1.1], [16.5, -24, 1.1], [-23, -14, 1.25], [23, -13, 1.2], [-24.5, -2, 1.1], [24.5, 1, 1.15]]) tree(x, z, k);
    // bunting from the town hall to the sides of the plaza
    for (const s of [-1, 1]) for (const [ex, ey, ez] of [[24, 10.5, -8], [20, 9.5, -20]]) {
      B(.28, ey, .28, '#f3ead9', s * ex, ey / 2, ez);
      const a = V(s * 12.5, 14.2, -27), b = V(s * ex, ey, ez), n = 12;
      for (let i = 1; i < n; i++) { const u = i / n, p = a.clone().lerp(b, u); p.y -= Math.sin(u * Math.PI) * 2.0; const g = new THREE.ConeGeometry(.55, 1.05, 3, 1); g.scale(1, 1, .12); g.rotateZ(Math.PI); put(g, C[i % C.length], p.x, p.y - .5, p.z, Math.atan2(-(b.z - a.z), b.x - a.x)); }
      for (let i = 0; i < n; i++) { const u = i / n, w = (i + 1) / n, p = a.clone().lerp(b, u), q = a.clone().lerp(b, w); p.y -= Math.sin(u * Math.PI) * 2; q.y -= Math.sin(w * Math.PI) * 2; const g = new THREE.CylinderGeometry(.035, .035, p.distanceTo(q), 4); g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(UP, q.clone().sub(p).normalize())); put(g, '#ffffff', (p.x + q.x) / 2, (p.y + q.y) / 2, (p.z + q.z) / 2); }
    }
    const m = new THREE.Mesh(mergeGeometries(geos), new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .5, side: THREE.DoubleSide })); m.castShadow = m.receiveShadow = true; this.g.add(m);
    if (lava) { this.beacon = new THREE.Mesh(new THREE.SphereGeometry(1.1, 20, 12, 0, 6.3, 0, 1.7), new THREE.MeshStandardMaterial({ color: '#ff2030', emissive: '#ff2030', emissiveIntensity: 1 })); this.beacon.position.set(8, 15.3, -29); this.g.add(this.beacon); }
  }

  setClock([h, m]) { this.hands[0].rotation.z = -((h % 12) + m / 60) * Math.PI / 6; this.hands[1].rotation.z = -m * Math.PI / 30; }

  // friendly landmark behind the plaza
  buildTownHall() {
    const M = (c, e) => new THREE.MeshStandardMaterial({ color: c, roughness: .5, emissive: e || '#000', emissiveIntensity: e ? .9 : 0 });
    const lava = this.type === 'lava', wall = M(lava ? '#ff7a4d' : '#ff9ec4'), trim = M('#ffffff'), win = M('#8fd8ff', lava ? '#ffb84a' : '#000');
    const B = (w, h, d, m, x, y, z) => { const q = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); q.position.set(x, y, z); q.castShadow = q.receiveShadow = true; this.g.add(q); };
    B(26.6, 14.6, 12.6, wall, 0, 7.3, -34); B(27.6, .9, 13.6, trim, 0, 14.8, -34); B(28, .8, 14, trim, 0, .4, -34);
    for (const x of [-12, -6, 6, 12]) B(1.2, 13, 1.2, trim, x, 7.4, -27.4);
    for (const x of [-9, 9]) for (const y of [4.6, 10]) { B(3.4, 3.4, .3, trim, x, y, -27.6); B(2.8, 2.8, .36, win, x, y, -27.55); }
    B(5.4, 7.4, .4, trim, 0, 3.7, -27.6); B(4.4, 6.6, .5, M(lava ? '#2a62d8' : '#19a05f'), 0, 3.3, -27.5);
    B(9, 8, 9, wall, 0, 19, -35); B(9.8, .8, 9.8, trim, 0, 23, -35);
    const roof = new THREE.Mesh(new THREE.ConeGeometry(7, 7, 4), M('#ffd23f')); roof.rotation.y = Math.PI / 4; roof.position.set(0, 26.8, -35); roof.castShadow = true; this.g.add(roof);
    const clock = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 2.6, .4, 28), M('#ffffff', lava ? '#fff0c0' : '#000')); clock.rotation.x = Math.PI / 2; clock.position.set(0, 19, -30.4); this.g.add(clock);
    // nine o'clock in lava town, ten past ten in balloon town
    const hand = (len, w, z) => { const g = new THREE.BoxGeometry(w, len, .14); g.translate(0, len * .42, 0); const q = new THREE.Mesh(g, M('#16181d')); q.position.set(0, 19, z); this.g.add(q); return q; };
    this.hands = [hand(1.5, .42, -30.12), hand(2.2, .26, -29.98)];
    if (lava) for (let i = 0; i < 12; i++) { const a = i * Math.PI / 6, q = new THREE.Mesh(new THREE.BoxGeometry(.14, i % 3 ? .3 : .55, .1), M('#16181d')); q.position.set(Math.sin(a) * 2.2, 19 + Math.cos(a) * 2.2, -30.14); q.rotation.z = -a; this.g.add(q); }
    this.setClock(lava ? [9, 0] : [10, 10]);
  }

  // ------------------------------------------------------------ balloons --
  makeBalloon(spec) {
    const g = new THREE.Group(), R = spec.size;
    const m = spec.gold ? new THREE.MeshStandardMaterial({ color: '#ffb800', metalness: .75, roughness: .22, envMap: this.scene.environment, envMapIntensity: 1.6, emissive: '#7a4a00', emissiveIntensity: .55 })
      : new THREE.MeshStandardMaterial({ color: spec.color, roughness: .16, metalness: 0, envMap: this.scene.environment, envMapIntensity: .55, emissive: spec.color, emissiveIntensity: .16 });
    const ball = new THREE.Mesh(new THREE.SphereGeometry(R, 40, 28), m); if (!spec.gold) addRim(m); ball.scale.y = 1.14; ball.castShadow = true; g.add(ball);
    const knot = new THREE.Mesh(new THREE.ConeGeometry(R * .16, R * .24, 8), m); knot.position.y = -R * 1.2; knot.userData.knot = true; g.add(knot);
    if (spec.gold) for (const [x, y] of [[-.2, .42], [.2, .42], [0, .08]]) { const h = new THREE.Mesh(new THREE.SphereGeometry(R * .11, 12, 8), new THREE.MeshBasicMaterial({ color: '#14100a' })); h.position.set(x * R, y * R * 1.14, R * Math.sqrt(1 - x * x - y * y) * .97); h.userData.hole = true; h.visible = false; g.add(h); }
    const shine = new THREE.Mesh(new THREE.SphereGeometry(R * .2, 24, 16), new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: .75 }));
    shine.scale.set(1, 1.5, .4); shine.position.set(-R * .42, R * .52, R * .72); shine.rotation.z = .6; g.add(shine);
    return g;
  }

  buildBalloons(r) {
    const COL = ['#ff3b4e', '#1f8fff', '#19c55f', '#ffc61a', '#8f4dff', '#ff7a1a', '#ff5fa2', '#00c2b2'];
    this.bal = [];
    const lineM = new THREE.MeshBasicMaterial({ color: '#ffffff' });
    const add = (a, id, spec) => {
      const mesh = this.makeBalloon(spec); this.g.add(mesh);
      const line = new THREE.Mesh(new THREE.CylinderGeometry(.035, .035, 1, 5), lineM); this.g.add(line);
      const links = [];
      if (spec.chain) { line.visible = false; const cm = new THREE.MeshStandardMaterial({ color: '#d9dee8', roughness: .35 }); for (let i = 0; i < 11; i++) { const q = new THREE.Mesh(new THREE.TorusGeometry(.17, .06, 6, 12), cm); q.scale.y = 1.35; q.rotation.y = i % 2 ? Math.PI / 2 : 0; this.g.add(q); links.push(q); } }
      const e = { a, id, spec, mesh, line, links, h: r(), pos: V(0, 0, 0) }; a.bal = e; this.bal.push(e);
    };
    for (const [id, a] of Object.entries(this.cast)) if (this.TL.cast[id].balloon) add(a, id, this.TL.cast[id].balloon);
    this.npcs.forEach((a, k) => add(a, 'npc' + k, { size: .55 + r() * r() * 1.0, color: COL[Math.floor(r() * COL.length)] }));
    const rank = this.npcs.map((a, k) => k).sort((x, y) => this.npcs[y].bal.spec.size - this.npcs[x].bal.spec.size);
    rank.forEach((k, i) => { this.npcs[k].rank = i; });
  }

  holding(id, t) { // does this character still hold a string?
    const e = this.bal && this.bal.find(b => b.id === id);
    if (!e || e.spec.popped) return false;
    return !['pop', 'release', 'free', 'drop'].some(k => this.last(k, id, t));
  }

  updateBalloons(t, b) {
    for (const e of this.bal) {
      const { a, id, mesh, line, links, spec } = e, R = spec.size;
      const hide = () => { mesh.visible = line.visible = false; links.forEach(l => { l.visible = false; }); };
      if (!a.root.visible || spec.popped) { hide(); continue; }
      const hand = a.hand.getWorldPosition(V(0, 0, 0)), base = a.root.position;
      const sway = V(Math.sin(t * 1.1 + e.h * 9) * .28, Math.sin(t * 1.7 + e.h * 5) * .12, Math.cos(t * .9 + e.h * 7) * .22);
      const len = 2.35 + R * 1.15 + e.h * .5;
      const held = hand.clone().add(V(.35 + R * .25, len, -.15)).add(sway);
      const hover = V(base.x + .3, base.y + 7.6 + R + (e.h * 1.2), base.z - .3).add(sway.multiplyScalar(1.4));
      const pop = this.last('pop', id, t), rel = this.last('release', id, t), ret = this.last('return', id, t), free = this.last('free', id, t), drop = this.last('drop', id, t);
      let pos = held, tied = true;
      if (pop) {
        const d = t - pop.t; e.pos.copy(held);
        if (d < .05) { mesh.visible = true; mesh.scale.setScalar(1.35); mesh.position.copy(held); } else mesh.visible = false;
        line.visible = false; links.forEach(l => { l.visible = false; });
        this.burst(held, d, spec.color, 26, 9);
        continue;
      }
      if (drop) {
        if (drop.beat !== b.index) { hide(); continue; }
        const d = t - drop.t, h0 = held.y, fall = Math.sqrt(2 * (h0 - R) / 34);
        let y = h0 - 17 * d * d; if (d > fall) { const k = d - fall; y = R + Math.max(0, 3.4 * k - 17 * k * k); }
        pos = V(held.x - 3.1 * cl(d / fall), y, held.z + 3.0 * cl(d / fall)); tied = false; mesh.children[0].scale.y = 1; mesh.children.forEach(c => { if (c.userData.hole) c.visible = true; if (c.userData.knot) c.visible = false; });
        this.burst(V(pos.x, .2, pos.z), d - fall, '#d9cdb0', 18, 6);
      } else if (free) { pos = hover; tied = false; }
      else if (rel) {
        tied = false; const all = rel.who === 'all', d = t - rel.t - (all ? e.h * 1.1 : 0);
        if (d < 0) { tied = true; } else if (all) {
          const top = hover.clone().add(V(0, 1.5 + e.h * 5, 0)); pos = held.clone().lerp(top, smooth(d / 2.6)); pos.x += Math.sin(d * 2 + e.h * 9) * .5;
        } else {
          const up = Math.min(9.5, .8 * d + 1.6 * d * d); pos = held.clone().add(V(Math.sin(d * 1.8) * .7, up, 0));
          if (ret) pos.lerp(hover, smooth((t - ret.t) / 1.9));
        }
      }
      const wob = this.last('wobble', id, t); if (wob && t - wob.t < .7) pos.x += Math.sin((t - wob.t) * 55) * .16 * (1 - (t - wob.t) / .7);
      mesh.visible = true; mesh.scale.setScalar(1); mesh.position.copy(pos); mesh.rotation.z = Math.sin(t * 1.3 + e.h * 6) * .07; e.pos.copy(pos);
      const bot = pos.clone().add(V(0, -R * 1.25, 0));
      const end = tied ? hand : bot.clone().add(V(Math.sin(t * 2 + e.h * 5) * .35, -2.1, .1));
      if (spec.chain) { links.forEach((l, i) => { l.visible = tied; l.position.copy(hand).lerp(bot, (i + .5) / links.length); }); line.visible = false; }
      else {
        line.visible = !drop; const dv = bot.clone().sub(end), L = dv.length();
        line.position.copy(end).addScaledVector(dv, .5); line.scale.set(1, L, 1); line.quaternion.setFromUnitVectors(UP, dv.normalize());
      }
    }
  }

  // ---------------------------------------------------------------- lava --
  buildLava() {
    this.lavaMat = new THREE.ShaderMaterial({
      uniforms: { t: { value: 0 }, soup: { value: 0 }, fogC: { value: new THREE.Color('#5a2360') } },
      vertexShader: 'varying vec3 w; void main(){ vec4 q = modelMatrix*vec4(position,1.); w = q.xyz; gl_Position = projectionMatrix*viewMatrix*q; }',
      fragmentShader: `varying vec3 w; uniform float t, soup; uniform vec3 fogC;
        float h(vec2 p){ return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5); }
        float n(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f); return mix(mix(h(i), h(i+vec2(1,0)), f.x), mix(h(i+vec2(0,1)), h(i+vec2(1,1)), f.x), f.y); }
        void main(){
          vec2 p = w.xz + (vec2(n(w.xz * .35 + t * .15), n(w.xz * .35 - t * .13)) - .5) * 2.2;
          // crust plates: distance to the nearest cell border
          vec2 g = p * .17 + t * .03, ip = floor(g), fp = fract(g); float d1 = 9., d2 = 9.;
          for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 o = vec2(x, y), k = o + vec2(h(ip + o), h(ip + o + 7.3)) * .8 + .1 - fp; float d0 = dot(k, k); if (d0 < d1) { d2 = d1; d1 = d0; } else if (d0 < d2) d2 = d0; }
          float edge = sqrt(d2) - sqrt(d1), fl = n(p * .5 - t * .25) * .6 + n(p * 1.3 + t * .3) * .4;
          float crust = smoothstep(.16, .42, edge + (fl - .5) * .35);
          vec3 hot = mix(vec3(.95, .13, .008), vec3(1.25, .50, .04), smoothstep(.35, .75, fl)); hot = mix(hot, vec3(1.7, 1.05, .28), smoothstep(.10, .0, edge) * .7);
          vec3 rock = mix(vec3(.23, .030, .014), vec3(.42, .055, .016), n(p * 1.9)) + vec3(.55, .07, .0) * smoothstep(.5, .16, edge) * .6;
          vec3 lava = mix(hot, rock, crust * .92) * (1.04 + .08 * sin(t * 2.));
          vec2 qs = w.xz * .12 + vec2(n(w.xz * .15 + t * .1), n(w.xz * .15 - t * .08)) * 1.4;
          float s = n(qs * 2.);
          vec3 tomato = mix(vec3(.66, .045, .012), vec3(.93, .15, .035), smoothstep(.25, .75, s));
          float cream = smoothstep(.012, .0, abs(n(qs * 1.5 + 9.) - .5) - .018) * smoothstep(.45, .7, n(w.xz * .06 + 3.));
          tomato = mix(tomato, vec3(1., .62, .38), cream * .5);
          // soft moving light on the wet surface
          vec2 e = vec2(.12, 0.); float hh = n(w.xz * .8 + t * .5); vec3 nn = normalize(vec3(hh - n((w.xz + e.xy) * .8 + t * .5), .32, hh - n((w.xz + e.yx) * .8 + t * .5)));
          float spec = pow(max(0., dot(reflect(normalize(w - cameraPosition), nn), normalize(vec3(.3, .8, -.5)))), 40.);
          tomato += vec3(1., .8, .6) * spec * .5;
          vec3 c = mix(lava, tomato, soup);
          float d = length(w - cameraPosition);
          c = mix(c, fogC, smoothstep(90., 420., d) * .9);
          gl_FragColor = vec4(c, 1.);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`,
    });
    this.lava = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), this.lavaMat); this.lava.rotation.x = -Math.PI / 2; this.g.add(this.lava);
    const PC = ['#ffc61a', '#1f8fff', '#ff3b4e', '#19c55f', '#8f4dff', '#ff7a1a', '#ff5fa2', '#e8edf5'];
    const pm = new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: .4 }); addStuds(pm, .65);
    const geo = new RoundedBoxGeometry(1, 1, 1, 3, .045); geo.translate(0, .5, 0);
    this.pillars = new THREE.InstancedMesh(geo, pm, 48); this.pillars.castShadow = this.pillars.receiveShadow = true; this.pillars.frustumCulled = false; this.g.add(this.pillars);
    for (let i = 0; i < 48; i++) this.pillars.setColorAt(i, new THREE.Color(PC[(i * 5 + (i >> 3)) % PC.length]));
    // floating things: embers in lava, croutons + basil in soup
    const fm = new THREE.MeshStandardMaterial({ roughness: .7 });
    this.floats = new THREE.InstancedMesh(new RoundedBoxGeometry(1, 1, 1, 2, .14), fm, 90); this.floats.frustumCulled = false; this.floats.castShadow = true; this.g.add(this.floats);
    const rr = rng(77); this.fs = Array.from({ length: 90 }, (_, i) => ({ x: (rr() - .5) * 60, z: (rr() - .5) * 60, h: rr(), leaf: i % 5 === 0, s: .55 + rr() * .6 }));
    this.fs.forEach((f, i) => this.floats.setColorAt(i, new THREE.Color(f.leaf ? '#2fae4a' : ['#e9b45e', '#d99a3e', '#f2c878'][i % 3])));
  }

  lavaLevel(t, b) {
    let lv = b.lava ?? -1, src = -1;
    for (const a of this.acts) if (a.act === 'lava' && a.t <= t && a.beat <= b.index) {
      if (a.beat !== b.index) { if (b.lava === undefined && b.high) lv = a.level; continue; }
      const from = a.frm ?? lv; lv = from + (a.level - from) * smooth((t - a.t) / (a.dur || .8)); src = a.t;
    }
    if (src < 0 && b.lava === undefined) { // a rise is coming later in this beat: keep the ground dry until then
      const next = this.acts.find(a => a.act === 'lava' && a.beat === b.index); if (next) lv = next.frm ?? -1;
      else if (!b.high) lv = -1;
    } else if (src < 0) { const next = this.acts.find(a => a.act === 'lava' && a.beat === b.index); if (next && next.frm !== undefined) lv = next.frm; }
    return lv;
  }

  height(id, k = 0) { // how tall the block under a character is
    let h = 0; for (const c of String(id)) h = (h * 31 + c.charCodeAt(0)) % 97;
    return typeof id === 'number' ? 2.7 + ((id * 37) % 23) / 10 : 3.3 + (h % 5) * .08 + k;
  }

  updateLava(t, b, stage, spots) {
    const lv = this.level = this.lavaLevel(t, b), on = lv > -.5 && this.world.zone !== 'room';
    const sp = this.last('soup', undefined, t), soup = b.soup ? 1 : sp && sp.beat === b.index ? cl((t - sp.t) / .25) : 0;
    if (this.beacon) this.beacon.material.emissiveIntensity = b.npc === 'run' || (b.clock && b.clock[0] === 8) ? .6 + 3 * Math.max(0, Math.sin(t * 9)) : .8;
    this.lava.visible = on; this.lava.position.set(stage.x, lv, stage.z);
    this.lavaMat.uniforms.t.value = t; this.lavaMat.uniforms.soup.value = soup; this.lavaMat.uniforms.fogC.value.copy(this.scene.fog.color);
    if (on) { this.world.hemi.groundColor.set(soup > .5 ? '#ff6a4a' : '#ff8a3a'); this.world.hemi.intensity = 1.5 + .5 * cl(lv + .5); }
    const M = new THREE.Matrix4();
    let n = 0;
    if (b.high) for (const s of spots) { if (n >= 48) break; M.compose(V(s.x, -.2, s.z), new THREE.Quaternion(), V(s.w, s.h + .2, s.w)); this.pillars.setMatrixAt(n++, M); }
    this.pillars.count = n; this.pillars.instanceMatrix.needsUpdate = true; this.pillars.visible = n > 0;
    this.floats.visible = on;
    if (on) {
      this.fs.forEach((f, i) => {
        const y = lv + (soup > .5 ? .05 : -.9) + Math.sin(t * 1.6 + f.h * 9) * .09, q = new THREE.Quaternion().setFromEuler(new THREE.Euler(Math.sin(t + f.h * 7) * .2, f.h * 6 + t * .1, Math.cos(t * .8 + f.h * 5) * .2));
        M.compose(V(stage.x + f.x, y, stage.z + f.z), q, f.leaf ? V(1.3 * f.s, .1, .7 * f.s) : V(f.s, f.s, f.s)); this.floats.setMatrixAt(i, M);
      });
      this.floats.instanceMatrix.needsUpdate = true;
    }
    // the pot in the factory
    if (this.world.potSoup) {
      const bo = this.last('boil', undefined, t), k = bo && bo.beat === b.index ? cl((t - bo.t) / 2.2) : 0;
      this.world.potSoup.position.y = 7.9 + .4 * cl(k * 3) + Math.sin(t * 6) * .05;
      this.world.potDrips.forEach((d, i) => { const q = cl(k * 1.4 - (i * 7 % 5) * .09); d.visible = q > .02; d.scale.y = Math.max(.01, 7.6 * q); d.position.y = 8.1 - 3.8 * q; });
    }
  }

  // --------------------------------------------- little cubes: pops, splashes --
  buildChunks() {
    this.chunks = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ roughness: .5 }), 700);
    this.chunks.frustumCulled = false; this.chunks.count = 0; this.chunks.setColorAt(0, new THREE.Color('#fff')); this.g.add(this.chunks); this.cn = 0;
  }
  burst(p, d, color, n = 20, power = 8, size = .28) {
    if (d < 0 || d > 1.1) return;
    const r = rng(Math.floor(p.x * 13 + p.z * 7) + n), M = new THREE.Matrix4(), c = new THREE.Color(color);
    for (let i = 0; i < n && this.cn < 700; i++) {
      const a = r() * 6.283, e = r() * 1.2 + .2, v = power * (.45 + r() * .6), s = size * (.6 + r()) * (1 - d / 1.15);
      const q = V(p.x + Math.cos(a) * Math.cos(e) * v * d, p.y + Math.sin(e) * v * d - 11 * d * d, p.z + Math.sin(a) * Math.cos(e) * v * d);
      M.compose(q, new THREE.Quaternion().setFromEuler(new THREE.Euler(d * 9 * r(), d * 9, i)), V(s, s, s));
      this.chunks.setMatrixAt(this.cn, M); this.chunks.setColorAt(this.cn, c); this.cn++;
    }
  }

  // path of a jump: returns null before it starts
  jump(from, a, t, stage) {
    const d = t - a.t; if (d < 0) return null;
    const D = .72, u = cl(d / D), to = V(stage.x + a.to[0], 0, stage.z + a.to[1]);
    const p = from.clone().lerp(to, u); p.y = from.y * (1 - u) + 4 * 2.6 * u * (1 - u);
    if (u >= 1) p.y = -.1 + Math.sin(t * 2.4 + to.x) * .07 - .5 * Math.exp(-(d - D) * 6) * Math.cos((d - D) * 12);
    return { p, air: u < 1, since: d - D, to };
  }

  begin() { this.cn = 0; }
  end() { this.chunks.count = this.cn; this.chunks.visible = this.cn > 0; if (this.cn) { this.chunks.instanceMatrix.needsUpdate = true; this.chunks.instanceColor.needsUpdate = true; } }
}
