import * as THREE from 'three';
import { FullScreenQuad } from '../vendor/jsm/postprocessing/Pass.js';
import { U, SKY } from './materials.js';

// Atmosfär: Rayleigh + Mie + ozon integreras till en liten uppslagstextur när solhöjden ändras.
const LUT = /* glsl */`
uniform float uAlt; varying vec2 vUv;
const float R = 6360e3, T = 6440e3; const vec3 bR = vec3(5.8, 13.5, 33.1) * 1e-6, bO = vec3(.65, 1.88, .085) * 1e-6; const float bM = 5e-6;
vec2 hit(vec3 o, vec3 d, float r){ float b = dot(o, d), c = dot(o, o) - r * r, h = b * b - c; if (h < 0.) return vec2(1e9, -1e9); h = sqrt(h); return vec2(-b - h, -b + h); }
vec3 dens(float h){ return vec3(exp(-h / 8000.), exp(-h / 1200.), max(0., 1. - abs(h - 25000.) / 15000.)); }
vec3 ext(vec3 od){ return exp(-(bR * od.x + bM * 1.1 * od.y + bO * od.z)); }
void main(){
  float az = vUv.x * 3.14159265, e = (vUv.y - .5) * 2.; e = sign(e) * e * e * 1.5707963; vec3 d = vec3(cos(az) * cos(e), sin(e), sin(az) * cos(e)), s = vec3(cos(uAlt), sin(uAlt), 0.), o = vec3(0., R + 120., 0.);
  float tm = hit(o, d, T).y; vec2 g = hit(o, d, R); if (g.x > 0.) tm = g.x;
  float mu = dot(d, s), pR = .0596831 * (1. + mu * mu), gg = .76, pM = .1193662 * (1. - gg * gg) * (1. + mu * mu) / ((2. + gg * gg) * pow(1. + gg * gg - 2. * gg * mu, 1.5));
  vec3 od = vec3(0.), LR = vec3(0.), LM = vec3(0.), MS = vec3(0.); float pt = 0.;
  for (int i = 0; i < 28; i++) {
    float t = tm * pow((float(i) + 1.) / 28., 2.), dt = t - pt; vec3 p = o + d * (pt + t) * .5; pt = t; float h = length(p) - R; vec3 q = dens(h) * dt; od += q;
    vec3 ms = ext(od) * (q.x * bR + q.y * bM) * smoothstep(-.14, .25, dot(normalize(p), s)); MS += ms;
    vec2 gs = hit(p, s, R); if (gs.x > 0. && gs.x < 1e8) continue;
    float ts = hit(p, s, T).y / 8.; vec3 os = vec3(0.); for (int j = 0; j < 8; j++) os += dens(length(p + s * (float(j) + .5) * ts) - R) * ts;
    vec3 a = ext(od + os); LR += a * q.x; LM += a * q.y;
  }
  gl_FragColor = vec4(20. * (LR * bR * pR + LM * bM * pM) + MS * vec3(.30, .36, .46) * smoothstep(-.12, .2, sin(uAlt)), 1.);
}`;
const VERT = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }';

