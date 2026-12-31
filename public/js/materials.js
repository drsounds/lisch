// Gemensamma uniforms och shadertillägg ovanpå three.js fysikaliska standardmaterial.
import * as THREE from 'three';

const v3 = () => new THREE.Vector3(), u = value => ({ value });
export const U = {
  uTime: u(0), uSunDir: u(new THREE.Vector3(0, 1, 0)), uSunCol: u(v3()), uLut: u(null), uOver: u(0), uGray: u(v3()), uNightSky: u(v3()), uHaze: u(1), uExtRain: u(0),
  uSnow: u(0), uWet: u(0), uRain: u(0), uLeaf: u(1), uAutumn: u(0), uSpring: u(0), uGreen: u(1), uIce: u(0), uNight: u(0), uLit: u(.5), uWind: u(1), uCloud: u(.3), uFlash: u(0),
  uCrop: u([v3(), v3(), v3(), v3()]), uGrass: u(null), uAsphalt: u(null), uDirt: u(null), uNoise: u(null), uMaskA: u(null), uMaskB: u(null), uLamps: u(null), uLeaves: u(null),
  uHeight: u(null), uWorld: u(new THREE.Vector4()), uNG: u(new THREE.Vector2()), uNear: u(120), uStars: u(new THREE.Matrix3()), uMoonDir: u(v3()), uMoonLight: u(0), uCloudOff: u(new THREE.Vector2()), uSteps: u(10)
};

export const SKY = /* glsl */`
uniform sampler2D uLut, uNoise; uniform vec3 uSunDir, uSunCol, uGray, uNightSky; uniform float uOver, uHaze, uTime, uCloud, uFlash; uniform vec2 uCloudOff;
vec3 skyBase(vec3 d){
  float az = 0.; vec2 a = d.xz, b = uSunDir.xz; float la = length(a), lb = length(b);
  if (la > 1e-4 && lb > 1e-4) az = acos(clamp(dot(a, b) / (la * lb), -1., 1.)) / 3.14159265;
  float el = max(asin(clamp(d.y, -1., 1.)) / 1.5707963, .011);
  vec3 c = texture2D(uLut, vec2(az * .992 + .004, .5 + .5 * sqrt(el))).rgb; c = mix(vec3(dot(c, vec3(.25, .6, .15))), c, .82);
  vec3 g = uGray * (.72 + .42 * max(d.y, 0.));
  return mix(c, g, clamp(uOver, 0., 1.)) + uNightSky * (1. - .5 * max(d.y, 0.)) + vec3(.5, .55, .7) * uFlash;
}
vec3 applyFog(vec3 c, vec3 p, vec3 eye){
  vec3 v = p - eye; float D = length(v); vec3 d = v / max(D, .001);
  float k = 3.2e-5 * uHaze, h = 1. / 900.; float ey = max(eye.y, 0.);
  float od = abs(d.y) > .001 ? k * exp(-ey * h) * (1. - exp(-D * d.y * h)) / (d.y * h) : k * exp(-ey * h) * D;
  float f = 1. - exp(-max(od, 0.));
  vec3 s = skyBase(normalize(vec3(d.x, max(abs(d.y) * .3, .015), d.z)));
  s += uSunCol * pow(max(dot(d, uSunDir), 0.), 10.) * .035 * (1. - clamp(uOver, 0., 1.));
  return mix(c, s, f);
}
float cover(vec2 p){           // täckning 0..1 på molnhöjd
  vec2 q = p / 14000. + uCloudOff; float a = texture2D(uNoise, q).r * .62 + texture2D(uNoise, q * 3.1 + .3).r * .26 + texture2D(uNoise, q * 9.3 + .7).g * .12;
  float t = mix(.72, .22, uCloud); return smoothstep(t, t + .17, a);
}`;

