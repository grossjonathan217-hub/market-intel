// Automatic "camera operator": cuts every ~2-3.5 s and picks a different shot
// type each time (drone, aerial, close-up, over-the-shoulder, low angle, orbit,
// follow-from-behind, two-shot, crane, flyby ...), driven by who is speaking.
import * as THREE from 'three';
import { BG } from './world.js';

const V = (x, y, z) => new THREE.Vector3(x, y, z);
const ease = x => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };
const lerp = (a, b, u) => a + (b - a) * u;

function hash(...a) { let h = 2166136261; for (const v of a) { h ^= Math.floor(v * 1000); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967296; }

export class Director {
  constructor(TL, cast) {
    this.TL = TL; this.cast = cast; this.shots = []; this.facing = {}; this.walks = [];
    this.hits = TL.hits || [];
  }

  // ------------------------------------------------------------ planning --
  enterBeat(b, stage, layout) {
    this.stage = stage.clone(); this.layout = layout; this.beat = b;
    const zone = (BG[b.bg] || {}).zone;
    this.indoor = zone === 'room';
    const lines = this.TL.lines.filter(l => l.start >= b.start - .01 && l.start < b.end);
    // cut points: every line start, long stretches split into ~2.8 s pieces
    let cuts = [{ t: b.start, who: lines[0] ? lines[0].who : 'narrator' }];
    lines.forEach((l, i) => { if (i > 0 && l.start - cuts[cuts.length - 1].t > .9) cuts.push({ t: l.start, who: l.who }); else if (i > 0) cuts[cuts.length - 1].who = l.who; });
    const segs = [];
    cuts.forEach((c, i) => {
      const end = i + 1 < cuts.length ? cuts[i + 1].t : b.end;
      const len = end - c.t, n = Math.max(1, Math.round(len / 2.9));
      // split at word starts close to equal divisions
      const words = lines.flatMap(l => l.words.map(w => w[1])).filter(w => w > c.t + 1.2 && w < end - 1.2);
      let prev = c.t;
      for (let k = 1; k < n; k++) {
        const target = c.t + len * k / n;
        let best = null; for (const w of words) if (w > prev + 1.3 && (best === null || Math.abs(w - target) < Math.abs(best - target))) best = w;
        if (best) { segs.push({ start: prev, end: best, who: c.who }); prev = best; }
      }
      segs.push({ start: prev, end, who: c.who });
    });
    const on = b.on_screen || [];
    const focus = b.focus && layout[b.focus] ? b.focus : on[0];
    let last = this.lastType || '';
    const last2 = [];
    const isMeet = (b.label || '').startsWith('MEET');
    const final = b.index === this.TL.beats.length - 1;
    segs.forEach((s, k) => {
      let type, target = focus, other = null;
      const speaker = s.who !== 'narrator' && s.who !== 'crowd' && layout[s.who] ? s.who : null;
      const others = on.filter(id => id !== (speaker || focus));
      const pick = (opts) => { opts = opts.filter(o => o !== last && !last2.includes(o)); return opts[Math.floor(hash(b.index, k, s.start) * opts.length)] || opts[0]; };
      if (b.index === 0 && k === 0) type = this.indoor ? 'crane' : 'drone';
      else if (final && k === segs.length - 1) type = 'pullout';
      else if (s.who === 'crowd') type = 'orbit_fast';
      else if (isMeet && k === 0 && focus) type = 'hero';
      else if (!on.length) type = pick(this.indoor ? ['room_wide', 'room_corner', 'room_dolly'] : ['aerial', 'flyby', 'street', 'city_crane', 'rooftop']);
      else if (speaker) {
        target = speaker; other = others[0] || null;
        const opts = ['closeup', 'medium', 'low'];
        if (other) opts.push('ots', 'two');
        type = pick(opts);
      } else {
        const opts = ['wide', 'orbit', 'medium', 'crane'];
        if (!this.indoor) opts.push('behind', 'walk', 'aerial');
        else opts.push('room_corner');
        if (on.length >= 2) opts.push('two');
        type = pick(opts);
        other = others[0] || null;
      }
      if ((type === 'two' || type === 'ots') && !other) type = 'medium';
      s.type = type; s.target = target; s.other = other; s.side = hash(k, b.index, 7) < .5 ? -1 : 1;
      last2.unshift(last); last2.length = 1; last = type;
    });
    this.lastType = last;
    this.shots = segs;
  }

  shotAt(t) {
    for (const s of this.shots) if (t >= s.start && t < s.end) return s;
    return this.shots[this.shots.length - 1];
  }

  update(t, b) {
    const s = this.shotAt(t);
    this.facing = {};
    if (!s) return;
    if ((s.type === 'two' || s.type === 'ots') && s.target && s.other) {
      const a = this.layout[s.target], o = this.layout[s.other];
      this.facing[s.target] = Math.atan2(o.x - a.x, o.z - a.z) * .75;
      this.facing[s.other] = Math.atan2(a.x - o.x, a.z - o.z) * .75;
    }
    this.curShot = s;
  }

  walkOffset(id, t) {
    const s = this.curShot;
    if (!s || s.type !== 'walk' || s.target !== id) return null;
    const left = s.end - t;
    return { offset: V(0, 0, -left * 2.6), yaw: 0 };
  }

  // ------------------------------------------------------------- framing --
  headOf(id, live = false) {
    const a = this.cast[id];
    if (!a) return this.stage.clone().add(V(0, 4.5, 0));
    // frame the character's mark (not mid-entrance), except for follow shots
    const p = (live || !this.layout[id] ? a.root.position : this.layout[id]).clone();
    p.y = a.headHeight || 4.6; return p;
  }

  groupCenter() {
    const ids = Object.keys(this.layout);
    if (!ids.length) return this.stage.clone();
    const c = V(0, 0, 0); ids.forEach(id => c.add(this.layout[id])); return c.divideScalar(ids.length);
  }

  camera(t, b) {
    const s = this.shotAt(t);
    const T = t - s.start, D = Math.max(.5, s.end - s.start), u = ease(T / D), sd = s.side;
    const S = this.stage, G = this.groupCenter();
    const gl = G.clone().add(V(0, 3.2, 0));
    let pos, look, fov = 42, roll = 0;
    const tgt = s.target ? this.headOf(s.target, s.type === 'walk') : gl;
    const yawOf = id => (this.cast[id] ? this.cast[id].root.rotation.y : 0);
    const fwd = id => V(Math.sin(yawOf(id)), 0, Math.cos(yawOf(id)));
    switch (s.type) {
      case 'drone': { // high aerial establishing shot diving down to the hero
        const a = sd * .5 + u * .4 * sd;
        pos = V(S.x + Math.sin(a) * lerp(70, 9, u), lerp(58, 5.5, Math.pow(u, .8)), S.z + Math.cos(a) * lerp(90, 13, u));
        look = S.clone().lerp(tgt, u).add(V(0, lerp(0, -.5, u), 0)); fov = lerp(55, 40, u); break;
      }
      case 'aerial': {
        const a = sd * .6 + T * .07 * sd;
        pos = V(S.x + Math.sin(a) * 40, lerp(62, 56, u), S.z + Math.cos(a) * 40); look = S.clone(); fov = 48; break;
      }
      case 'flyby': {
        pos = V(S.x + lerp(-40, 20, u) * sd, 14 - u * 4, S.z + 34 - u * 8); look = S.clone().add(V(0, 3, -6)); fov = 50; break;
      }
      case 'street': {
        pos = V(S.x + 10 * sd, 2.2, S.z + 19 - u * 5); look = S.clone().add(V(-4 * sd, 3, -12)); fov = 48; break;
      }
      case 'city_crane': {
        pos = V(S.x + 6 * sd, lerp(2, 28, u), S.z + 30); look = S.clone().add(V(0, lerp(4, 0, u), -16)); fov = 50; break;
      }
      case 'rooftop': {
        pos = V(S.x + 30 * sd, 32, S.z + 22 - u * 4); look = S.clone().add(V(-8 * sd, 0, -14)); fov = 46; roll = .03 * sd; break;
      }
      case 'hero': { // low-angle orbit introducing a character
        const a = sd * (.6 - u * .9);
        pos = tgt.clone().add(V(Math.sin(a) * lerp(11, 8.5, u), -tgt.y + 1.2, Math.cos(a) * lerp(11, 8.5, u)));
        look = tgt.clone().add(V(0, -1.2, 0)); fov = 46; roll = -.04 * sd; break;
      }
      case 'closeup': {
        const a = yawOf(s.target) + sd * .38, d = lerp(8, 7, u);
        pos = tgt.clone().add(V(Math.sin(a) * d, .2, Math.cos(a) * d)); look = tgt.clone().add(V(0, -.85, 0)); fov = 34; break;
      }
      case 'medium': {
        const a = yawOf(s.target) + sd * .3, d = lerp(12, 10.5, u), c = tgt.clone().add(V(0, -1.9, 0));
        pos = c.clone().add(V(Math.sin(a) * d, 1.2, Math.cos(a) * d)); look = c; fov = 38; break;
      }
      case 'low': {
        const f = fwd(s.target), side = V(f.z, 0, -f.x).multiplyScalar(sd * 1.8);
        pos = tgt.clone().addScaledVector(f, lerp(9.5, 8.5, u)).add(side); pos.y = 1.1; look = tgt.clone().add(V(0, -1.3, 0)); fov = 46; break;
      }
      case 'ots': { // over the listener's shoulder onto the speaker
        const a = this.headOf(s.target), o = this.headOf(s.other);
        const dir = a.clone().sub(o).setY(0).normalize(), perp = V(dir.z, 0, -dir.x).multiplyScalar(sd * 1.4);
        pos = o.clone().addScaledVector(dir, -lerp(4.2, 3.7, u)).add(perp.multiplyScalar(1.5)).add(V(0, .4, 0)); look = a.clone().add(V(0, -.9, 0)); fov = 38; break;
      }
      case 'two': {
        const a = this.layout[s.target], o = this.layout[s.other || s.target];
        const mid = a.clone().add(o).multiplyScalar(.5), dir = o.clone().sub(a).setY(0).normalize();
        const perp = V(-dir.z, 0, dir.x); if (perp.z < 0) perp.negate();
        const d = Math.max(9, a.distanceTo(o) * 1.6);
        pos = mid.clone().addScaledVector(perp, lerp(d + 1.5, d, u)).add(V(0, 3.8, 0)); look = mid.clone().add(V(0, 3.3, 0)); fov = 40; break;
      }
      case 'wide': {
        pos = G.clone().add(V(lerp(-5, 5, u) * sd, 5.5, 21)); look = gl; fov = 40; break;
      }
      case 'orbit': case 'orbit_fast': {
        const sp = s.type === 'orbit_fast' ? .55 : .28, a = sd * (.8 - T * sp);
        const R = s.type === 'orbit_fast' ? 12 : 11;
        pos = G.clone().add(V(Math.sin(a) * R, s.type === 'orbit_fast' ? 2.2 : 4.5, Math.cos(a) * R)); look = gl; fov = 44; break;
      }
      case 'crane': {
        pos = G.clone().add(V(4 * sd, lerp(1.2, 13, u), lerp(14, 20, u))); look = gl.clone().add(V(0, lerp(1, -1, u), 0)); fov = 42; break;
      }
      case 'behind': { // from behind the character, looking over them at the town
        const f = fwd(s.target);
        pos = tgt.clone().addScaledVector(f, -lerp(10, 8, u)).add(V(2.4 * sd, 1.6, 0)); look = tgt.clone().addScaledVector(f, 14).add(V(0, -.5, 0)); fov = 46; break;
      }
      case 'walk': { // follow cam behind a walking character
        const f = fwd(s.target);
        pos = tgt.clone().addScaledVector(f, -7).add(V(.8 * sd, .6, 0)); look = tgt.clone().addScaledVector(f, 10).add(V(0, -.8, 0)); fov = 44; break;
      }
      case 'pullout': {
        pos = G.clone().add(V(Math.sin(u * .8) * 10 * sd, lerp(4, 42, Math.pow(u, 1.3)), lerp(12, 58, u))); look = gl.clone().add(V(0, -lerp(0, 3, u), 0)); fov = 44; break;
      }
      case 'room_wide': { pos = S.clone().add(V(lerp(-4, 4, u) * sd, 7, 22)); look = S.clone().add(V(0, 4, -8)); fov = 44; break; }
      case 'room_corner': { pos = S.clone().add(V(15 * sd, 11, 13 - u * 3)); look = G.clone().add(V(0, 2.5, -2)); fov = 44; break; }
      case 'room_dolly': { pos = S.clone().add(V(lerp(10, -10, u) * sd, 4.5, 8)); look = S.clone().add(V(0, 4, -12)); fov = 44; break; }
      default: { pos = G.clone().add(V(0, 5, 18)); look = gl; }
    }
    if (this.indoor) { // keep the camera inside the room
      pos.x = Math.max(S.x - 18.5, Math.min(S.x + 18.5, pos.x)); pos.y = Math.min(pos.y, 15); pos.z = Math.max(S.z - 13.5, pos.z);
    }
    // handheld drift + impact shake + punch-in on every cut
    pos.x += Math.sin(t * 1.3) * .07 + Math.sin(t * 2.9) * .03; pos.y += Math.sin(t * 1.7) * .05;
    for (const h of this.hits) { const d = t - h; if (d >= 0 && d < .35) { const k = (1 - d / .35) * .35; pos.x += Math.sin(t * 87) * k; pos.y += Math.cos(t * 71) * k; } }
    fov *= 1 + .07 * Math.exp(-T * 9);
    return { pos, look, fov, roll };
  }
}