const DOME = /* glsl */`
${SKY}
uniform mat3 uStars; uniform vec3 uMoonDir; uniform float uMoonLight, uDisk, uSteps, uExtRain, uExposeStars; varying vec3 vDir;
float h31(vec3 p){ p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
vec3 stars(vec3 d){
  vec3 c = vec3(0.), q = uStars * d; for (int k = 0; k < 2; k++) { float S = k == 0 ? 90. : 190.; vec3 p = q * S, i = floor(p); float h = h31(i + float(k) * 17.); if (h > .965) { vec3 f = fract(p) - .5 - (vec3(h31(i + 1.), h31(i + 2.), h31(i + 3.)) - .5) * .6; float m = pow(h31(i + 5.), 6.) * 2.6 + .12; c += mix(vec3(1., .8, .6), vec3(.7, .85, 1.), h31(i + 9.)) * m * smoothstep(.16, .0, length(f)); } }
  float b = abs(dot(q, normalize(vec3(.46, .87, .19)))); c += vec3(.035, .04, .055) * exp(-b * b * 22.) * texture2D(uNoise, q.xz * .9).r; return c;
}
void main(){
  vec3 d = normalize(vDir); vec3 c = skyBase(d); float up = smoothstep(-.01, .08, d.y), clearA = 1. - clamp(uOver, 0., 1.);
  c += stars(d) * uExposeStars * up * clearA;
  if (uDisk < .5 && d.y < 0.) c *= mix(1., .32, smoothstep(0., -.12, d.y));
  float md = dot(d, uMoonDir); if (md > .99985) { vec3 x = normalize(cross(uMoonDir, vec3(0., 1., 0.))), y = cross(x, uMoonDir); vec2 q = vec2(dot(d, x), dot(d, y)) / .0165; float z = sqrt(max(0., 1. - dot(q, q))); vec3 n = x * q.x + y * q.y - uMoonDir * z; float l = max(dot(n, uSunDir), 0.), t = texture2D(uNoise, q * .22 + .4).r; c += vec3(.95, .93, .86) * (l * (.6 + .8 * t) * .30 + .002) * step(dot(q, q), 1.) * clearA * up; }
  c += vec3(.7, .75, .8) * uMoonLight * pow(max(md, 0.), 900.) * .04 * clearA;
  float mu = dot(d, uSunDir), sd = smoothstep(.99994, .99997, mu); c += uSunCol * (sd * 60. * uDisk + pow(max(mu, 0.), 1500.) * .8 * uDisk + pow(max(mu, 0.), 60.) * .06) * clearA;
  if (d.y > .02 && uCloud > .02) {                 // volymetriska moln
    vec3 day = uSunCol * .19, amb = mix(skyBase(vec3(0., 1., 0.)), skyBase(normalize(vec3(d.x, .12, d.z))), .5) * .85 + uGray * .10; float ph = .55 + 1.6 * pow(max(mu, 0.), 12.) + .35 * pow(max(mu, 0.), 2.);
    float a0 = 1400. / d.y, a1 = 2500. / d.y; a1 = min(a1, a0 + 9000.); float st = (a1 - a0) / uSteps, jit = fract(52.98 * fract(dot(gl_FragCoord.xy, vec2(.0671, .00584)))) * .8; float T = 1.; vec3 L = vec3(0.);
    for (float i = 0.; i < uSteps; i++) {
      vec3 p = cameraPosition * vec3(1., 0., 1.) + d * (a0 + st * (i + jit)); float h = clamp((p.y - 1400.) / 1100., 0., 1.); float w = texture2D(uNoise, p.xz / 5200. + vec2(h * .16, -h * .11) + uCloudOff * 2.).r * .6 + texture2D(uNoise, p.xz / 1500. + vec2(-h * .3, h * .37)).r * .4; float k = cover(p.xz + (w - .5) * 900.) + (w - .52) * 1.7 - h * h * .8 - smoothstep(.16, .0, h) * .5;
      if (k > .0) { float s = clamp(k * 2.2, 0., 1.) * st * .0042; float o = clamp(cover(p.xz + uSunDir.xz * 420.) - h * .5, 0., 1.); vec3 e = day * ph * exp(-o * (1.9 + uCloud * 2.)) + amb * (.45 + .55 * h); float a = 1. - exp(-s); L += e * a * T; T *= 1. - a; if (T < .03) break; }
    }
    float f = smoothstep(.02, .2, d.y); c = mix(c, c * T + L, f * (1. - .85 * clamp(uOver, 0., 1.)));
  }
  gl_FragColor = vec4(max(c, 0.), 1.);
}`;

export class Sky {
  constructor(renderer) {
    this.r = renderer; this.rt = new THREE.WebGLRenderTarget(128, 128, { type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: false }); U.uLut.value = this.rt.texture; this.uAlt = { value: 0 };
    this.q = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: { uAlt: this.uAlt }, vertexShader: VERT, fragmentShader: LUT, depthTest: false, depthWrite: false }));
    const dome = disk => { const m = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 24), new THREE.ShaderMaterial({ uniforms: { ...U, uDisk: { value: disk }, uExposeStars: { value: 0 } }, side: THREE.BackSide, depthWrite: false, depthTest: true, vertexShader: 'varying vec3 vDir; void main(){ vDir = position; vec4 p = projectionMatrix * mat4(mat3(viewMatrix)) * vec4(position, 1.); gl_Position = p.xyww; }', fragmentShader: DOME })); m.frustumCulled = false; m.renderOrder = 50; return m; };
    this.dome = dome(1); this.envScene = new THREE.Scene(); this.envDome = dome(0); this.envScene.add(this.envDome); this.pm = new THREE.PMREMGenerator(renderer); this.alt = null; this.key = ''; this.env = null;
  }
  update(alt, stars) {
    if (this.alt === null || Math.abs(alt - this.alt) > .0012) { this.alt = alt; this.uAlt.value = alt; const o = this.r.getRenderTarget(); this.r.setRenderTarget(this.rt); this.q.render(this.r); this.r.setRenderTarget(o); }
    this.dome.material.uniforms.uExposeStars.value = stars;
  }
  /** Ny omgivningskarta när ljuset ändrats märkbart. */
  environment(scene, key, now) {
    if (key === this.key || now - (this.t || -9) < .7) return; this.key = key; this.t = now;
    const old = this.env; this.env = this.pm.fromScene(this.envScene, 0, .1, 10); scene.environment = this.env.texture; old?.dispose();
  }
}
/** Solens färg efter vägen genom atmosfären. alt i radianer. */
export function sunColor(alt) {
  const s = Math.sin(alt), z = Math.max(s, -.02), m = 1 / (z + .15 * Math.pow(Math.max(93.885 - (90 - Math.asin(z) * 57.3), .5) * 1, -1.253)), am = Math.min(Math.max(m, 1), 38), v = Math.max(0, Math.min(1, (s + .018) / .03));
  return [.050, .112, .265].map((k, i) => 6.2 * Math.exp(-(k * .92 + .022) * am) * v);
}
