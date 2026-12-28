// Automatic "camera operator": cuts every ~2-3.5 s and picks a different shot
// type each time (drone, aerial, close-up, over-the-shoulder, low angle, orbit,
// follow-from-behind, two-shot, crane, flyby ...), driven by who is speaking.
import * as THREE from 'three';
import { BG } from './world.js';

const V = (x, y, z) => new THREE.Vector3(x, y, z);
const ease = x => { x = Math.max(0, Math.min(1, x)); return 1 - Math.pow(1 - x, 2.2); };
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
    let segs;
    if (this.TL.cuts) segs = this.TL.cuts.filter(c => c.beat === b.index).map(c => ({ start: c.start, end: c.end, who: c.who, shot: c.shot }));
    if (!segs || !segs.length) segs = [{ start: b.start, end: b.end, who: 'narrator' }];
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
      // show what is said: object close-ups and big crowd shots
      const ins = (this.TL.inserts || []).find(x => x.start >= s.start - .2 && x.start < s.end - .3);
      const act = (this.TL.actions || []).find(x => x.scope === 'all' && x.start < s.end && x.end > s.start + .3);
      if (ins && s.who === 'narrator' && !(isMeet && k === 0) && !(b.index === 0 && k === 0)) { type = 'insert'; s.emoji = ins.emoji; }
      else if (act && s.who !== 'crowd' && !(b.index === 0 && k === 0) && !(final && k === segs.length - 1) && !speaker && hash(k, b.index, 3) < .75) type = this.indoor ? 'room_corner' : (act.action === 'queue' ? 'queue' : 'crowd');
      if (s.shot) { const [ty, a1, a2] = s.shot.split(':'); type = ty; target = a1 || (speaker || focus); other = a2 || others.find(o => o !== target) || null; if (type === 'npc' || type === 'npcsad') s.npc = +a1; if ((type === 'two' || type === 'ots') && !other) type = 'medium'; }
      s.type = type; s.target = target; s.other = other; s.side = hash(k, b.index, 7) < .5 ? -1 : 1;
      last2.unshift(last); last2.length = 1; last = type;
    });
    this.lastType = last;
    this.shots = segs;
  }

  shotAt(t) {
    if (this.shots.length && t < this.shots[0].start) return this.shots[0];
    for (const s of this.shots) if (t >= s.start && t < s.end) return s;
    return this.shots[this.shots.length - 1];
  }

  update(t, b) {
    const s = this.shotAt(t);
    this.facing = {};
    if (!s) return;
    if ((s.type === 'two' || s.type === 'ots') && s.target && s.other) {
      const a = this.live[s.target] || this.layout[s.target], o = this.live[s.other] || this.layout[s.other];
      this.facing[s.target] = Math.atan2(o.x - a.x, o.z - a.z) * .75;
      this.facing[s.other] = Math.atan2(a.x - o.x, a.z - o.z) * .75;
    }
    this.curShot = s;
  }

  walkOffset(id, t) {
    const s = this.curShot;
    if (!s || s.type !== 'walk' || s.target !== id) return null;
    const left = s.end - t;
    return { offset: V(0, 0, -left * (this.concept ? 1.5 : 2.6)), yaw: 0 };
  }

  // ------------------------------------------------------------- framing --
  headOf(id, live = false) {
    const a = this.cast[id];
    if (!a) return this.stage.clone().add(V(0, 4.5, 0));
    // frame the character's mark (not mid-entrance), except for follow shots
    const L = this.live && this.live[id];
    const p = (live || !this.layout[id] ? a.root.position : L || this.layout[id]).clone();
    p.y += a.headHeight || 4.6; return p;
  }

  groupCenter() {
    const ids = Object.keys(this.layout);
    if (!ids.length) return this.stage.clone();
    const c = V(0, 0, 0); ids.forEach(id => c.add((this.live && this.live[id]) || this.layout[id])); return c.divideScalar(ids.length);
  }

  camera(t, b) {
    const s = this.shotAt(t);
    if (this.insertSprite) this.insertSprite.visible = s.type === 'insert';
    const T = Math.max(0, t - s.start), D = Math.max(.5, s.end - s.start), u = ease(T / D), sd = s.side;
    const S = this.stage, G = this.groupCenter();
    const gl = G.clone().add(V(0, 3.2, 0));
    let pos, look, fov = 42, roll = 0;
    const tgt = s.target && this.cast[s.target] ? this.headOf(s.target, s.type === 'walk') : gl;
    const by = s.target && this.live && this.live[s.target] ? this.live[s.target].y : G.y, dog = s.target && this.cast[s.target] && this.cast[s.target].kind === 'dog', dk = dog ? 1.12 : 1;
    const gy = G.y, bal = s.target && this.cast[s.target] && this.cast[s.target].bal, cz = !!this.concept;
    const yawOf = id => (this.cast[id] ? this.cast[id].root.rotation.y : 0);
    const fwd = id => V(Math.sin(yawOf(id)), 0, Math.cos(yawOf(id)));
    switch (s.type) {
      case 'drone': {
        if (cz) { const a = sd * lerp(.62, .12, u); const Q = G.z > S.z + 4 ? G : S, far = Q === G ? 20 : 25; pos = V(Q.x + Math.sin(a) * lerp(far, 12.5, u), gy + lerp(13, 4.2, u), Q.z + Math.cos(a) * lerp(far, 12.5, u)); look = gl.clone().add(V(0, lerp(2.2, 1.6, u), lerp(-3, 0, u))); fov = lerp(56, 50, u); break; } // high aerial establishing shot diving down to the hero
        const a = sd * .5 + u * .6 * sd;
        pos = V(S.x + Math.sin(a) * lerp(70, 9, u), lerp(58, 5.5, Math.pow(u, .8)) + gy * u, S.z + Math.cos(a) * lerp(90, 13, u));
        look = S.clone().lerp(tgt, u).add(V(0, lerp(0, -.5, u), 0)); fov = lerp(55, 40, u); break;
      }
      case 'aerial': {
        const a = sd * .6 + T * .07 * sd;
        if (cz) { pos = V(S.x + Math.sin(a) * 30, lerp(36, 30, u), S.z + Math.cos(a) * 32); look = S.clone().add(V(0, 2, -5)); fov = 50; break; }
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
        pos = tgt.clone().add(V(Math.sin(a) * lerp(11, 8.5, u), -tgt.y + by + 1.2, Math.cos(a) * lerp(11, 8.5, u)));
        look = tgt.clone().add(V(0, cz ? (bal ? .5 : -.6) : -1.2, 0)); fov = cz ? 52 : 46; roll = -.04 * sd; break;
      }
      case 'closeup': {
        const a = yawOf(s.target) + sd * (cz ? .24 : .38), d = lerp(8, 7, u) * dk;
        pos = tgt.clone().add(V(Math.sin(a) * d, dog ? .9 : cz ? -.75 : .2, Math.cos(a) * d)); look = tgt.clone().add(V(0, dog ? -2.1 : cz ? -.45 : -.85, 0)); fov = 34; break;
      }
      case 'medium': {
        const a = yawOf(s.target) + sd * .3, d = lerp(12, 10.5, u) * dk, c = tgt.clone().add(V(0, bal ? -.7 : -1.9, 0));
        pos = c.clone().add(V(Math.sin(a) * d, 1.2, Math.cos(a) * d)); look = c; fov = bal ? 48 : 38; break;
      }
      case 'low': {
        const f = fwd(s.target), side = V(f.z, 0, -f.x).multiplyScalar(sd * 1.8);
        pos = tgt.clone().addScaledVector(f, lerp(9.5, 8.5, u)).add(side); pos.y = by + 1.1; look = tgt.clone().add(V(0, cz ? -.5 : -1.3, 0)); fov = 46; break;
      }
      case 'ots': { // over the listener's shoulder onto the speaker
        const a = this.headOf(s.target), o = this.headOf(s.other);
        const dir = a.clone().sub(o).setY(0).normalize(), perp = V(dir.z, 0, -dir.x).multiplyScalar(sd * 1.4);
        if (cz) { pos = o.clone().addScaledVector(dir, -lerp(7.6, 6.8, u)).add(perp.multiplyScalar(3.3)).add(V(0, .9, 0)); look = a.clone().lerp(o, .1).add(V(0, -.7, 0)); fov = 42; break; }
        pos = o.clone().addScaledVector(dir, -lerp(4.2, 3.7, u)).add(perp.multiplyScalar(1.5)).add(V(0, .4, 0)); look = a.clone().add(V(0, -.9, 0)); fov = 38; break;
      }
      case 'two': {
        const a = this.live[s.target] || this.layout[s.target], o = this.live[s.other || s.target] || this.layout[s.target];
        const mid = a.clone().add(o).multiplyScalar(.5), dir = o.clone().sub(a).setY(0).normalize();
        const perp = V(-dir.z, 0, dir.x); if (perp.z < 0) perp.negate();
        const d = Math.max(cz ? 11 : 9, a.distanceTo(o) * 1.6);
        pos = mid.clone().addScaledVector(perp, lerp(d + 1.5, d, u)).add(V(0, 3.8, 0)); look = mid.clone().add(V(0, cz ? 4.0 : 3.3, 0)); fov = cz ? 46 : 40; break;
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
        if (cz) { pos = tgt.clone().addScaledVector(f, -lerp(5.6, 6.6, u)).add(V(1.3 * sd, .7, 0)); look = tgt.clone().addScaledVector(f, 4).add(V(0, -.7, 0)); fov = 58; break; }
        pos = tgt.clone().addScaledVector(f, -lerp(10, 8, u)).add(V(2.4 * sd, 1.6, 0)); look = tgt.clone().addScaledVector(f, 14).add(V(0, -.5, 0)); fov = 46; break;
      }
      case 'walk': { // follow cam behind a walking character
        const f = fwd(s.target);
        if (cz) { pos = tgt.clone().addScaledVector(f, lerp(9, 7.5, u)).add(V(1.6 * sd, -.6, 0)); look = tgt.clone().add(V(0, -1.1, 0)); fov = 46; break; }
        pos = tgt.clone().addScaledVector(f, -7).add(V(.8 * sd, .6, 0)); look = tgt.clone().addScaledVector(f, 10).add(V(0, -.8, 0)); fov = 44; break;
      }
      case 'pullout': {
        if (cz) { pos = G.clone().add(V(Math.sin(u * .8) * 7 * sd, lerp(5, 21, Math.pow(u, 1.2)), lerp(13, 27, u))); look = gl.clone().add(V(0, 1.5, -2)); fov = 50; break; }
        pos = G.clone().add(V(Math.sin(u * .8) * 10 * sd, lerp(4, 42, Math.pow(u, 1.3)), lerp(12, 58, u))); look = gl.clone().add(V(0, -lerp(0, 3, u), 0)); fov = 44; break;
      }
      case 'room_wide': { if (cz) { const R = this.concept.world.room.position; pos = R.clone().add(V(lerp(-6, -2, u), 7.5, 21)); look = R.clone().add(V(1.5, 5.4, -8)); fov = 56; break; } pos = S.clone().add(V(lerp(-4, 4, u) * sd, 7, 22)); look = S.clone().add(V(0, 4, -8)); fov = 44; break; }
      case 'room_corner': { pos = S.clone().add(V(15 * sd, 11, 13 - u * 3)); look = G.clone().add(V(0, 2.5, -2)); fov = 44; break; }
      case 'room_dolly': { pos = S.clone().add(V(lerp(10, -10, u) * sd, 4.5, 8)); look = S.clone().add(V(0, 4, -12)); fov = 44; break; }
      // ---- shots for town concepts (chosen in the script: "shots": ["hand:milo", "up:milo"])
      case 'clock': { pos = V(4 * sd * (1 - u * .4), 17.6, lerp(-16.5, -19.5, u)); look = V(0, 18.6, -30); fov = 40; roll = .05 * sd * (1 - u); break; }
      case 'balloons': { const a = sd * (.55 - u * .5); pos = V(S.x + Math.sin(a) * 20, 3.2 + u * 1.5, S.z + Math.cos(a) * 17); look = V(S.x, 7.2, S.z - 9); fov = 54; break; }
      case 'hand': { const h = this.cast[s.target].hand.getWorldPosition(V(0, 0, 0)); pos = h.clone().add(V(1.0 * sd + .6, .5, lerp(5.6, 4.4, u))); look = h.clone().add(V(-.35, .75, 0)); fov = 42; break; }
      case 'balloon': { const R = bal.spec.size, d = 4.4 + R * 3.4; pos = bal.pos.clone().add(V(sd * d * .32, -.5 - R * .3, lerp(d * 1.12, d, u))); look = bal.pos.clone().add(V(-.3, -R * .55, 0)); fov = 46; break; }
      case 'chain': { const h = this.cast[s.target].hand.getWorldPosition(V(0, 0, 0)), m = h.clone().lerp(bal.pos, .42); pos = m.clone().add(V(sd * 1.6, -.6, lerp(6.4, 5.0, u))); look = m; fov = 44; break; }
      case 'up': { const f = bal ? bal.pos : tgt.clone().add(V(0, 6, 0)); pos = tgt.clone().add(V(1.6 * sd, -2.4, 6.6)); const d1 = tgt.clone().add(V(0, -.8, 0)).sub(pos), d2 = f.clone().sub(pos), an = d1.angleTo(d2) * 57.3; look = pos.clone().add(d1.normalize().add(d2.normalize()).multiplyScalar(10)); fov = Math.max(48, Math.min(80, an + 22)); break; }
      case 'npc': case 'npcsad': { const n = this.npcs[s.npc].root, y = n.rotation.y + sd * .3, c = n.position.clone(); const d = s.type === 'npc' ? lerp(8.6, 7.6, u) : lerp(6.2, 5.2, u); pos = c.clone().add(V(Math.sin(y) * d, s.type === 'npc' ? 3.6 : 4.6, Math.cos(y) * d)); look = c.clone().add(V(0, s.type === 'npc' ? 5.6 : 4.5, 0)); fov = s.type === 'npc' ? 52 : 40; break; }
      case 'lava': { pos = V(S.x + 7 * sd, 2.7 - u * .6, S.z + 24 - u * 9); look = V(S.x - 2 * sd, 3.4, S.z - 10); fov = 56; break; }
      case 'topdown': { pos = tgt.clone().add(V(1.5 * sd, lerp(13, 10, u), lerp(7.5, 6, u))); look = tgt.clone().add(V(0, -1.5, 0)); fov = 44; roll = .06 * sd; break; }
      case 'jump': { const p = tgt.clone(); pos = V(S.x + 9.5, 5.5, S.z + 17); look = V(lerp(S.x, p.x, .8), Math.max(2.6, p.y - 1.4), p.z); fov = 50; break; }
      case 'soup': { const d = lerp(9, 5.6, ease(T / .5)); pos = tgt.clone().add(V(1.2 * sd, .3, d)); look = tgt.clone().add(V(0, -.5, 0)); fov = 36; break; }
      case 'pot': { const R = this.concept.world.room.position; pos = R.clone().add(V(lerp(-3, -1, u), lerp(14.5, 13.5, u), lerp(11, 8.5, u))); look = R.clone().add(V(4.4, 8.6, -5.5)); fov = 56; break; }
      case 'queue_back': { pos = V(S.x + 3 + u * 2, 4.6, S.z + 7.5); look = V(S.x + 14, 4.9, S.z - 2); fov = 50; break; }
      case 'crowd': { // high, wide, moving: the whole town doing the thing
        const a = sd * (.5 - u * .5);
        pos = S.clone().add(V(Math.sin(a) * lerp(30, 24, u), lerp(17, 12, u), Math.cos(a) * lerp(30, 24, u))); look = S.clone().add(V(0, cz ? gy + 2.5 : 1, -6)); fov = 50; if (cz) { pos.multiplyScalar(1); pos.set(S.x + Math.sin(a) * lerp(23, 18, u), gy * .6 + lerp(12, 8.5, u), S.z + Math.cos(a) * lerp(23, 18, u)); } break;
      }
      case 'queue': {
        if (cz) { pos = V(S.x - 17 + u * 4, 4.4, S.z + 9.5); look = V(S.x - 7 + u * 3, 5.0, S.z - 2); fov = 56; break; }
        pos = S.clone().add(V(lerp(-4, 2, u), 6, 16)); look = S.clone().add(V(14, 2, -12)); fov = 50; break;
      }
      case 'insert': { // close-up of the object being talked about
        const P = S.clone().add(V(-2.5 * sd, 3.4, 7.5));
        this.insertSprite.position.copy(P).add(V(0, Math.sin(T * 3) * .12, 0));
        const sc = 2.4 * (1 + .25 * Math.exp(-T * 9) * Math.cos(T * 25));
        this.insertSprite.scale.set(sc, sc, 1);
        pos = P.clone().add(V(Math.sin(sd * .3 + T * .2) * lerp(5.2, 4.4, u), .4, Math.cos(sd * .3 + T * .2) * lerp(5.2, 4.4, u))); look = P.clone(); fov = 40; break;
      }
      default: { pos = G.clone().add(V(0, 5, 18)); look = gl; }
    }
    if (this.indoor) { // keep the camera inside the room
      pos.x = Math.max(S.x - 18.5, Math.min(S.x + 18.5, pos.x)); pos.y = Math.min(pos.y, 15); pos.z = Math.max(S.z - 13.5, pos.z);
    }
    // handheld drift + impact shake + punch-in on every cut
    pos.x += Math.sin(t * 1.3) * .07 + Math.sin(t * 2.9) * .03; pos.y += Math.sin(t * 1.7) * .05;
    for (const h of this.hits) { const d = t - h; if (d >= 0 && d < .35) { const k = (1 - d / .35) * .35; pos.x += Math.sin(t * 87) * k; pos.y += Math.cos(t * 71) * k; } }
    fov *= 1 + .14 * Math.exp(-T * 13);
    return { pos, look, fov, roll };
  }
}
