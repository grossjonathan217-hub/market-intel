// Film-look post processing (all in the shader, deterministic per frame):
//   ambient occlusion (soft contact shadows) -> depth of field (blurred background in close shots)
//   -> glow of bright things (lava, lamps, windows) -> tone mapping and a light colour grade.
import * as THREE from 'three';

const VERT = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }';
const DEPTH = `
  uniform sampler2D tDepth; uniform float near, far;
  float viewZ(vec2 uv){ float d = texture2D(tDepth, uv).x; return near * far / (far - d * (far - near)); }`;

export class Post {
  constructor(renderer, w, h) {
    this.r = renderer; this.w = w; this.h = h;
    this.main = new THREE.WebGLRenderTarget(w, h, { samples: 4, type: THREE.HalfFloatType });
    this.main.depthTexture = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
    const small = (k, type = THREE.UnsignedByteType) => new THREE.WebGLRenderTarget(Math.round(w / k), Math.round(h / k), { type, depthBuffer: false });
    this.aoA = small(2); this.aoB = small(2); this.glowA = small(4, THREE.HalfFloatType); this.glowB = small(4, THREE.HalfFloatType);
    this.scene = new THREE.Scene(); this.cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); this.quad.frustumCulled = false; this.scene.add(this.quad);
    const M = (uniforms, fragmentShader, toneMapped = false) => new THREE.ShaderMaterial({ uniforms, vertexShader: VERT, fragmentShader: 'varying vec2 vUv;\n' + fragmentShader, depthTest: false, depthWrite: false, toneMapped });
    const D = () => ({ tDepth: { value: this.main.depthTexture }, near: { value: .1 }, far: { value: 2000 } });

