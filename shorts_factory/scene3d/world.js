// Blocky 3D town with zones (plaza, park, power station, interior room) and
// environment presets (day, night, party, snow, dawn, blackout ...).
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export const ZONES = {
  plaza: new THREE.Vector3(0, 0, 0),
  park: new THREE.Vector3(170, 0, 0),
  station: new THREE.Vector3(-170, 0, 0),
  room: new THREE.Vector3(0, 0, 600),
};

// bg name (story JSON) -> zone + look
export const BG = {
  party_town:   { zone: 'plaza', env: 'party' },
  night_street: { zone: 'plaza', env: 'night' },
  blackout:     { zone: 'plaza', env: 'blackout' },
  gaming_night: { zone: 'plaza', env: 'gaming' },
  snow_town:    { zone: 'plaza', env: 'snow' },
  snow_night:   { zone: 'plaza', env: 'snow_night' },
  dawn:         { zone: 'plaza', env: 'dawn' },
  morning:      { zone: 'plaza', env: 'day' },
  park_day:     { zone: 'park', env: 'day' },
  park_night:   { zone: 'park', env: 'firework_night' },
  station:      { zone: 'station', env: 'blackout' },
  kitchen:      { zone: 'room', env: 'interior', room: 'kitchen' },
  bakery:       { zone: 'room', env: 'interior', room: 'bakery' },
  cozy_room:    { zone: 'room', env: 'interior', room: 'cozy' },
  gym:          { zone: 'room', env: 'interior', room: 'gym' },
  factory:      { zone: 'room', env: 'interior', room: 'factory' },
  plaza_day:    { zone: 'plaza', env: 'vivid' },
  plaza_sunset: { zone: 'plaza', env: 'sunset' },
  plaza_dusk:   { zone: 'plaza', env: 'dusk' },
};

const ENV = {
  vivid:    { top: '#0a6ff0', bottom: '#8ed8ff', fog: '#a9ddff', sun: '#fff1d6', sunI: 3.1, sunDir: [45, 60, 38], hemi: ['#cfe9ff', '#b79a6a', 1.25], win: 0.0, winCol: '#ffd27a', ground: '#63c553', clouds: true, lamps: false, exposure: 1.0, tile: '#ffe3b0' },
  sunset:   { top: '#3a3fc4', bottom: '#ff9a52', fog: '#ffab74', sun: '#ffb25e', sunI: 3.0, sunDir: [70, 34, 46], hemi: ['#ffc9b0', '#7a4a6a', 1.25], win: 0.5, winCol: '#ffd27a', ground: '#7fae52', clouds: true, lamps: true, exposure: 1.05, tile: '#ffd3a0' },
  dusk:     { top: '#120f45', bottom: '#8a2f7a', fog: '#5a2360', sun: '#c9b2ff', sunI: 1.5, sunDir: [-30, 60, 46], hemi: ['#9a90e8', '#ff7a2a', 1.5], win: 1.2, winCol: '#ffd06a', ground: '#4f5a7a', stars: true, lamps: true, exposure: 1.15, tile: '#a9a0c8' },
  day:      { top: '#2f7fe6', bottom: '#cfe8ff', fog: '#cfe4f7', sun: '#fff4e0', sunI: 2.6, sunDir: [40, 70, 30], hemi: ['#d8ecff', '#7c8a6a', 1.2], win: 0.0, winCol: '#ffd27a', ground: '#c9c2b0', clouds: true, lamps: false, exposure: 1.0 },
  dawn:     { top: '#4256c4', bottom: '#ffb27a', fog: '#f2b48e', sun: '#ffb070', sunI: 2.0, sunDir: [80, 25, -40], hemi: ['#ffd2b0', '#5a4a6a', 1.0], win: 0.35, winCol: '#ffd27a', ground: '#bfae9c', clouds: true, lamps: true, exposure: 1.0 },
  snow:     { top: '#5d9cf0', bottom: '#eaf4ff', fog: '#e8f0fb', sun: '#ffffff', sunI: 2.2, sunDir: [40, 60, 30], hemi: ['#eef6ff', '#9aa8c0', 1.4], win: 0.25, winCol: '#ffe1a0', ground: '#f4f8ff', clouds: true, lamps: false, snow: true, exposure: 1.0 },
  night:    { top: '#030716', bottom: '#1c2a5e', fog: '#141c40', sun: '#8aa4ff', sunI: 0.7, sunDir: [-30, 60, 40], hemi: ['#5a6aa8', '#1a1a2a', 1.0], win: 1.0, winCol: '#ffcf70', ground: '#4a4d5a', stars: true, lamps: true, exposure: 1.3 },
  party:    { top: '#0c0320', bottom: '#4a1466', fog: '#2a0f3c', sun: '#b48aff', sunI: 0.7, sunDir: [-30, 60, 40], hemi: ['#8a5ab8', '#22142e', 1.1], win: 1.0, winCol: '#ffcf70', ground: '#4b4256', stars: true, lamps: true, beams: true, neon: true, exposure: 1.3 },
  gaming:   { top: '#03081f', bottom: '#1d1450', fog: '#141238', sun: '#7a8cff', sunI: 0.6, sunDir: [-30, 60, 40], hemi: ['#5a6ab0', '#14142a', 1.0], win: 1.2, winCol: '#5ad8ff', ground: '#43455a', stars: true, lamps: true, exposure: 1.3 },
  blackout: { top: '#010208', bottom: '#0a0f24', fog: '#070a18', sun: '#5d72c8', sunI: 0.45, sunDir: [-30, 60, 40], hemi: ['#3a4878', '#0a0a10', 0.7], win: 0.0, winCol: '#000000', ground: '#2e3038', stars: true, lamps: false, exposure: 1.2 },
  snow_night: { top: '#0a1436', bottom: '#3a4c8a', fog: '#2c3a6a', sun: '#a8bcff', sunI: 0.8, sunDir: [-30, 60, 40], hemi: ['#5a6aa0', '#2a2a3a', 0.9], win: 1.0, winCol: '#ffd27a', ground: '#dfe7f5', stars: true, lamps: true, snow: true, exposure: 1.1 },
  firework_night: { top: '#03061a', bottom: '#1a2350', fog: '#121a3a', sun: '#8aa4ff', sunI: 0.7, sunDir: [-30, 60, 40], hemi: ['#5a6aa8', '#1a1a2a', 1.0], win: 0.9, winCol: '#ffcf70', ground: '#3a4a3c', stars: true, lamps: true, fireworks: true, exposure: 1.3 },
  interior: { top: '#000000', bottom: '#000000', fog: '#000000', sun: '#fff1dc', sunI: 2.0, sunDir: [10, 40, 40], hemi: ['#fff5e8', '#6a5040', 1.3], win: 0.0, winCol: '#ffd27a', ground: '#888888', exposure: 1.0 },
};

