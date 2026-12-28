// "Blox" style: the look of block-building online games, in an original take.
// - every upward-facing world surface gets studs (computed in the shader from world position,
//   so any size works and studs fade out at a distance instead of shimmering)
// - glossy toy-plastic materials with a soft studio reflection
// - floating name tags over every character and white chat bubbles for spoken lines
import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const STUD_VERT_DECL = 'varying vec3 vBW; varying vec3 vBN;\n';
const STUD_FRAG = `
  {
    vec3 n = normalize(vBN);
    float up = smoothstep(.55, .9, n.y);
    vec2 p = vBW.xz / uStud;
    vec2 g = fract(p) - .5; float r = length(g);
    float fw = fwidth(p.x) + fwidth(p.y);
    float near = 1. - smoothstep(.12, .35, fw);
    float disc = 1. - smoothstep(.27, .27 + fw * 1.5 + .01, r);
    float rim = smoothstep(.21, .27, r) * disc;
    float lit = dot(g / max(r, 1e-3), vec2(-.7071, -.7071));
    float k = 1. + rim * .22 * lit - (1. - disc) * .035 + disc * .03;
    // seam between plates every 4 studs
    vec2 sp = abs(fract(vBW.xz / (uStud * 4.)) - .5);
    float seam = smoothstep(.494, .5, max(sp.x, sp.y));
    k -= seam * .12;
    diffuseColor.rgb *= mix(1., k, up * near);
  }
`;

const studded = new WeakSet();
export function addStuds(m, size = 1) {
  if (studded.has(m)) return;
  studded.add(m);
  m.onBeforeCompile = sh => {
    sh.uniforms.uStud = { value: size };
    sh.vertexShader = STUD_VERT_DECL + sh.vertexShader.replace('#include <worldpos_vertex>',
      '#include <worldpos_vertex>\n vec4 bp = vec4(transformed, 1.);\n#ifdef USE_INSTANCING\n bp = instanceMatrix * bp;\n#endif\n vBW = (modelMatrix * bp).xyz; vBN = normalize(mat3(modelMatrix) * objectNormal);');
    sh.fragmentShader = 'uniform float uStud;\n' + STUD_VERT_DECL + sh.fragmentShader.replace('#include <color_fragment>', '#include <color_fragment>\n' + STUD_FRAG);
  };
  m.customProgramCacheKey = () => 'stud' + size;
  m.needsUpdate = true;
}

export function applyBlox(scene, renderer, world, skip) {
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture;
  scene.environmentIntensity = .12;
  const seen = new Set();
  scene.traverse(o => {
    if (!o.isMesh || skip.has(o)) return;
    for (const m of [].concat(o.material)) {
      if (!m || seen.has(m) || !m.isMeshStandardMaterial) continue;
      seen.add(m);
      const glossy = m.roughness < .3;
      if (m.metalness < .9) { m.metalness = 0; m.roughness = Math.min(m.roughness, .42); }
      if (!m.transparent && !glossy && o !== world.sky) addStuds(m, 1);
    }
  });
}

// a soft light edge around characters and balloons separates them from the background
export const RIM = { value: new THREE.Color('#000000') };
export function addRim(m) {
  if (studded.has(m)) return;
  studded.add(m);
  m.onBeforeCompile = sh => {
    sh.uniforms.uRim = RIM;
    sh.fragmentShader = 'uniform vec3 uRim;\n' + sh.fragmentShader.replace('#include <opaque_fragment>', 'float rimF = pow(1. - saturate(dot(normal, normalize(vViewPosition))), 3.);\n outgoingLight += uRim * rimF * (.5 + .5 * smoothstep(-.2, .7, normal.y));\n#include <opaque_fragment>');
  };
  m.customProgramCacheKey = () => 'rim';
  m.needsUpdate = true;
}

// plastic look for characters (no studs, a bit glossier)
export function plasticAvatar(root) {
  root.traverse(o => {
    if (!o.isMesh) return;
    for (const m of [].concat(o.material)) if (m && m.isMeshStandardMaterial) { m.roughness = Math.min(m.roughness, .38); m.metalness = 0; addRim(m); }
  });
}

// ---------- name tags & chat bubbles (canvas sprites) ----------
const FONT = '"Fredoka", "Inter", sans-serif';

function spriteFromCanvas(c, worldH) {
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthWrite: false, transparent: true }));
  sp.scale.set(worldH * c.width / c.height, worldH, 1);
  sp.renderOrder = 10; sp.userData.nc = true;
  return sp;
}

export function nameTag(text, color = '#ffffff') {
  const c = document.createElement('canvas'), g = c.getContext('2d');
  g.font = `600 56px ${FONT}`;
  c.width = Math.ceil(g.measureText(text).width) + 40; c.height = 80;
  g.font = `600 56px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.lineWidth = 10; g.strokeStyle = 'rgba(0,0,0,.75)'; g.lineJoin = 'round';
  g.strokeText(text, c.width / 2, 42); g.fillStyle = color; g.fillText(text, c.width / 2, 42);
  return spriteFromCanvas(c, .62);
}

// funny game-style usernames for the townspeople
const A = ['Pixel', 'Noob', 'Builder', 'Turbo', 'Cookie', 'Bacon', 'Lava', 'Robo', 'Ninja', 'Taco', 'Brick', 'Disco', 'Sneaky', 'Mega', 'Cozy', 'Epic', 'Sleepy', 'Waffle'];
const B = ['Master', 'Kid', 'Gamer', 'Pro', 'Boss', 'Chef', 'Hero', 'Dude', 'Wizard', 'King', 'Queen', 'Fan', 'Lord', 'Duck'];
export function username(r) {
  const a = A[Math.floor(r() * A.length)], b = B[Math.floor(r() * B.length)], n = Math.floor(r() * 999);
  const f = r();
  return f < .3 ? `xX_${a}${b}_Xx` : f < .6 ? `${a}${b}${n}` : `${a}_${b}${n % 100}`;
}