    this.aoM = M({ ...D(), tanF: { value: new THREE.Vector2() }, res: { value: new THREE.Vector2(this.aoA.width, this.aoA.height) } }, `${DEPTH}
      uniform vec2 tanF, res;
      vec3 P(vec2 uv){ float z = viewZ(uv); return vec3((uv * 2. - 1.) * tanF * z, -z); }
      void main(){
        vec3 p = P(vUv); float z = -p.z;
        if (z > 160.) { gl_FragColor = vec4(1.); return; }
        vec2 px = 1. / res;
        // normal from the nearer neighbour on each axis: no halos on edges
        vec3 r = P(vUv + vec2(px.x, 0.)) - p, l = p - P(vUv - vec2(px.x, 0.)), u = P(vUv + vec2(0., px.y)) - p, d = p - P(vUv - vec2(0., px.y));
        vec3 n = normalize(cross(abs(r.z) < abs(l.z) ? r : l, abs(u.z) < abs(d.z) ? u : d));
        float R = 1.5, sr = min(.16, R / (z * tanF.y * 2.)), occ = 0.;
        float a0 = 6.2832 * fract(52.9829189 * fract(dot(floor(gl_FragCoord.xy), vec2(.06711056, .00583715))));
        for (int i = 0; i < 14; i++) {
          float k = (float(i) + .5) / 14., a = a0 + float(i) * 2.39996;
          vec2 o = vec2(cos(a) * res.y / res.x, sin(a)) * sr * k;
          vec3 v = P(vUv + o) - p; float vv = dot(v, v);
          occ += max(0., dot(v, n) - .035 * (1. + z * .03)) / (vv + .06) * step(vv, R * R * 1.6);
        }
        float ao = clamp(1. - occ * 2. / 14. * .85, 0., 1.);
        gl_FragColor = vec4(mix(ao, 1., smoothstep(70., 160., z)), clamp(z / 200., 0., 1.), 0., 1.);
      }`);
    this.blurM = M({ t: { value: null }, dir: { value: new THREE.Vector2() } }, `
      uniform sampler2D t; uniform vec2 dir;
      void main(){ vec2 c = texture2D(t, vUv).xy; float s = c.x, w = 1.;
        for (int i = -4; i <= 4; i++) { if (i == 0) continue; vec2 q = texture2D(t, vUv + dir * float(i)).xy; float k = exp(-float(i * i) / 9.) * step(abs(q.y - c.y), .006 + c.y * .04); s += q.x * k; w += k; }
        gl_FragColor = vec4(s / w, c.y, 0., 1.); }`);
    this.brightM = M({ t: { value: this.main.texture }, thr: { value: 1 } }, `
      uniform sampler2D t; uniform float thr;
      void main(){ vec3 c = min(texture2D(t, vUv).rgb, vec3(4.)); float m = max(c.r, max(c.g, c.b)); gl_FragColor = vec4(c * smoothstep(thr, thr * 1.7, m), 1.); }`);
    this.glowM = M({ t: { value: null }, dir: { value: new THREE.Vector2() } }, `
      uniform sampler2D t; uniform vec2 dir;
      void main(){ vec3 s = vec3(0.); float w = 0.; for (int i = -8; i <= 8; i++) { float k = exp(-float(i * i) / 26.); s += texture2D(t, vUv + dir * float(i) * 1.5).rgb * k; w += k; } gl_FragColor = vec4(s / w, 1.); }`);
    this.finM = M({ ...D(), t: { value: this.main.texture }, ao: { value: this.aoA.texture }, glow: { value: this.glowA.texture }, focus: { value: 10 }, blur: { value: 0 }, glowK: { value: .3 }, sat: { value: 1.08 },
      px: { value: new THREE.Vector2(1 / w, 1 / h) } }, `${DEPTH}
      uniform sampler2D t, ao, glow; uniform float focus, blur, glowK, sat; uniform vec2 px;
      float coc(float z){ float c = (1. / focus - 1. / z) * focus; return clamp(c > 0. ? (c - .16) * 1.5 : (-c - .45) * .6, 0., 1.) * blur; }
      vec3 shade(vec2 uv){ float a = texture2D(ao, uv).x; vec3 c = texture2D(t, uv).rgb; float lum = max(c.r, max(c.g, c.b)); a = mix(a, 1., smoothstep(1., 1.8, lum)); return c * mix(vec3(.16, .13, .26), vec3(1.), a); }
      void main(){
        float z = viewZ(vUv), c0 = coc(z);
        vec3 s = shade(vUv); float w = 1.;
        if (blur > .5) {
          float a0 = 6.2832 * fract(52.9829189 * fract(dot(floor(gl_FragCoord.xy), vec2(.06711056, .00583715))));
          for (int i = 0; i < 26; i++) {
            float r = sqrt((float(i) + .5) / 26.) * blur, a = a0 * .15 + float(i) * 2.39996;
            if (r > max(c0, blur * .35) + 1.) break;
            vec2 q = vUv + vec2(cos(a), sin(a)) * r * px; float zq = viewZ(q), cq = coc(zq);
            float k = zq > z - .4 ? smoothstep(r - 1.5, r + .5, min(cq, zq > z ? c0 : cq)) : smoothstep(r - 1.5, r + .5, cq);  // sharp things never bleed into the blur
            s += shade(q) * k; w += k;
          }
        }
        s /= w;
        s += texture2D(glow, vUv).rgb * glowK;
        float l = dot(s, vec3(.2126, .7152, .0722)); s = max(mix(vec3(l), s, sat), 0.);
        gl_FragColor = vec4(s, 1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`, true);
  }

  pass(m, target) { this.quad.material = m; this.r.setRenderTarget(target); this.r.render(this.scene, this.cam); }

  // o: { focus: distance that is sharp, blur: pixels of background blur, glow }
  render(scene, camera, o) {
    const r = this.r;
    r.setRenderTarget(this.main); r.clear(); r.render(scene, camera);
    const ty = Math.tan(camera.fov * Math.PI / 360);
    this.aoM.uniforms.tanF.value.set(ty * camera.aspect, ty);
    for (const m of [this.aoM, this.finM]) { m.uniforms.near.value = camera.near; m.uniforms.far.value = camera.far; }
    this.pass(this.aoM, this.aoA);
    this.blurM.uniforms.t.value = this.aoA.texture; this.blurM.uniforms.dir.value.set(1 / this.aoA.width, 0); this.pass(this.blurM, this.aoB);
    this.blurM.uniforms.t.value = this.aoB.texture; this.blurM.uniforms.dir.value.set(0, 1 / this.aoA.height); this.pass(this.blurM, this.aoA);
    this.brightM.uniforms.thr.value = o.thr || 1.05; this.pass(this.brightM, this.glowA);
    this.glowM.uniforms.t.value = this.glowA.texture; this.glowM.uniforms.dir.value.set(1 / this.glowA.width, 0); this.pass(this.glowM, this.glowB);
    this.glowM.uniforms.t.value = this.glowB.texture; this.glowM.uniforms.dir.value.set(0, 1 / this.glowA.height); this.pass(this.glowM, this.glowA);
    const u = this.finM.uniforms; u.focus.value = o.focus; u.blur.value = o.blur; u.glowK.value = o.glow;
    this.pass(this.finM, null);
  }
}