const ROOMS = {
  kitchen: { wall: '#f6d9a8', floor: '#a8683f', accent: '#e85d4a' },
  bakery: { wall: '#ffe6c0', floor: '#8a5a3a', accent: '#d9822b' },
  cozy: { wall: '#e8a99a', floor: '#6e4436', accent: '#3a7d44' },
  gym: { wall: '#2d3e66', floor: '#c98b4f', accent: '#f2b632' },
  factory: { wall: '#8a5a48', floor: '#5b5f6e', accent: '#e63946' },
};

export function rng(seed) {
  let a = seed >>> 0;
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

function canvasTex(w, h, draw, srgb = true) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

export function emojiTexture(ch) {
  return canvasTex(128, 128, (g) => {
    g.font = '100px "Noto Color Emoji"'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(ch, 64, 70);
  });
}

function colorize(geo, col) {
  const c = new THREE.Color(col);
  const n = geo.attributes.position.count;
  const arr = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { arr[i * 3] = c.r; arr[i * 3 + 1] = c.g; arr[i * 3 + 2] = c.b; }
  geo.setAttribute('color', new THREE.BufferAttribute(arr, 3));
  return geo;
}

const TILE = 16; // world units per window-texture tile (4x4 windows)
function boxUV(w, h, d) {
  const g = new THREE.BoxGeometry(w, h, d);
  const uv = g.attributes.uv;
  const dims = [[d, h], [d, h], [0, 0], [0, 0], [w, h], [w, h]];
  for (let f = 0; f < 6; f++) {
    const [a, b] = dims[f];
    for (let i = 0; i < 4; i++) {
      const k = f * 4 + i;
      if (a === 0) uv.setXY(k, 0.005, 0.005);
      else uv.setXY(k, uv.getX(k) * a / TILE, uv.getY(k) * b / TILE);
    }
  }
  return g;
}

function cylUV(r, h) {
  const g = new THREE.CylinderGeometry(r, r, h, 12, 1, false);
  const uv = g.attributes.uv;
  for (let k = 0; k < uv.count; k++) uv.setXY(k, uv.getX(k) * (2 * Math.PI * r) / TILE, uv.getY(k) * h / TILE);
  return g;
}

export class World {
  constructor(scene, seed = 1) {
    this.scene = scene;
    this.r = rng(seed);
    this.groups = {};
    this.mats = {};
    this.build();
  }

  build() {
    const s = this.scene, r = this.r;
    // sky dome
    this.skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, fog: false,
      uniforms: { top: { value: new THREE.Color() }, bottom: { value: new THREE.Color() } },
      vertexShader: 'varying vec3 vW; void main(){ vec4 w = modelMatrix*vec4(position,1.); vW = w.xyz; gl_Position = projectionMatrix*viewMatrix*w; }',
      fragmentShader: 'uniform vec3 top; uniform vec3 bottom; varying vec3 vW; void main(){ float h = normalize(vW - cameraPosition).y; float k = smoothstep(-0.02, 0.55, h); gl_FragColor = vec4(mix(bottom, top, k), 1.0);\n#include <colorspace_fragment>\n}',
    });
    this.sky = new THREE.Mesh(new THREE.SphereGeometry(900, 24, 12), this.skyMat);
    this.sky.renderOrder = -1;
    s.add(this.sky);

    // lights
    this.hemi = new THREE.HemisphereLight('#fff', '#444', 1); s.add(this.hemi);
    this.key = new THREE.DirectionalLight('#ffffff', 1); s.add(this.key); s.add(this.key.target);
    this.sun = new THREE.DirectionalLight('#fff', 2);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1024, 1024);
    Object.assign(this.sun.shadow.camera, { left: -34, right: 34, top: 34, bottom: -34, near: 1, far: 300 });
    this.sun.shadow.bias = -0.0008;
    this.sun.shadow.normalBias = 0.04;
    s.add(this.sun); s.add(this.sun.target);
    s.fog = new THREE.Fog('#ccc', 70, 420);

    // ground
    this.groundMat = new THREE.MeshStandardMaterial({ color: '#c9c2b0', roughness: 1 });
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(2400, 2400), this.groundMat);
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; s.add(ground);

    // window textures (map + emissive)
    const lit = [];
    for (let i = 0; i < 16; i++) lit.push(r() < 0.62);
    this.wallTex = canvasTex(1024, 1024, (g) => {
      g.fillStyle = '#ffffff'; g.fillRect(0, 0, 1024, 1024);
      const R = (c, x, y, w, h, r = 0) => { g.fillStyle = c; g.beginPath(); r ? g.roundRect(x, y, w, h, r) : g.rect(x, y, w, h); g.fill(); };
      for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
        const x = i * 256, y = j * 256;
        R('#dedede', x, y + 232, 256, 24); R('#f6f6f6', x, y + 232, 256, 6);
        for (let k = 0; k < 5; k++) { const bx = x + ((k * 97 + i * 53 + j * 31) % 216), by = y + ((k * 71 + j * 47) % 200); if (bx > x + 200 || bx < x + 30) R('#efefef', bx, by, 34, 14, 3); }
        R('#cfcfcf', x + 54, y + 48, 148, 172, 8); R('#ffffff', x + 54, y + 44, 148, 168, 8);
        const gr = g.createLinearGradient(x + 64, y + 56, x + 192, y + 208); gr.addColorStop(0, '#a9c8ee'); gr.addColorStop(.5, '#7396c9'); gr.addColorStop(1, '#5a78ab');
        g.fillStyle = gr; g.fillRect(x + 66, y + 56, 124, 144);
        g.fillStyle = 'rgba(255,255,255,.35)'; g.beginPath(); g.moveTo(x + 70, y + 150); g.lineTo(x + 140, y + 58); g.lineTo(x + 166, y + 58); g.lineTo(x + 70, y + 186); g.fill();
        R('#ffffff', x + 124, y + 56, 8, 144); R('#ffffff', x + 66, y + 120, 124, 8);
        R('#e4e4e4', x + 44, y + 206, 168, 16, 5); R('#ffffff', x + 44, y + 202, 168, 10, 5);
      }
    });
    this.wallTex.wrapS = this.wallTex.wrapT = THREE.RepeatWrapping;
    this.emTex = canvasTex(1024, 1024, (g) => {
      g.fillStyle = '#000'; g.fillRect(0, 0, 1024, 1024);
      for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) if (lit[i * 4 + j]) {
        const x = i * 256, y = j * 256, gr = g.createRadialGradient(x + 128, y + 120, 10, x + 128, y + 128, 110); gr.addColorStop(0, '#fff'); gr.addColorStop(1, '#a88');
        g.fillStyle = gr; for (const [a, b] of [[66, 56], [132, 56]]) { g.fillRect(x + a, y + b, 58, 64); g.fillRect(x + a, y + b + 72, 58, 72); }
      }
    });
    this.emTex.wrapS = this.emTex.wrapT = THREE.RepeatWrapping;
    this.bldMat = new THREE.MeshStandardMaterial({ vertexColors: true, map: this.wallTex, emissiveMap: this.emTex, emissive: new THREE.Color('#ffcf70'), emissiveIntensity: 0, roughness: .85 });

    const palette = ['#f2e8d5', '#e8d2b0', '#dfe6ee', '#f4d6d6', '#d8e7d2', '#e9dcf2', '#fbe7b5', '#cfe0f5', '#f0c8a8', '#ffffff'];
    const roofCols = ['#2d55c8', '#3a6be0', '#c0392b', '#d4a017', '#2e8b57', '#6c4ab6'];
    const blds = [], roofs = [], caps = [];
    const zoneClear = (x, z) => {
      for (const k of ['plaza', 'park', 'station']) {
        const c = ZONES[k], dx = x - c.x, dz = z - c.z;
        const rad = k === 'plaza' ? 26 : 40;
        if (Math.abs(dx) < rad && Math.abs(dz) < rad) return false;
      }
      return true;
    };
    for (let gx = -340; gx <= 340; gx += 34) {
      for (let gz = -340; gz <= 240; gz += 34) {
        // two buildings per block
        for (let k = 0; k < 2; k++) {
          const w = 9 + r() * 9, d = 9 + r() * 9;
          const x = gx + (k ? 8 : -8) + (r() - .5) * 3, z = gz + (r() - .5) * 6;
          if (!zoneClear(x, z)) continue;
          const dist = Math.hypot(x, z);
          const h = 8 + r() * (dist < 120 ? 26 : 40);
          const col = palette[Math.floor(r() * palette.length)];
          if (r() < 0.22) { // castle-like round tower
            const rad = Math.min(w, d) / 2;
            const g = cylUV(rad, h); g.translate(x, h / 2, z); blds.push(colorize(g, col));
            const cone = new THREE.ConeGeometry(rad * 1.2, rad * 2.2, 12); cone.translate(x, h + rad * 1.1, z);
            roofs.push(colorize(cone, roofCols[Math.floor(r() * roofCols.length)]));
            const cap = new THREE.ConeGeometry(rad * 1.22, rad * 1.1, 12); cap.translate(x, h + rad * 1.65, z); caps.push(cap);
          } else {
            const g = boxUV(w, h, d); g.translate(x, h / 2, z); blds.push(colorize(g, col));
            const rim = new THREE.BoxGeometry(w + .6, .8, d + .6); rim.translate(x, h + .4, z); roofs.push(colorize(rim, '#d9d2c4'));
            if (r() < .3) { const p = new THREE.ConeGeometry(Math.min(w, d) * .62, 6, 4); p.rotateY(Math.PI / 4); p.translate(x, h + 3.8, z); roofs.push(colorize(p, roofCols[Math.floor(r() * roofCols.length)])); }
            const cap = new THREE.BoxGeometry(w + .7, .6, d + .7); cap.translate(x, h + 1.0, z); caps.push(cap);
          }
        }
      }
    }
    // the club on the plaza (behind stage)
    const club = boxUV(26, 14, 12); club.translate(0, 7, -34); blds.push(colorize(club, '#3a2b4f'));
    const bm = new THREE.Mesh(mergeGeometries(blds), this.bldMat); bm.castShadow = bm.receiveShadow = true; s.add(bm);
    this.roofMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .7 });
    const rm = new THREE.Mesh(mergeGeometries(roofs), this.roofMat); rm.castShadow = true; s.add(rm);
    this.snowCaps = new THREE.Mesh(mergeGeometries(caps), new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 1 }));
    s.add(this.snowCaps);

    // roads (grid between blocks)
    const roads = [];
    for (let gx = -357; gx <= 357; gx += 34) { const p = new THREE.PlaneGeometry(7, 640); p.rotateX(-Math.PI / 2); p.translate(gx, .03, -50); roads.push(p); }
    for (let gz = -357; gz <= 257; gz += 34) { const p = new THREE.PlaneGeometry(720, 7); p.rotateX(-Math.PI / 2); p.translate(0, .035, gz); roads.push(p); }
    this.roadMat = new THREE.MeshStandardMaterial({ color: '#4a4e58', roughness: .95 });
    const roadMesh = new THREE.Mesh(mergeGeometries(roads), this.roadMat); roadMesh.receiveShadow = true; s.add(roadMesh);

    // plaza: tiles, fountain, benches
    const tiles = canvasTex(256, 256, (g) => {
      g.fillStyle = '#d8cdb8'; g.fillRect(0, 0, 256, 256);
      g.strokeStyle = '#b9ad96'; g.lineWidth = 4;
      for (let i = 0; i <= 256; i += 64) { g.beginPath(); g.moveTo(i, 0); g.lineTo(i, 256); g.stroke(); g.beginPath(); g.moveTo(0, i); g.lineTo(256, i); g.stroke(); }
    });
    tiles.wrapS = tiles.wrapT = THREE.RepeatWrapping; tiles.repeat.set(14, 14);
    this.plazaMat = new THREE.MeshStandardMaterial({ map: tiles, roughness: .95 });
    const plaza = new THREE.Mesh(new THREE.PlaneGeometry(56, 56), this.plazaMat);
    plaza.rotation.x = -Math.PI / 2; plaza.position.y = .05; plaza.receiveShadow = true; s.add(plaza);
    const stone = new THREE.MeshStandardMaterial({ color: '#cfc6b6', roughness: .8 });
    const fount = new THREE.Mesh(new THREE.CylinderGeometry(4.5, 5, 1.2, 20), stone); fount.position.set(-14, .6, -16); fount.castShadow = fount.receiveShadow = true; s.add(fount);
    const water = new THREE.Mesh(new THREE.CylinderGeometry(4, 4, .2, 20), new THREE.MeshStandardMaterial({ color: '#4fb3ff', roughness: .2, emissive: '#1a4a7a', emissiveIntensity: .3 })); water.position.set(-14, 1.15, -16); s.add(water);
    const pillar = new THREE.Mesh(new THREE.CylinderGeometry(.6, .8, 4, 10), stone); pillar.position.set(-14, 2.5, -16); pillar.castShadow = true; s.add(pillar);
    const statue = new THREE.Mesh(new THREE.SphereGeometry(1.1, 12, 10), new THREE.MeshStandardMaterial({ color: '#f3f3f3' })); statue.position.set(-14, 5.2, -16); statue.castShadow = true; s.add(statue);
    const benchMat = new THREE.MeshStandardMaterial({ color: '#8a5a3a' });
    for (const [x, z] of [[12, -14], [17, -6], [-20, 4]]) {
      const b = new THREE.Mesh(new THREE.BoxGeometry(5, .4, 1.4), benchMat); b.position.set(x, 1.1, z); b.castShadow = true; s.add(b);
      const bb = new THREE.Mesh(new THREE.BoxGeometry(5, 1.2, .3), benchMat); bb.position.set(x, 1.8, z - .6); bb.castShadow = true; s.add(bb);
    }
    // neon sign on club
    this.neon = new THREE.Mesh(new THREE.PlaneGeometry(14, 4), new THREE.MeshBasicMaterial({
      map: canvasTex(512, 146, (g) => { g.fillStyle = '#1a0f26'; g.fillRect(0, 0, 512, 146); g.font = '900 110px Inter'; g.textAlign = 'center'; g.fillStyle = '#ff3de0'; g.shadowColor = '#ff3de0'; g.shadowBlur = 30; g.fillText('CLUB', 256, 115); g.fillText('CLUB', 256, 115); }),
    }));
    this.neon.position.set(0, 11, -27.9); s.add(this.neon);
    const door = new THREE.Mesh(new THREE.BoxGeometry(5, 7, .4), new THREE.MeshStandardMaterial({ color: '#111' })); door.position.set(0, 3.5, -27.9); s.add(door);

    // street lamps (around plaza + park)
    const poles = [], heads = [];
    this.lampSpots = [];
    const lampAt = (x, z) => {
      const p = new THREE.CylinderGeometry(.18, .22, 7, 6); p.translate(x, 3.5, z); poles.push(p);
      const h = new THREE.SphereGeometry(.55, 10, 8); h.translate(x, 7.2, z); heads.push(h);
      this.lampSpots.push([x, z]);
    };
    for (const [x, z] of [[-22, -22], [22, -22], [-22, 18], [22, 18], [-10, 24], [10, 24]]) lampAt(x, z);
    for (const [x, z] of [[-24, -20], [24, -20], [-26, 14], [26, 14]]) lampAt(ZONES.park.x + x, z);
    const pm = new THREE.Mesh(mergeGeometries(poles), new THREE.MeshStandardMaterial({ color: '#2f3442' })); pm.castShadow = true; s.add(pm);
    this.lampHeadMat = new THREE.MeshBasicMaterial({ color: '#fff0c0' });
    s.add(new THREE.Mesh(mergeGeometries(heads), this.lampHeadMat));
    const poolTex = canvasTex(128, 128, (g) => { const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64); gr.addColorStop(0, 'rgba(255,210,140,.9)'); gr.addColorStop(1, 'rgba(255,210,140,0)'); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); });
    this.pools = new THREE.Group();
    for (const [x, z] of this.lampSpots) {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(14, 14), new THREE.MeshBasicMaterial({ map: poolTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: .55 }));
      m.rotation.x = -Math.PI / 2; m.position.set(x, .08, z); this.pools.add(m);
      const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: poolTex, blending: THREE.AdditiveBlending, depthWrite: false, opacity: .8 }));
      halo.position.set(x, 7.2, z); halo.scale.set(4, 4, 1); this.pools.add(halo);
    }
    s.add(this.pools);

    // trees (town + park)
    const trunks = [], leaves = [];
    const treeAt = (x, z, sc = 1) => {
      const t = new THREE.BoxGeometry(.9 * sc, 4 * sc, .9 * sc); t.translate(x, 2 * sc, z); trunks.push(t);
      const l1 = new THREE.BoxGeometry(4.6 * sc, 3.2 * sc, 4.6 * sc); l1.translate(x, 5 * sc, z);
      const l2 = new THREE.BoxGeometry(3 * sc, 2.4 * sc, 3 * sc); l2.translate(x, 7.4 * sc, z);
      const c = ['#3f9a3a', '#4caf50', '#2e8b3e', '#5cb85c'][Math.floor(r() * 4)];
      leaves.push(colorize(l1, c), colorize(l2, c));
    };
    for (const [x, z] of [[-24, -4], [24, -2], [-25, 10], [25, 8]]) treeAt(x, z);
    const P = ZONES.park;
    for (let i = 0; i < 46; i++) {
      const a = r() * Math.PI * 2, d = 20 + r() * 26;
      const x = P.x + Math.cos(a) * d, z = P.z + Math.sin(a) * d;
      if (z > P.z - 4 && Math.abs(x - P.x) < 24) continue; // keep the camera side open
      treeAt(x, z, .8 + r() * .6);
    }
    const tm = new THREE.Mesh(mergeGeometries(trunks), new THREE.MeshStandardMaterial({ color: '#7a5230' })); tm.castShadow = true; s.add(tm);
    this.leafMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .9 });
    const lm = new THREE.Mesh(mergeGeometries(leaves), this.leafMat); lm.castShadow = lm.receiveShadow = true; s.add(lm);
    this.grassMat = new THREE.MeshStandardMaterial({ color: '#62b84a', roughness: 1 });
    const grass = new THREE.Mesh(new THREE.CircleGeometry(48, 40), this.grassMat); grass.rotation.x = -Math.PI / 2; grass.position.set(P.x, .06, P.z); grass.receiveShadow = true; s.add(grass);
    const pond = new THREE.Mesh(new THREE.CircleGeometry(8, 30), new THREE.MeshStandardMaterial({ color: '#3d8fd8', roughness: .15 })); pond.rotation.x = -Math.PI / 2; pond.position.set(P.x + 14, .09, P.z - 14); s.add(pond);
    const path = new THREE.Mesh(new THREE.PlaneGeometry(5, 96), new THREE.MeshStandardMaterial({ color: '#d9c9a0' })); path.rotation.x = -Math.PI / 2; path.position.set(P.x, .08, P.z); path.receiveShadow = true; s.add(path);

    // power station
    const S = ZONES.station;
    const conc = new THREE.Mesh(new THREE.PlaneGeometry(76, 76), new THREE.MeshStandardMaterial({ color: '#5a5d66' })); conc.rotation.x = -Math.PI / 2; conc.position.set(S.x, .06, S.z); conc.receiveShadow = true; s.add(conc);
    const steel = [];
    const tower = (x, z) => {
      for (const [dx, dz] of [[-2, -2], [2, -2], [-2, 2], [2, 2]]) { const g = new THREE.BoxGeometry(.4, 26, .4); g.rotateZ(dx * -.03); g.rotateX(dz * .03); g.translate(x + dx * .6, 13, z + dz * .6); steel.push(g); }
      for (let y = 4; y < 26; y += 5) { const g = new THREE.BoxGeometry(4, .3, .3); g.translate(x, y, z - 1.4); steel.push(g); const g2 = g.clone(); g2.translate(0, 0, 2.8); steel.push(g2); }
      const arm = new THREE.BoxGeometry(12, .5, .5); arm.translate(x, 24, z); steel.push(arm);
    };
    tower(S.x - 18, S.z - 18); tower(S.x + 18, S.z - 18); tower(S.x, S.z - 30);
    const cable = new THREE.BoxGeometry(36, .12, .12); cable.translate(S.x, 23.6, S.z - 18); steel.push(cable);
    s.add(Object.assign(new THREE.Mesh(mergeGeometries(steel), new THREE.MeshStandardMaterial({ color: '#8a93a6', metalness: .5, roughness: .5 })), { castShadow: true }));
    this.transMat = new THREE.MeshStandardMaterial({ color: '#5f7a5a', emissive: '#ffd23f', emissiveIntensity: 0 });
    for (const [dx, dz] of [[-8, -8], [0, -8], [8, -8]]) {
      const t = new THREE.Mesh(new THREE.BoxGeometry(5, 6, 4), this.transMat); t.position.set(S.x + dx, 3, S.z + dz); t.castShadow = true; s.add(t);
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(5.05, .6, 4.05), new THREE.MeshStandardMaterial({ color: '#f2c200' })); stripe.position.set(S.x + dx, 5, S.z + dz); s.add(stripe);
    }
    const fence = [];
    for (let i = -36; i <= 36; i += 3) { const g = new THREE.BoxGeometry(.2, 4, .2); g.translate(S.x + i, 2, S.z - 36); fence.push(g); }
    const rail = new THREE.BoxGeometry(72, .2, .2); rail.translate(S.x, 3.8, S.z - 36); fence.push(rail);
    s.add(new THREE.Mesh(mergeGeometries(fence), new THREE.MeshStandardMaterial({ color: '#9aa' })));
    // exercise bikes for the plan
    this.bikes = new THREE.Group();
    const bikeMat = new THREE.MeshStandardMaterial({ color: '#e74c3c' });
    for (let i = 0; i < 9; i++) {
      const b = new THREE.Group();
      const base = new THREE.Mesh(new THREE.BoxGeometry(.6, .4, 3), bikeMat); base.position.y = .2; b.add(base);
      const post = new THREE.Mesh(new THREE.BoxGeometry(.3, 2, .3), bikeMat); post.position.set(0, 1.2, -.6); b.add(post);
      const bar = new THREE.Mesh(new THREE.BoxGeometry(1.4, .2, .2), bikeMat); bar.position.set(0, 2.2, 1); b.add(bar);
      const post2 = new THREE.Mesh(new THREE.BoxGeometry(.25, 2, .25), bikeMat); post2.position.set(0, 1.2, 1); b.add(post2);
      const wheel = new THREE.Mesh(new THREE.TorusGeometry(.8, .15, 6, 16), new THREE.MeshStandardMaterial({ color: '#222' })); wheel.rotation.y = Math.PI / 2; wheel.position.set(0, 1, 1.2); b.add(wheel);
      b.position.set(S.x - 16 + (i % 5) * 8, 0, S.z + 2 - Math.floor(i / 5) * 10 - 6);
      b.traverse(o => { if (o.isMesh) o.castShadow = true; });
      this.bikes.add(b);
    }
    s.add(this.bikes);

    // clouds
    const cl = [];
    for (let i = 0; i < 60; i++) {
      const cx = (r() - .5) * 900, cz = -100 - r() * 500, cy = 60 + r() * 60;
      for (let k = 0; k < 6; k++) { const g = new THREE.IcosahedronGeometry(6 + r() * 7, 0); g.translate(cx + (r() - .5) * 22, cy + (r() - .5) * 5, cz + (r() - .5) * 12); cl.push(g); }
    }
    this.clouds = new THREE.Mesh(mergeGeometries(cl), new THREE.MeshLambertMaterial({ color: '#ffffff', flatShading: true, fog: false, emissive: '#ffffff', emissiveIntensity: .35 }));
    s.add(this.clouds);
    // stars
    const sp = [];
    for (let i = 0; i < 900; i++) { const a = r() * Math.PI * 2, e = .12 + r() * 1.3; sp.push(Math.cos(a) * Math.cos(e) * 800, Math.sin(e) * 800, Math.sin(a) * Math.cos(e) * 800); }
    const sg = new THREE.BufferGeometry(); sg.setAttribute('position', new THREE.Float32BufferAttribute(sp, 3));
    this.stars = new THREE.Points(sg, new THREE.PointsMaterial({ color: '#ffffff', size: 2.2, sizeAttenuation: false, fog: false }));
    s.add(this.stars);
    // moon
    this.moon = new THREE.Mesh(new THREE.SphereGeometry(18, 20, 14), new THREE.MeshBasicMaterial({ color: '#fff6d8', fog: false }));
    this.moon.position.set(-250, 330, -600); s.add(this.moon);

    // party beams
    this.beams = new THREE.Group();
    const beamCols = ['#ff3da8', '#3dd6ff', '#ffe03d', '#9d5cff'];
    for (let i = 0; i < 4; i++) {
      const g = new THREE.ConeGeometry(5, 70, 16, 1, true); g.translate(0, -35, 0); g.rotateX(Math.PI);
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: beamCols[i], transparent: true, opacity: .16, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, fog: false }));
      m.position.set(-18 + i * 12, 0, -24);
      this.beams.add(m);
    }
    s.add(this.beams);
    // disco ball
    this.disco = new THREE.Mesh(new THREE.IcosahedronGeometry(1.6, 1), new THREE.MeshStandardMaterial({ color: '#ddd', metalness: 1, roughness: .2, flatShading: true, emissive: '#555' }));
    this.disco.position.set(0, 16, -27); s.add(this.disco);

    this.buildRoom();
    this.buildParticles();
  }

  buildRoom() {
    const s = this.scene, R = ZONES.room;
    this.room = new THREE.Group(); this.room.position.copy(R); s.add(this.room);
    this.roomWall = new THREE.MeshStandardMaterial({ color: '#f6d9a8', roughness: .9 });
    this.roomFloor = new THREE.MeshStandardMaterial({ color: '#a8683f', roughness: .8 });
    const fl = new THREE.Mesh(new THREE.BoxGeometry(40, .4, 30), this.roomFloor); fl.position.y = -.2; fl.receiveShadow = true; this.room.add(fl);
    const back = new THREE.Mesh(new THREE.BoxGeometry(40, 16, .6), this.roomWall); back.position.set(0, 8, -15); back.receiveShadow = true; this.room.add(back);
    for (const sx of [-1, 1]) { const w = new THREE.Mesh(new THREE.BoxGeometry(.6, 16, 30), this.roomWall); w.position.set(sx * 20, 8, 0); w.receiveShadow = true; this.room.add(w); }
    const trim = new THREE.Mesh(new THREE.BoxGeometry(40, .8, .8), new THREE.MeshStandardMaterial({ color: '#ffffff' })); trim.position.set(0, .4, -14.6); this.room.add(trim);
    this.roomSets = {};
    const add = (name, ...objs) => { const g = new THREE.Group(); objs.forEach(o => g.add(o)); g.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); this.room.add(g); this.roomSets[name] = g; };
    const box = (w, h, d, c, x, y, z, em) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color: c, emissive: em || '#000', emissiveIntensity: em ? 1 : 0 })); m.position.set(x, y, z); return m; };
    const spr = (ch, x, y, z, sc = 2) => { const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: emojiTexture(ch), depthWrite: false })); m.position.set(x, y, z); m.scale.set(sc, sc, 1); return m; };
    // kitchen
    add('kitchen',
      box(30, 4, 4, '#e85d4a', 0, 2, -12.5), box(30.4, .5, 4.4, '#f4f4f4', 0, 4.2, -12.5),
      box(5, 4.2, 4, '#444', -8, 2.1, -12.5), box(4.6, .2, 3.6, '#222', -8, 4.35, -12.5),
      box(5, 10, 4, '#dfe6ee', 13, 5, -12.5), box(12, 3, 2, '#e85d4a', -6, 11, -13.6), box(12, 3, 2, '#e85d4a', 8, 11, -13.6),
      spr('🍜', -8, 6, -12.5, 2.6), spr('🌶️', 3, 5.4, -12.5, 1.6), spr('🧄', 6, 5.3, -12.5, 1.4), spr('🥢', -2, 5.3, -12.5, 1.5));
    add('bakery',
      box(26, 4.5, 4, '#d9822b', 0, 2.25, -6), box(26.4, .4, 4.4, '#fff7ea', 0, 4.7, -6),
      box(34, .5, 2.5, '#8a5a3a', 0, 7, -13.6), box(34, .5, 2.5, '#8a5a3a', 0, 11, -13.6),
      ...[-12, -6, 0, 6, 12].map((x, i) => spr(['🥐', '🥖', '🍞', '🥐', '🥨'][i], x, 8.2, -13.6, 2.2)),
      ...[-10, -4, 2, 8].map((x, i) => spr(['🥖', '🥐', '🍞', '🥐'][i], x, 12.2, -13.6, 2.2)),
      ...[-8, 0, 8].map((x, i) => spr(['🥐', '🎂', '🥐'][i], x, 5.9, -6, 1.8)));
    add('cozy',
      box(14, 3, 5, '#3a7d44', -6, 1.5, -11), box(14, 4, 1.5, '#3a7d44', -6, 3.5, -13.4),
      box(8, 9, 2, '#8b6b5a', 11, 4.5, -14), box(5, 4, 1, '#1a1a1a', 11, 2.5, -13), box(4, 2.5, 1.2, '#ff7a2a', 11, 1.6, -12.9, '#ff6a00'),
      box(12, 1, 8, '#c0392b', 0, .05, -2),
      spr('🎄', -15, 5, -11, 9), spr('🧶', -6, 4, -10, 1.6), spr('🧶', -3, 4, -10, 1.4));
    const cyl = (r0, r1, h, c, x, y, z, seg = 28) => { const m = new THREE.Mesh(new THREE.CylinderGeometry(r0, r1, h, seg), new THREE.MeshStandardMaterial({ color: c })); m.position.set(x, y, z); return m; };
    this.potSoup = cyl(5.2, 5.2, .5, '#e8391c', 5, 8.0, -7.5); this.potDrips = [];
    for (let i = 0; i < 9; i++) { const a = -1.5 + i * .37, d = box(1.0, 1, .5, '#e8391c', 5 + Math.sin(a) * 5.75, 8, -7.5 + Math.cos(a) * 5.75); d.rotation.y = a; this.potDrips.push(d); }
    add('factory', box(60, 34, .6, '#7d4c3b', 0, 17, -15.6), box(60, 1.2, .8, '#5b3428', 0, 16.4, -15.2), cyl(5.6, 5.0, 7.6, '#c9ced8', 5, 4, -7.5), cyl(5.9, 5.9, .6, '#eef1f6', 5, 7.7, -7.5), this.potSoup, ...this.potDrips,
      cyl(.8, .8, 16, '#d08a3a', -13, 8, -13), cyl(.8, .8, 16, '#d08a3a', -10.5, 8, -13), cyl(.7, .7, 14, '#b5532a', 15, 8, -13),
      box(8, 1.1, 1.1, '#d08a3a', -9, 11, -13), box(9, 5, 3, '#3f6fb5', -13, 2.5, -9), box(9.2, .4, 3.2, '#ffd23f', -13, 5.1, -9), box(8, .3, .3, '#ff6a00', 5, .3, -2, '#ff5a00'),
      spr('🍅', -15, 6.3, -9, 2), spr('🍅', -12.6, 6.3, -9, 2), spr('🧅', -10.4, 6.2, -9, 1.7), spr('🥫', 5, 4.4, -1.2, 3.2));
    add('gym',
      box(4, 10, .6, '#ffffff', 0, 9, -14.4), box(10, 6, .4, '#ffffff', 0, 11, -14.2), box(3, .3, 3, '#ff6a2a', 0, 9.5, -12.6),
      box(38, 1.2, 4, '#7a7a8a', 0, 1, -12.5), box(38, 1.2, 4, '#7a7a8a', 0, 2.2, -14), spr('🏀', 4, 1, -6, 1.6));
  }

  buildParticles() {
    const mk = (n, size, colors, additive) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(n * 3), 3));
      const col = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) { const c = new THREE.Color(colors[i % colors.length]); col.set([c.r, c.g, c.b], i * 3); }
      g.setAttribute('color', new THREE.BufferAttribute(col, 3));
      const p = new THREE.Points(g, new THREE.PointsMaterial({ size, vertexColors: true, transparent: true, depthWrite: false, blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending }));
      p.frustumCulled = false; p.visible = false; this.scene.add(p);
      const seeds = new Float32Array(n * 4); const r = rng(n * 7 + 3); for (let i = 0; i < n * 4; i++) seeds[i] = r();
      p.userData.seeds = seeds;
      return p;
    };
    this.parts = {
      confetti: mk(700, .32, ['#ff4f7b', '#ffd23f', '#3ee6a0', '#4fb3ff', '#b36bff', '#ffffff']),
      snow: mk(1600, .32, ['#ffffff']),
      sparks: mk(260, .16, ['#ffe27a', '#ffffff', '#7ad7ff'], true),
      fireworks: mk(8 * 70, 1.1, ['#ff4f7b', '#ffd23f', '#3ee6a0', '#4fb3ff', '#ffffff'], true),
    };
  }

  updateParticles(t, center) {
    for (const [k, p] of Object.entries(this.parts)) {
      if (!p.visible) continue;
      const pos = p.geometry.attributes.position, s = p.userData.seeds, n = pos.count;
      if (k === 'fireworks') {
        for (let b = 0; b < 8; b++) {
          const period = 2.6, tt = (t + b * .37) % period, cyc = Math.floor((t + b * .37) / period);
          const rr = rng(cyc * 31 + b * 7);
          const cx = center.x + (rr() - .5) * 90, cy = 28 + rr() * 30, cz = center.z - 40 - rr() * 50;
          const rad = 16 * (1 - Math.exp(-tt * 3)), vis = tt < 1.6;
          for (let i = 0; i < 70; i++) {
            const j = b * 70 + i, th = s[j * 4] * Math.PI * 2, ph = Math.acos(2 * s[j * 4 + 1] - 1);
            if (!vis) { pos.setXYZ(j, 0, -999, 0); continue; }
            pos.setXYZ(j, cx + rad * Math.sin(ph) * Math.cos(th), cy + rad * Math.cos(ph) - tt * tt * 3, cz + rad * Math.sin(ph) * Math.sin(th));
          }
        }
      } else {
        const box = k === 'snow' ? [140, 45, 140] : k === 'sparks' ? [30, 10, 24] : [46, 26, 46];
        const speed = k === 'snow' ? 2.4 : k === 'sparks' ? 6 : 4.5;
        for (let i = 0; i < n; i++) {
          let y = s[i * 4 + 1] * box[1] - (t * speed * (.6 + s[i * 4 + 3] * .8));
          if (k === 'sparks') y = s[i * 4 + 1] * box[1] + ((t * speed * (.6 + s[i * 4 + 3])) % box[1]);
          y = ((y % box[1]) + box[1]) % box[1];
          const sway = Math.sin(t * 1.3 + s[i * 4 + 3] * 20) * (k === 'snow' ? 1.2 : .8);
          pos.setXYZ(i, center.x + (s[i * 4] - .5) * box[0] + sway, y + (k === 'sparks' ? 0 : 0.5), center.z + (s[i * 4 + 2] - .5) * box[2]);
        }
      }
      pos.needsUpdate = true;
    }
  }

  applyEnv(bgName, beat) {
    const bg = BG[bgName] || BG.morning;
    const E = ENV[bg.env];
    this.env = bg.env; this.zone = bg.zone;
    this.skyMat.uniforms.top.value.set(E.top); this.skyMat.uniforms.bottom.value.set(E.bottom);
    this.scene.fog.color.set(E.fog);
    this.scene.fog.near = bg.zone === 'room' ? 200 : 60; this.scene.fog.far = bg.zone === 'room' ? 900 : 430;
    this.sun.color.set(E.sun); this.sun.intensity = E.sunI;
    this.sunDir = new THREE.Vector3(...E.sunDir).normalize();
    this.hemi.color.set(E.hemi[0]); this.hemi.groundColor.set(E.hemi[1]); this.hemi.intensity = E.hemi[2];
    this.bldMat.emissiveIntensity = E.win; this.bldMat.emissive.set(E.winCol);
    this.groundMat.color.set(E.ground);
    const night = !!E.stars;
    this.roadMat.color.set(E.snow ? '#b9c2d0' : night ? '#2c2f38' : '#4a4e58');
    this.plazaMat.color.set(E.snow ? '#f4f8ff' : E.tile || '#ffffff');
    this.grassMat.color.set(E.snow ? '#eef4ff' : night ? '#2f5a34' : '#62b84a');
    this.snowCaps.visible = !!E.snow;
    this.clouds.visible = !!E.clouds;
    this.clouds.material.emissive.set(bg.env === 'sunset' ? '#ff9db0' : '#dfeeff'); this.clouds.material.emissiveIntensity = bg.env === 'sunset' ? .62 : bg.env === 'vivid' ? .55 : .3;
    this.clouds.material.color.set(bg.env === 'dawn' ? '#ffd6c0' : bg.env === 'sunset' ? '#ffc3a6' : '#ffffff');
    this.stars.visible = night; this.moon.visible = night;
    this.pools.visible = !!E.lamps; this.lampHeadMat.color.set(E.lamps ? '#fff0c0' : '#555a66');
    this.beams.visible = !!E.beams; this.disco.visible = !!E.beams;
    this.neon.visible = !!E.stars; this.neon.material.color.set(E.neon ? '#ffffff' : '#777777');
    this.transMat.emissiveIntensity = bgName === 'station' ? .0 : 0;
    this.bikes.visible = bg.zone === 'station' && !!(beat && beat.bikes !== false);
    this.room.visible = bg.zone === 'room';
    for (const [k, g] of Object.entries(this.roomSets)) g.visible = k === bg.room;
    if (bg.room) { const R = ROOMS[bg.room]; this.roomWall.color.set(R.wall); this.roomFloor.color.set(R.floor); }
    for (const p of Object.values(this.parts)) p.visible = false;
    const pk = (beat && beat.particles) || (E.snow ? 'snow' : E.beams ? 'confetti' : E.fireworks ? 'fireworks' : bgName === 'station' ? 'sparks' : null);
    if (pk && this.parts[pk]) this.parts[pk].visible = true;
    if (beat && beat.energy === 'happy' && pk !== 'confetti') this.parts.confetti.visible = true;
    this.exposure = E.exposure;
    const keyI = { vivid: .55, sunset: .9, dusk: 1.5, day: .7, dawn: .9, snow: .5, night: 1.9, party: 1.9, gaming: 1.9, blackout: 1.4, snow_night: 1.6, firework_night: 1.9, interior: .6 };
    this.key.intensity = keyI[bg.env] ?? 1;
    this.key.color.set(E.stars ? '#dfe6ff' : '#fff6ea');
    return ZONES[bg.zone];
  }

  update(t, stage, camPos, look) {
    this.sky.position.copy(camPos);
    this.key.position.copy(camPos).add(new THREE.Vector3(3, 6, 0));
    this.key.target.position.copy(look || stage);
    this.sun.position.copy(stage).addScaledVector(this.sunDir, 120);
    this.sun.target.position.copy(stage);
    if (this.beams.visible) this.beams.children.forEach((b, i) => { b.rotation.z = Math.sin(t * 1.2 + i * 1.7) * .5; b.rotation.x = Math.cos(t * .9 + i) * .3; });
    if (this.disco.visible) this.disco.rotation.y = t * 1.5;
    if (this.bikes.visible) this.bikes.children.forEach((b, i) => { b.children[4].rotation.x = t * 12 + i; });
    this.updateParticles(t, stage);
  }
}