const COMMON = /* glsl */`
varying vec3 vWP; varying vec3 vWN;
uniform float uSnow, uWet, uRain, uLeaf, uAutumn, uSpring, uGreen, uIce, uNight, uLit, uWind; uniform sampler2D uLamps; uniform vec4 uWorld;
float h11(float p){ p = fract(p * .1031); p *= p + 33.33; p *= p + p; return fract(p); }
float h21(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
vec3 lin(vec3 c){ return pow(c, vec3(2.2)); }
vec2 wuv(vec2 p){ return (p - uWorld.xy) / uWorld.z; }
vec3 lampLight(vec3 p, vec3 n){ float l = texture2D(uLamps, wuv(p.xz)).r; return (1. - exp(-1.5 * l)) * .52 * uNight * vec3(1.0, .69, .39) * (.55 + .45 * max(n.y, 0.)); }
`;

/** Lägger till världsposition, dis, snö och gatljus i ett MeshStandardMaterial. */
export function patch(mat, { key, vHead = '', vBody = '', head = '', color = '', rough = '', normal = '', emissive = '', nofog = false, vNormal = '', uniforms = {}, lamps = true }) {
  mat.onBeforeCompile = s => {
    Object.assign(s.uniforms, U, uniforms);
    s.vertexShader = s.vertexShader.replace('#include <common>', `#include <common>\nvarying vec3 vWP; varying vec3 vWN;\n${vHead}`)
      .replace('#include <beginnormal_vertex>', `#include <beginnormal_vertex>\n${vNormal}`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>\n${vBody}`)
      .replace('#include <project_vertex>', `#include <project_vertex>
        { vec4 w = vec4(transformed, 1.);
        #ifdef USE_INSTANCING
          w = instanceMatrix * w;
        #endif
        vWP = (modelMatrix * w).xyz; vWN = inverseTransformDirection(transformedNormal, viewMatrix); }`);
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>\n${SKY}\n${COMMON}\n${head}`)
      .replace('#include <color_fragment>', `#include <color_fragment>\n vec3 N0 = normalize(vWN); float snowy = 0.; float puddle = 0.; vec3 bump = vec3(0.); vec3 emit = vec3(0.);\n${color}`)
      .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>\n${rough}`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>\n${normal}\n if (dot(bump, bump) > 0.) normal = normalize(normal + (viewMatrix * vec4(bump, 0.)).xyz);`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>\n${emissive}\n totalEmissiveRadiance += emit${lamps ? ' + diffuseColor.rgb * lampLight(vWP, N0)' : ''};`)
      .replace('#include <fog_fragment>', nofog ? '' : 'gl_FragColor.rgb = applyFog(gl_FragColor.rgb, vWP, cameraPosition);');
  };
  mat.customProgramCacheKey = () => key; return mat;
}
const std = o => new THREE.MeshStandardMaterial({ roughness: .9, metalness: 0, ...o });
const TILE = { vHead: 'attribute vec4 aCol; attribute float aSeed; varying vec4 vC; varying vec2 vT; varying float vS;', vBody: 'vC = aCol; vT = uv; vS = aSeed;', head: 'varying vec4 vC; varying vec2 vT; varying float vS;\n' };
const SNOWROOF = `{ float n = texture2D(uNoise, vWP.xz * .11).g; snowy = smoothstep(.25, .6, N0.y) * smoothstep(1. - uSnow - .12, 1. - uSnow + .12, n * .7 + .2) * step(.01, uSnow); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.82, .86, .92), snowy); }`;

const wall = patch(std({ side: THREE.DoubleSide }), {
  key: 'wall', ...TILE,
  head: TILE.head + /* glsl */`
  float gGlass; float gMetal; uniform float uHourA;
  float bx(vec2 f, vec2 a, vec2 b, vec2 w){ vec2 s = smoothstep(a - w, a + w, f) * (1. - smoothstep(b - w, b + w, f)); return s.x * s.y; }`,
  color: /* glsl */`{
    int K = int(vC.a + .5); vec3 base = lin(vC.rgb / 255.); float sd = vS * 7.31 + 3.; gGlass = 0.; gMetal = 0.;
    vec3 tg = normalize(vec3(-N0.z, 0., N0.x) + 1e-5); float hx = dot(vWP, tg), hy = vWP.y; vec2 fw = fwidth(vec2(hx, hy)) + 1e-4;
    float n1 = texture2D(uNoise, vec2(hx, hy) * .09).r, n2 = texture2D(uNoise, vec2(hx, hy) * .7).g;
    if (K < 5) base *= .82 + .36 * n1; base *= .93 + .14 * n2;
    if (K == 0) {                         // locklistpanel
      float p = abs(fract(hx / .19) - .5) * 2., w = fw.x / .19 * 2., k = clamp(1.4 - w, 0., 1.); float l = smoothstep(.7 - w, .7 + w, p);
      base *= mix(1., .72 + .34 * l, k); bump += tg * (smoothstep(.62, .7, p) - smoothstep(.74, .84, p)) * sign(fract(hx / .19) - .5) * .35 * k;
    } else if (K == 2) {                  // tegel i löpförband
      float r = floor(hy / .077); vec2 b = vec2(hx / .26 + .5 * mod(r, 2.), hy / .077), f = fract(b); vec2 w = fw / vec2(.26, .077);
      float k = clamp(1.3 - max(w.x, w.y) * 1.4, 0., 1.), m = bx(f, vec2(.035, .12), vec2(.965, .88), w * .7); base *= mix(1., .74 + .5 * h21(floor(b) + sd), k);
      base = mix(base, vec3(.42, .39, .35), (1. - m) * .75 * k + (1. - k) * .12);
    } else if (K == 3) {                  // korrugerad plåt
      float p = fract(hx / .28), k = clamp(1.3 - fw.x / .28 * 2., 0., 1.); base *= mix(1., .84 + .2 * smoothstep(.1, .3, p) * (1. - smoothstep(.6, .8, p)), k); bump += tg * (smoothstep(.0, .2, p) - smoothstep(.2, .3, p) - smoothstep(.6, .7, p) + smoothstep(.7, .9, p)) * .3 * k; gMetal = .25;
    } else if (K == 7) {                  // stenkaj
      float r = floor(hy / .45); vec2 b = vec2(hx / 1.1 + h11(r) * .7, hy / .45), f = fract(b); float m = bx(f, vec2(.015, .04), vec2(.985, .96), fw); base *= (.7 + .5 * h21(floor(b))) * mix(.45, 1., m); base *= smoothstep(-.6, .5, vWP.y) * .6 + .4;
    } else if (K == 6) {                  // tornur
      vec2 q = (vT - .5) * 2.; float r = length(q), a = atan(q.y, q.x), t = uHourA; base = vec3(.85); base = mix(base, vec3(.02), step(.88, r)); base = mix(base, vec3(.02), step(.72, r) * step(.9, abs(cos(a * 6.))) * step(r, .84));
      vec2 mh = vec2(sin(t * 6.2832), cos(t * 6.2832)), hh = vec2(sin(t * .5236), cos(t * .5236)); float dm = abs(q.x * mh.y - q.y * mh.x) + step(dot(q, mh), 0.), dh = abs(q.x * hh.y - q.y * hh.x) + step(dot(q, hh), 0.);
      base = mix(base, vec3(.01), step(dm, .035) * step(r, .7)); base = mix(base, vec3(.01), step(dh, .06) * step(r, .45)); emit += base * uNight * .12;
    }
    if (K < 5 && vT.x > -.5) {            // fönster och dörrar, en ruta = ett fack x en våning
      vec2 cell = floor(vT), f = fract(vT), w = fwidth(vT) * .6 + .002; float gf = step(cell.y, .5), id = h21(cell + sd), fc = h21(vec2(sd, floor(atan(N0.z, N0.x) * 2.)));
      vec2 a = vec2(.29, .30), b = vec2(.71, .80); float on = step(0., vT.y), frame = 1.; float bars = 0.;
      if (K == 1) { a = vec2(.31, .24); b = vec2(.69, .82); }
      if (K == 2) { a = vec2(.22, .32); b = vec2(.78, .80); on *= step(.12, h11(cell.x + sd * 3.)); }
      if (K == 3) { a = vec2(.12, .60); b = vec2(.88, .82); on *= step(.45, h11(floor(cell.x / 3.) + sd)); }
      if (K == 4) { a = vec2(.31, .22); b = vec2(.69, .80); if (gf > .5) { a = vec2(.07, .12); b = vec2(.93, .80); } }
      bool door = gf > .5 && ((K == 0 || K == 1) && cell.x == 1. && fc < .55 || K == 2 && cell.x == 2. && fc < .6 || K == 4 && h11(cell.x + sd) < .22);
      if (K == 3 && gf > .5 && h11(cell.x * 1.7 + sd) < .2 && vT.y > 0.) {      // port
        float g = bx(f, vec2(.12, .0), vec2(.88, .56), w); base = mix(base, vec3(.32, .34, .36) * (.8 + .3 * step(.5, fract(f.y * 12.))), g); }
      if (door) { a = vec2(.34, -.02); b = vec2(.66, .74); vec3 dc = mix(vec3(.05, .09, .07), vec3(.23, .07, .04), step(.5, id)); dc = mix(dc, vec3(.75), step(.75, id));
        float m = bx(f, a, b, w), c = bx(f, a - .035, b + .035, w); base = mix(base, vec3(.72), c); base = mix(base, dc * (.75 + .35 * step(.5, fract(f.x * 14.))), m); float g = bx(f, vec2(.42, .44), vec2(.58, .66), w); base = mix(base, vec3(.03), g); gGlass = g * .9; emit += vec3(1., .6, .28) * g * uNight * step(id, uLit) * .2; 
      } else {
        float c = bx(f, a - .04, b + vec2(.04, .035), w) * on, m = bx(f, a, b, w) * on;
        vec3 trim = K == 2 || K == 3 ? vec3(.5) : vec3(.74); if (K == 0 && dot(base, vec3(.33)) > .45) trim = mix(vec3(.74), vec3(.12, .16, .15), step(.6, h11(sd)));
        base = mix(base, trim, c); vec2 g = (f - a) / (b - a);
        float bar = smoothstep(.03 + w.x * 2., .03, abs(g.x - .5)); if (K != 2 && !(K == 4 && gf > .5)) bar = max(bar, smoothstep(.025 + w.y * 2., .025, abs(g.y - .66)) * .9); if (K == 2) bar = smoothstep(.025 + w.x * 2., .025, abs(g.x - .33)); if (K == 4 && gf > .5) bar = smoothstep(.02 + w.x, .02, abs(g.x - .5)) * .8;
        float gl = m * (1. - bar);
        // rummet innanför: enkel parallax mot en bakvägg
        vec3 V = normalize(vWP - cameraPosition); float into = max(-dot(V, N0), .12); vec2 q = f + vec2(dot(V, tg), V.y) / into * .32; vec3 room = mix(vec3(.10, .085, .07), vec3(.16, .15, .14), id) * (q.y < .12 ? .5 : 1.); room *= .7 + .5 * h21(floor(q * 7.) + cell + sd);
        float cur = step(.45, id) * (1. - smoothstep(.1, .24, min(g.x, 1. - g.x))); vec3 cc = mix(vec3(.55, .52, .46), vec3(.4, .3, .25), h11(id * 91.)); room = mix(room, cc * .55, cur);
        float shade = smoothstep(.0, .12, 1. - g.y) * .5 + .5; base = mix(base, room * .55 * shade, gl); gGlass = max(gGlass, gl);
        float lit = step(h21(cell * 3.7 + sd * 1.3), K == 4 && gf > .5 ? uLit * .6 + .45 : K == 3 ? uLit * .35 : uLit); vec3 lc = mix(vec3(1., .56, .24), vec3(1., .78, .52), h11(id * 57.)); if (K == 3 || K == 4 && gf > .5) lc = vec3(1., .86, .68);
        emit += lc * (room * 3.2 + .12) * (.55 + .45 * g.y) * lit * gl * uNight * (K == 4 && gf > .5 ? .5 : .38);
      }
      if (cell.y < .5) base *= mix(.62, 1., smoothstep(-.12, .16, vT.y));
    }
    if (N0.y < -.5) base *= .5; base = mix(base, base * .72, uWet * (1. - gGlass) * .5);
    diffuseColor.rgb = base; }` + SNOWROOF,
  rough: 'roughnessFactor = mix(vC.a == 3. ? .5 : .88, .06, gGlass); roughnessFactor = mix(roughnessFactor, .95, snowy);', normal: 'if (gGlass > .5) bump = vec3(0.);', uniforms: { uHourA: U.uHourA = u(0) }
});
const roof = patch(std({ side: THREE.DoubleSide }), {
  key: 'roof', ...TILE,
  color: /* glsl */`{
    int K = int(vC.a + .5); vec3 base = lin(vC.rgb / 255.); vec2 fw = fwidth(vT) + 1e-4; float n = texture2D(uNoise, vWP.xz * .06).r, n2 = texture2D(uNoise, vWP.xz * .5).g; base *= .75 + .5 * n; vec3 dn = normalize(vec3(N0.x, 0., N0.z) + 1e-5), tg = vec3(-dn.z, 0., dn.x);
    if (K == 0) { vec2 b = vT / vec2(.24, .34), f = fract(b); vec2 w = fw / vec2(.24, .34); float k = clamp(1.4 - max(w.x, w.y) * 1.6, 0., 1.);
      base *= mix(1., (.8 + .4 * h21(floor(b) + vS)) * (.62 + .38 * smoothstep(0., .22, f.y)) * (.72 + .36 * sin(f.x * 3.1416)), k); bump += tg * cos(f.x * 3.1416) * .55 * k;
      base = mix(base, vec3(.12, .14, .05), smoothstep(.62, .8, n2) * .35 * step(N0.z, .1)); }
    else if (K == 1) { float p = fract(vT.x / .6), w = fw.x / .6, k = clamp(1.3 - w * 2., 0., 1.); base *= mix(1., mix(1., .6, smoothstep(.06 + w, .06, abs(p - .5))), k); bump += tg * (smoothstep(.42, .5, p) - smoothstep(.5, .58, p)) * .5 * k; }
    else base *= .85 + .3 * n2;
    base *= 1. - .35 * uWet; diffuseColor.rgb = base; }` + SNOWROOF,
  rough: 'roughnessFactor = mix(vC.a == 1. ? .45 : .85, .3, uWet * .8); roughnessFactor = mix(roughnessFactor, .95, snowy);'
});

const GROUNDSNOW = (thr, up) => `{ float n = texture2D(uNoise, vWP.xz * .021).r * .5 + texture2D(uNoise, vWP.xz * .37).g * .5; snowy = smoothstep(1. - uSnow * ${thr} - .1, 1. - uSnow * ${thr} + .1, n * .6 + .25) * step(.01, uSnow); float s = texture2D(uNoise, vWP.xz * 1.7).b; diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.80, .85, .92) * (.93 + .1 * s), snowy * ${up}); }`;
const ground = patch(std({}), {
  key: 'ground', ...TILE, head: TILE.head + 'uniform sampler2D uGrass, uDirt, uMaskA, uMaskB; uniform vec3 uCrop[4];\n',
  color: /* glsl */`{
    vec2 p = vWP.xz, m = wuv(p); bool inside = m.x > 0. && m.x < 1. && m.y > 0. && m.y < 1.; vec3 a = inside ? texture2D(uMaskA, m).rgb : vec3(.55, .45, 0.), b = inside ? texture2D(uMaskB, m).rgb : vec3(0.);
    float n = texture2D(uNoise, p * .0021).r, n1 = texture2D(uNoise, p * .013).r, n2 = texture2D(uNoise, p * .11).g, D = length(vWP - cameraPosition); if (!inside) { vec2 r = mat2(.8, .6, -.6, .8) * p; a.g = smoothstep(.49, .53, texture2D(uNoise, r * .00037).r * .7 + texture2D(uNoise, p * .0019).r * .3); a.r = 1. - a.g; b.r = h21(floor(r / vec2(430., 640.) + vec2(h11(floor(r.y / 640.)), 0.))); }
    vec3 g = texture2D(uGrass, p * .31).rgb, g2 = texture2D(uGrass, p * .067 + .31).rgb, d = texture2D(uDirt, p * .27).rgb; g = mix(g, g2, .45); g = mix(g, vec3(.105, .13, .036), smoothstep(60., 700., D) * .8); d = mix(d, vec3(.3, .25, .19), smoothstep(60., 500., D));
    vec3 lush = g * mix(vec3(.80, .98, .75), vec3(1.05, .97, .7), n1); vec3 dull = vec3(dot(g, vec3(.35, .5, .15))) * vec3(1.5, 1.28, .78); vec3 lawn = mix(dull, lush, uGreen) * (.7 + .6 * n2);
    vec3 forest = mix(lawn * .55, d * vec3(.34, .27, .17), .55) + uAutumn * (1. - uLeaf) * vec3(.05, .025, .0);
    int ci = int(fract(b.r * 7.13) * 3.999); vec3 crop = ci == 0 ? uCrop[0] : ci == 1 ? uCrop[1] : ci == 2 ? uCrop[2] : uCrop[3];
    float an = b.r * 9.; float row = dot(p, vec2(cos(an), sin(an))); float rk = clamp(1.2 - fwidth(row) * 3., 0., 1.), tr = smoothstep(.35, .1, abs(fract(row / 18.) * 18. - 1.)) + smoothstep(.35, .1, abs(fract(row / 18.) * 18. - 3.)); crop *= (.72 + .55 * dot(mix(g, d, .5), vec3(1.4))) * mix(1., .86 + .28 * smoothstep(.2, .8, abs(fract(row / .6) * 2. - 1.)), rk) * (.8 + .4 * n1); crop = mix(crop, d * vec3(.55, .5, .42), min(tr, 1.) * .5);
    vec3 c = mix(lawn, crop, smoothstep(.35, .65, a.r)); c = mix(c, forest, a.g); { vec2 q = p / .7; vec2 f = fract(q), w2 = fwidth(q); float k = clamp(1.3 - max(w2.x, w2.y) * 2., 0., 1.); vec3 pv = vec3(.20, .19, .175) * (.75 + .5 * n2) * mix(1., (.86 + .2 * h21(floor(q))) * (.6 + .4 * smoothstep(0., .03 + w2.x, min(min(f.x, 1. - f.x), min(f.y, 1. - f.y)))), k); c = mix(c, mix(mix(d * .55, vec3(.17, .165, .155), .5) * (.75 + .5 * n2), pv, smoothstep(.75, .84, a.b)), smoothstep(.12, .55, a.b)); } c = mix(c, vec3(.52, .43, .29) * (.8 + .5 * d.r), b.g);
    c *= .62 + .55 * smoothstep(.2, .75, n * .55 + n1 * .45); diffuseColor.rgb = c * (1. - .4 * uWet); }` + GROUNDSNOW('1.', '1.'),
  rough: 'roughnessFactor = mix(.95, .62, uWet * .7); roughnessFactor = mix(roughnessFactor, .85, snowy);'
});
const road = patch(std({ polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -2 }), {
  key: 'road', ...TILE, head: TILE.head + 'uniform sampler2D uGrass, uDirt, uAsphalt;\n',
  color: /* glsl */`{
    int K = int(vC.a + .5); vec2 p = vWP.xz; float n = texture2D(uNoise, p * .017).r, n2 = texture2D(uNoise, p * .23).g, D = length(vWP - cameraPosition), far = smoothstep(25., 160., D); vec3 a = mix(texture2D(uAsphalt, p * .55).rgb, vec3(.085, .085, .088), far), c;
    vec3 tint = lin(vC.rgb / 255.); 
    if (K == 0 || K == 1) { c = a * (K == 1 ? 1.25 : 1.) * (.72 + .5 * n) * (.86 + .28 * n2); float cr = abs(texture2D(uNoise, p * .035).g - .5); c *= mix(1., .62, smoothstep(.012, .0, cr) * (1. - far)); }
    else if (K == 2) { vec2 q = p / vec2(.42, .21); q.x += .5 * mod(floor(q.y), 2.); vec2 f = fract(q), w = fwidth(q); float k = clamp(1.3 - max(w.x, w.y) * 1.5, 0., 1.); float m = smoothstep(.0, .06 + w.x, min(f.x, 1. - f.x)) * smoothstep(.0, .1 + w.y, min(f.y, 1. - f.y)); c = tint * (.72 + .5 * n) * mix(1., (.72 + .5 * h21(floor(q))) * (.5 + .5 * m), k); }
    else if (K == 3) c = mix(texture2D(uDirt, p * .4).rgb, vec3(.3, .26, .2), far) * (.6 + .6 * n);
    else if (K == 4) c = mix(texture2D(uDirt, p * .6).rgb, vec3(.6, .5, .36), .6) * (.8 + .3 * n);
    else c = mix(vec3(.2, .19, .1), texture2D(uGrass, p * .35).rgb * vec3(.75, 1.1, .8), uGreen) * (.92 + .16 * step(.5, fract(p.x / 11.)));
    if (K < 3) puddle = smoothstep(.56, .63, texture2D(uNoise, p * .043 + .2).r * .75 + n2 * .25) * uWet * step(.3, uRain + uWet * .5);
    c *= 1. - .48 * uWet * (K < 4 ? 1. : .6); c = mix(c, vec3(.018, .018, .017), puddle); diffuseColor.rgb = c; float ks = K < 2 ? .52 : K == 2 ? .6 : .9; float cov = uSnow * ks; float s = texture2D(uNoise, p * .06).r * .6 + texture2D(uNoise, p * .7).b * .25; snowy = smoothstep(1. - cov - .1, 1. - cov + .15, s + .2) * step(.01, uSnow); vec3 sc = K < 2 ? vec3(.58, .6, .64) : vec3(.78, .83, .9); diffuseColor.rgb = mix(diffuseColor.rgb, sc, snowy);
    if (puddle > .01 && uRain > 0.) { vec2 q = p * 3.; vec2 i = floor(q), f = fract(q) - .5; float t = fract(uTime * 1.3 + h21(i)), r = length(f); bump += vec3(f.x, 0., f.y) / max(r, .02) * sin((r - t * .5) * 50.) * smoothstep(.08, .0, abs(r - t * .5)) * (1. - t) * .25 * puddle * smoothstep(40., 10., D); } }`,
  rough: 'roughnessFactor = mix(.93, .42, uWet); roughnessFactor = mix(roughnessFactor, .03, puddle); roughnessFactor = mix(roughnessFactor, .7, snowy);'
});
const mark = patch(std({ polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -6 }), { key: 'mark', ...TILE, color: 'float w = texture2D(uNoise, vWP.xz * .6).g; if (w * .7 + .1 + uSnow * .75 > .78) discard; diffuseColor.rgb = vec3(.7) * (.7 + .4 * w) * (1. - .3 * uWet);', rough: 'roughnessFactor = mix(.7, .3, uWet);' });
export const TILE_MATERIALS = { wall, roof, ground, road, mark };

// ---- löv och bark
export const LEAF_COLOR = /* glsl */`
uniform sampler2D uLeaves;
vec4 leafTex(vec2 uv){
  float col = floor(uv.x * 4.); vec4 t = texture2D(uLeaves, uv); vec4 tw = texture2D(uLeaves, uv - vec2(0., .5));
  if (col < 1.5) {
    float thin = col < .5 ? uLeaf : clamp(uLeaf * 1.1, 0., 1.); vec3 g = col < .5 ? vec3(.075, .125, .022) : vec3(.10, .155, .03); g = mix(g, vec3(.19, .27, .04), uSpring * .7);
    vec3 au = col < .5 ? mix(vec3(.42, .11, .02), vec3(.55, .30, .03), t.g) : vec3(.62, .42, .04); vec3 c = mix(g, au, smoothstep(t.g * .6, t.g * .6 + .4, uAutumn)) * (.35 + 1.1 * t.r);
    float la = t.a * step(t.g * .98 + .01, thin); vec3 tc = col < .5 ? vec3(.085, .07, .055) : vec3(.09, .06, .055);
    return la > .4 ? vec4(c, la) : vec4(tc * (.6 + tw.r), tw.a);
  }
  vec3 c = col < 2.5 ? vec3(.034, .062, .022) : vec3(.05, .078, .034); return vec4(c * (.4 + 1.1 * t.r), t.a);
}`;
const SWAY = /* glsl */`uniform float uTime, uWind; vec3 sway(vec3 p, vec3 w){ float k = smoothstep(.5, 14., p.y) * uWind, t = uTime; return p + vec3(sin(t * 1.1 + w.x * .13 + w.z * .07) * .16 + sin(t * 2.7 + w.x * .5 + p.y) * .05, sin(t * 3.1 + p.x * 2. + w.z) * .03, cos(t * .9 + w.z * .11) * .12) * k; }`;
const FADE = 'uniform float uNear; varying float vD;\n';
const fade = s => `{ float dz = h21(floor(gl_FragCoord.xy)); if (${s}) discard; }`;
const swayV = 'vec3 iw = (modelMatrix * instanceMatrix * vec4(0., 0., 0., 1.)).xyz; transformed = sway(transformed, iw); vD = distance(iw, cameraPosition);';
export function leafMaterial() {
  return patch(std({ side: THREE.DoubleSide, roughness: .75, alphaTest: .4 }), {
    key: 'leaf', vHead: SWAY + 'varying vec2 vL; varying float vD;', vBody: 'vL = uv;' + swayV, head: 'varying vec2 vL;' + FADE + LEAF_COLOR,
    color: `${fade('smoothstep(uNear, uNear - 14., vD) < dz')} vec4 lt = leafTex(vL); diffuseColor = vec4(lt.rgb * (.8 + .4 * h11(floor(vD * 0.) + vWP.y * .0)), lt.a); { float s = uSnow * smoothstep(-.1, .7, N0.y); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.8, .84, .9), s * (.35 + .5 * step(.5, lt.r))); }`,
    normal: 'normal = normalize(vNormal);', emissive: 'emit += diffuseColor.rgb * uSunCol * .22 * pow(max(dot(normalize(vWP - cameraPosition), uSunDir), 0.), 2.) * uLeaf;'
  });
}
export function barkMaterial(color, birch) {
  return patch(std({ color, roughness: .95 }), { key: 'bark' + (birch ? 1 : 0), vHead: SWAY + 'varying float vD;', vBody: swayV, head: FADE, color: fade('smoothstep(uNear, uNear - 14., vD) < dz') + `float n = texture2D(uNoise, vec2((vWP.x + vWP.z) * 1.4, vWP.y * ${birch ? '1.6' : '.35'})).g; ` + (birch ? 'diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.03), smoothstep(.56, .62, n));' : 'diffuseColor.rgb *= .4 + 1.2 * n;') });
}
/** Vanligt föremål (bil, stolpe, flygplan). */
export function objectMaterial(name, color, opt = {}) {
  const glass = /glass|mirror/.test(name), paint = /paint|plane/.test(name), m = new THREE.MeshPhysicalMaterial({ color, roughness: glass ? .04 : paint ? .38 : /chrome|steel/.test(name) ? .3 : .75, metalness: /chrome|steel/.test(name) ? .85 : paint && !/plane/.test(name) ? .35 : 0, side: THREE.DoubleSide });
  if (paint) { m.clearcoat = 1; m.clearcoatRoughness = .05; } if (glass) { m.color.set(0x0a0d0f); }
  const e = name === 'lamp_glow' ? 'emit += vec3(1., .72, .4) * 14. * uNight;' : name === 'light_front' ? 'emit += vec3(1., .95, .85) * uBeam * 5.;' : name === 'light_rear' ? 'emit += vec3(1., .04, .02) * (uBeam * .16 + uBrake * 1.6);' : name === 'light_red' ? 'emit += vec3(1., .05, .02) * step(.85, fract(uTime * .8)) * 8.;' : '';
  return patch(m, { key: 'obj' + name + (opt.k || ''), head: 'uniform float uBeam, uBrake;', uniforms: opt.lights || { uBeam: u(0), uBrake: u(0) }, emissive: e, color: glass ? '' : '{ float s = uSnow * uSnowObj * smoothstep(.55, .85, N0.y); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.8, .84, .9), s); }'.replace('uSnowObj', opt.snow ? '1.' : '0.') });
}
