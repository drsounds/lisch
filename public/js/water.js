import * as THREE from 'three';
import { U, SKY } from './materials.js';

const FRAG = /* glsl */`
${SKY}
uniform float uIce, uSnow, uRain, uWind, uNight, uPlanar, uRiver, uExtRain; uniform sampler2D uMirror, uLamps; uniform mat4 uMirrorM; uniform vec4 uWorld; varying vec3 vWP;
float h21(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
void main(){
  vec3 V = vWP - cameraPosition; float D = length(V); V /= D; vec2 p = vWP.xz; float t = uTime * (uRiver > .5 ? .5 : 1.);
  float amp = (uRiver > .5 ? .10 : .16) * (.35 + .65 * uWind), fd = 1. / (1. + D * .007);
  vec2 n = (texture2D(uNoise, p * .011 + t * vec2(.006, .004)).rg - .5) * .45 + (texture2D(uNoise, p * .047 - t * vec2(.011, -.013)).gr - .5) + (texture2D(uNoise, p * .17 + t * vec2(-.03, .021)).gr - .5) * .7 + (texture2D(uNoise, p * .61 + t * vec2(.05, .06)).rg - .5) * .35 * smoothstep(120., 10., D);
  n -= vec2(dot(n, vec2(0.))); vec3 N = normalize(vec3(n.x * amp * fd * 1.6, 1., n.y * amp * fd * 1.6));
  if (uRain > 0. && D < 70.) { for (int k = 0; k < 2; k++) { vec2 q = p * (1.7 + float(k) * 1.1), i = floor(q), f = fract(q) - .5; float tt = fract(uTime * 1.1 + h21(i + float(k) * 9.)), r = length(f); N.xz += f / max(r, .03) * sin((r - tt * .5) * 45.) * smoothstep(.09, 0., abs(r - tt * .5)) * (1. - tt) * .35 * uRain * smoothstep(70., 15., D); } N = normalize(N); }
  float c = max(dot(-V, N), .02), F = .02 + .98 * pow(1. - c, 5.); vec3 Rr = reflect(V, N); Rr.y = abs(Rr.y) + .004; vec3 sky = skyBase(normalize(Rr)); { float k = Rr.y > .03 ? cover(vWP.xz + Rr.xz / Rr.y * 1700.) * (1. - uOver) * smoothstep(.03, .2, Rr.y) : 0.; sky = mix(sky, uSunCol * .16 + uGray * .35, k * .8); }
  if (uPlanar > .5) { vec4 m = uMirrorM * vec4(vWP, 1.); vec2 q = m.xy / m.w + N.xz * vec2(.8, .5) / (1. + D * .02); vec4 r = texture2D(uMirror, clamp(q, .002, .998)); sky = mix(sky, r.rgb, r.a); }
  vec3 irr = uSunCol * max(uSunDir.y, 0.) * .32 * (1. - .9 * uOver) + skyBase(vec3(0., 1., 0.)) * .9; vec3 deep = (uRiver > .5 ? vec3(.040, .038, .018) : vec3(.012, .036, .036)) * irr; 
  vec3 H = normalize(uSunDir - V); float gl = pow(max(dot(N, H), 0.), 900.) * 45. + pow(max(dot(N, H), 0.), 120.) * .9; vec3 col = mix(deep, sky, F) + uSunCol * gl * F * 1.6 * (1. - clamp(uOver, 0., 1.)) * smoothstep(-.02, .03, uSunDir.y);
  col += vec3(1., .66, .34) * texture2D(uLamps, (p + N.xz * 60. - uWorld.xy) / uWorld.z).r * uNight * .05;
  float ice = smoothstep(.0, .25, uIce - .3 + (texture2D(uNoise, p * .0013).r - .5) * .9) * step(.01, uIce); if (uRiver > .5) ice *= .55 * smoothstep(.5, .62, texture2D(uNoise, p * .02).r + uIce * .12);
  if (ice > 0.) { float a = texture2D(uNoise, p * .02).r, b = texture2D(uNoise, p * .19).g, cr = smoothstep(.012, 0., abs(texture2D(uNoise, p * .006).g - .5)); vec3 alb = mix(vec3(.27, .36, .40), vec3(.80, .85, .91), clamp(smoothstep(.38, .62, a * .6 + b * .4) * .55 + uSnow * .6, 0., 1.)) * (1. - .3 * cr); vec3 ic = alb * irr * 1.0 + sky * F * .35; col = mix(col, ic, ice); }
  gl_FragColor = vec4(applyFog(col, vWP, cameraPosition), 1.);
}`;

export function waterMaterial(river, mirror) {
  return new THREE.ShaderMaterial({ uniforms: { ...U, uRiver: { value: river ? 1 : 0 }, uPlanar: mirror.on, uMirror: mirror.tex, uMirrorM: mirror.mat }, vertexShader: 'varying vec3 vWP; void main(){ vec4 w = modelMatrix * vec4(position, 1.); vWP = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }', fragmentShader: FRAG, side: THREE.DoubleSide });
}

/** Plan spegling i sjöns yta (y = 0), halv upplösning. */
export class Mirror {
  constructor() { this.rt = new THREE.WebGLRenderTarget(8, 8, { type: THREE.HalfFloatType }); this.cam = new THREE.PerspectiveCamera(); this.on = { value: 0 }; this.tex = { value: this.rt.texture }; this.mat = { value: new THREE.Matrix4() }; this.plane = new THREE.Plane(); this.v4 = new THREE.Vector4(); }
  size(w, h) { this.rt.setSize(Math.max(8, w >> 1), Math.max(8, h >> 1)); }
  render(r, scene, cam, hide) {
    const m = this.cam; m.copy(cam, false); cam.updateMatrixWorld(); const R = new THREE.Matrix4().makeScale(1, -1, 1);
    m.matrixAutoUpdate = false; m.matrixWorldAutoUpdate = false; m.matrixWorld.multiplyMatrices(R, cam.matrixWorld).multiply(new THREE.Matrix4().makeScale(1, -1, 1)); m.matrixWorldInverse.copy(m.matrixWorld).invert(); m.projectionMatrix.copy(cam.projectionMatrix);
    // snett klipplan vid vattenytan
    const p = this.plane.set(new THREE.Vector3(0, 1, 0), .05).applyMatrix4(m.matrixWorldInverse), c = this.v4.set(p.normal.x, p.normal.y, p.normal.z, p.constant), P = m.projectionMatrix, e = P.elements;
    const q = new THREE.Vector4((Math.sign(c.x) + e[8]) / e[0], (Math.sign(c.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14]); c.multiplyScalar(2 / c.dot(q)); e[2] = c.x; e[6] = c.y; e[10] = c.z + 1; e[14] = c.w; m.projectionMatrixInverse.copy(P).invert();
    this.mat.value.set(.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5, 0, 0, 0, 1).multiply(cam.projectionMatrix).multiply(m.matrixWorldInverse);
    const vis = hide.map(o => o.visible); hide.forEach(o => o.visible = false); const su = r.shadowMap.autoUpdate; r.shadowMap.autoUpdate = false; r.setRenderTarget(this.rt); r.clear(); r.render(scene, m); r.setRenderTarget(null); r.shadowMap.autoUpdate = su; hide.forEach((o, i) => o.visible = vis[i]); this.on.value = 1;
  }
}
