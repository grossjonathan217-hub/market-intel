// 2.5D-Fotos: jedes Foto + Tiefenkarte wird mit einer virtuellen Kamera „durchflogen" (Parallax), dazu Übergänge
// mit Bewegungsunschärfe (Wischschwenk), Zoom-Unschärfe und Überblendung. Ein WebGL-Canvas, deterministisch.
// const P = await Parallax(canvas, ['bett', ...], 'bilder/');  P.zeige([{name, kam:[x,y], zoom, fokus, staerke, x, y, alpha, mblur:[x,y], rblur, hell, satt}], t)
import * as THREE from 'three';

export async function Parallax(canvas, namen, pfad = 'bilder/') {
  const W = canvas.width, H = canvas.height;
  const r = new THREE.WebGLRenderer({canvas, antialias: false, alpha: true, preserveDrawingBuffer: true});
  r.setPixelRatio(1); r.setSize(W, H, false); r.outputColorSpace = THREE.SRGBColorSpace;
  const sc = new THREE.Scene(), cam = new THREE.OrthographicCamera(-.5, .5, .5, -.5, 0, 10);
  const lade = url => new Promise(res => new THREE.TextureLoader().load(url, t => { t.colorSpace = url.includes('tiefe_') ? THREE.NoColorSpace : THREE.SRGBColorSpace;
    t.minFilter = THREE.LinearFilter; t.generateMipmaps = false; t.wrapS = t.wrapT = THREE.MirroredRepeatWrapping; res(t); }));
  const vert = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2.0, 0.0, 1.0); }`;
  const frag = `
    precision highp float; varying vec2 vUv;
    uniform sampler2D bild, tiefe; uniform vec2 deckung, kam, versatz, mblur; uniform float zoom, fokus, staerke, alpha, rblur, hell, satt;
    vec3 probe(vec2 uv){
      uv = (uv - .5) / zoom * deckung + .5;
      vec2 q = uv;
      for (int i = 0; i < 5; i++) { float d = texture2D(tiefe, q).r; q = uv - kam * (d - fokus) * staerke; }
      return texture2D(bild, q).rgb;
    }
    void main(){
      vec2 uv = vUv - versatz; vec3 c = vec3(0.0);
      if (length(mblur) + abs(rblur) < 1e-4) c = probe(uv);
      else { for (int i = 0; i < 16; i++) { float k = float(i) / 15.0 - .5; c += probe(uv + mblur * k + (uv - .5) * rblur * k); } c /= 16.0; } float g = dot(c, vec3(.299, .587, .114)); c = mix(vec3(g), c, satt) * hell;
      float drin = step(0.0, uv.x) * step(uv.x, 1.0) * step(0.0, uv.y) * step(uv.y, 1.0);
      gl_FragColor = vec4(c, alpha * drin);
    }`;
  const ebenen = {};
  for (const n of namen) {
    const [b, t] = await Promise.all([lade(`${pfad}foto_${n}.jpg`), lade(`${pfad}tiefe_${n}.png`)]);
    const bildA = b.image.width / b.image.height, ziel = W / H;  // „cover": Ausschnitt passend zum Hochformat
    const deckung = bildA > ziel ? new THREE.Vector2(ziel / bildA, 1) : new THREE.Vector2(1, bildA / ziel);
    const m = new THREE.ShaderMaterial({vertexShader: vert, fragmentShader: frag, transparent: true, depthTest: false, depthWrite: false,
      uniforms: {bild: {value: b}, tiefe: {value: t}, deckung: {value: deckung}, kam: {value: new THREE.Vector2()}, versatz: {value: new THREE.Vector2()},
        mblur: {value: new THREE.Vector2()}, zoom: {value: 1}, fokus: {value: .5}, staerke: {value: .06}, alpha: {value: 1}, rblur: {value: 0}, hell: {value: 1}, satt: {value: 1}}});
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), m); mesh.visible = false; sc.add(mesh); ebenen[n] = mesh;
  }
  function zeige(liste) {
    for (const e of Object.values(ebenen)) e.visible = false;
    liste.forEach((p, i) => { const e = ebenen[p.name]; if (!e) return; const u = e.material.uniforms; e.visible = true; e.renderOrder = i;
      u.kam.value.set(...(p.kam || [0, 0])); u.versatz.value.set(p.x || 0, p.y || 0); u.mblur.value.set(...(p.mblur || [0, 0]));
      u.zoom.value = p.zoom ?? 1.08; u.fokus.value = p.fokus ?? .5; u.staerke.value = p.staerke ?? .06; u.alpha.value = p.alpha ?? 1;
      u.rblur.value = p.rblur || 0; u.hell.value = p.hell ?? 1; u.satt.value = p.satt ?? 1; });
    r.render(sc, cam);
  }
  return {zeige};
}
