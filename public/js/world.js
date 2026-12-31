import * as THREE from 'three';
import { parseMtl, parseTile, parseModel, slopeFrom } from './obj.js';
import { U, TILE_MATERIALS, LEAF_COLOR, leafMaterial, barkMaterial, objectMaterial, patch } from './materials.js';
import { waterMaterial } from './water.js';

const get = async (u, k = 'text') => { const r = await fetch(u); if (!r.ok) throw new Error(`${u}: ${r.status}`); return r[k](); };
const bytes = t => Uint8Array.from(atob(t), c => c.charCodeAt(0)).buffer;
const inside = (r, x, z) => { let c = false; for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) if ((r[i + 1] > z) !== (r[j + 1] > z) && x < (r[j] - r[i]) * (z - r[i + 1]) / (r[j + 1] - r[i + 1]) + r[i]) c = !c; return c; };
const bounds = r => { let a = 1e9, b = 1e9, c = -1e9, d = -1e9; for (let i = 0; i < r.length; i += 2) { a = Math.min(a, r[i]); c = Math.max(c, r[i]); b = Math.min(b, r[i + 1]); d = Math.max(d, r[i + 1]); } return [a, b, c, d]; };
const inBox = (b, x, z, m = 0) => x > b[0] - m && x < b[2] + m && z > b[1] - m && z < b[3] + m;

export class World {
  constructor(scene, base = '.') { this.scene = scene; this.base = base; this.loaded = 0; this.tiles = new Map(); this.near = []; this.missing = new Set(); }

  async load(progress) {
    const b = this.base, tex = (n, srgb) => new Promise((ok, no) => new THREE.TextureLoader().load(`${b}/${n}`, t => { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8; if (srgb) t.colorSpace = THREE.SRGBColorSpace; ok(t); }, undefined, () => no(new Error(n))));
    const [W, H, WL, TR, mtl, vmtl, grass, asphalt, dirt, noise, leaves, ma, mb] = await Promise.all([get(`${b}/data/world.json`, 'json'), get(`${b}/data/heights.txt`).then(bytes), get(`${b}/data/water.txt`).then(bytes), get(`${b}/data/trees.txt`).then(bytes), get(`${b}/models/lidkoping.mtl`), get(`${b}/models/fordon.mtl`),
      tex('textures/grass.jpg', 1), tex('textures/asphalt.jpg', 1), tex('textures/dirt.jpg', 1), tex('textures/noise.png'), tex('textures/leaves.png'), tex('data/mask_a.png'), tex('data/mask_b.png')]);
    this.W = W; this.H = new Int16Array(H); this.WL = new Int16Array(WL); this.mtlText = mtl; this.mtl = parseMtl(mtl); this.vmtl = parseMtl(vmtl); this.slope = slopeFrom(this.H, W);
    U.uGrass.value = grass; U.uAsphalt.value = asphalt; U.uDirt.value = dirt; U.uNoise.value = noise; U.uLeaves.value = leaves; for (const m of [ma, mb]) { m.flipY = false; m.needsUpdate = true; m.wrapS = m.wrapT = THREE.ClampToEdgeWrapping; } U.uMaskA.value = ma; U.uMaskB.value = mb;
    leaves.wrapS = leaves.wrapT = THREE.ClampToEdgeWrapping; U.uWorld.value.set(W.x0, W.z0, W.size, 0); U.uNG.value.set(W.ng, W.grid);
    const hf = new Float32Array(this.H.length); for (let i = 0; i < hf.length; i++) hf[i] = this.H[i] / 100; const ht = new THREE.DataTexture(hf, W.ng, W.ng, THREE.RedFormat, THREE.FloatType); ht.needsUpdate = true; U.uHeight.value = ht;
    // kollisionsdata
    const dm = r => { const o = new Float32Array(r.length); for (let i = 0; i < o.length; i++) o[i] = r[i] / 10; return o; };
    this.water = W.water.map(p => p.map(dm)).map(p => ({ p, b: bounds(p[0]) })); this.lake = W.lake.map(p => p.map(dm)).map(p => ({ p: p.map(q => ({ r: q, b: bounds(q) })), b: bounds(p[0]) })); this.decks = [...W.decks, ...W.piers].map((r, i) => { r = dm(r); return { r, b: bounds(r), pier: i >= W.decks.length }; });
    this.hash = new Map(); this.key = (x, z) => Math.floor(x / 40) * 4096 + Math.floor(z / 40);
    this.houses = W.buildings.map(r => { const q = dm(r.slice(1)), B = bounds(q), h = { r: q, b: B, y: this.height((B[0] + B[2]) / 2, (B[1] + B[3]) / 2) + r[0] / 10 + 2 }; for (let i = Math.floor(B[0] / 40); i <= Math.floor(B[2] / 40); i++) for (let j = Math.floor(B[1] / 40); j <= Math.floor(B[3] / 40); j++) { const k = i * 4096 + j; if (!this.hash.has(k)) this.hash.set(k, []); this.hash.get(k).push(h); } return h; });
    this.roads = []; for (const r of W.roads) for (let i = 3; i < r.length - 2; i += 2) this.roads.push([r[i], r[i + 1], r[i + 2], r[i + 3], r]);
    this.lampMap(); progress(.2); await this.models(TR); progress(.35); return this;
  }

  height(x, z) {
    const { x0, z0, size, grid, ng } = this.W, H = this.H; let u = (x - x0) / grid, w = (z0 + size - z) / grid; const i = Math.max(0, Math.min(ng - 2, Math.floor(u))), j = Math.max(0, Math.min(ng - 2, Math.floor(w))); u = Math.max(0, Math.min(1, u - i)); w = Math.max(0, Math.min(1, w - j));
    const a = H[j * ng + i], b = H[j * ng + i + 1], c = H[(j + 1) * ng + i + 1], d = H[(j + 1) * ng + i]; return (u >= w ? a + (b - a) * u + (c - b) * w : a + (c - d) * u + (d - a) * w) / 100;
  }
  /** Vad står man på? { y, water, level } */
  surface(x, z) {
    const y = this.height(x, z); for (const d of this.decks) if (inBox(d.b, x, z) && inside(d.r, x, z)) return { y: d.pier ? .8 : y + .05, water: false };
    for (const w of this.water) if (inBox(w.b, x, z) && inside(w.p[0], x, z) && !w.p.slice(1).some(h => inside(h, x, z))) return { y, water: true, level: this.waterLevel(x, z) };
    for (const l of this.lake) if (inBox(l.b, x, z) && inside(l.p[0].r, x, z) && !l.p.slice(1).some(h => inBox(h.b, x, z) && inside(h.r, x, z))) return { y, water: true, level: 0 };
    const o = this.W; if (x < o.x0 || z < o.z0 || x > o.x0 + o.size || z > o.z0 + o.size) return { y: 0, water: x > 1500 && z < 3000 || z < -2000, level: 0 };
    return { y: y + .03, water: false };
  }
  waterLevel(x, z) { const H = this.H; this.H = this.WL; const y = this.height(x, z); this.H = H; return y; }
  /** Skjuter ut en cirkel ur husväggar. Returnerar normal vid krock. */
  collide(p, r, y = -1e9) {
    let hit = null; for (const h of this.hash.get(this.key(p.x, p.z)) || []) {
      if (y > h.y || !inBox(h.b, p.x, p.z, r)) continue; const q = h.r; let best = 1e9, bx, bz; const ins = inside(q, p.x, p.z);
      for (let i = 0, j = q.length - 2; i < q.length; j = i, i += 2) { const ax = q[j], az = q[j + 1], dx = q[i] - ax, dz = q[i + 1] - az, t = Math.max(0, Math.min(1, ((p.x - ax) * dx + (p.z - az) * dz) / (dx * dx + dz * dz || 1))), X = ax + dx * t, Z = az + dz * t, d = Math.hypot(p.x - X, p.z - Z); if (d < best) { best = d; bx = X; bz = Z; } }
      if (!ins && best >= r) continue; let nx = p.x - bx, nz = p.z - bz; const l = Math.hypot(nx, nz) || 1; nx /= l; nz /= l; if (ins) { nx = -nx; nz = -nz; } p.x = bx + nx * r; p.z = bz + nz * r; hit = { nx, nz };
    } return hit;
  }
  hitTree(p, r) { const c = this.treeCell(p.x, p.z); for (const i of c) { const T = this.T; if (T.k[i] === 4) continue; const dx = p.x - T.x[i], dz = p.z - T.z[i], d = Math.hypot(dx, dz), R = r + .22 * T.s[i]; if (d < R) { p.x = T.x[i] + dx / (d || 1) * R; p.z = T.z[i] + dz / (d || 1) * R; return { nx: dx / (d || 1), nz: dz / (d || 1) }; } } return null; }
  treeCell(x, z) { return this.T.cells.get(Math.floor(x / 25) * 4096 + Math.floor(z / 25)) || []; }
  nearestRoad(x, z, drivable) { let B = 1e18, o = null; for (const s of this.roads) { if (drivable && (s[4][0] === 'pedestrian' || s[4][0] === 'service')) continue; const dx = s[2] - s[0], dz = s[3] - s[1], t = Math.max(0, Math.min(1, ((x - s[0]) * dx + (z - s[1]) * dz) / (dx * dx + dz * dz || 1))), X = s[0] + dx * t, Z = s[1] + dz * t, d = (x - X) ** 2 + (z - Z) ** 2; if (d < B) { B = d; o = { x: X, z: Z, dx, dz, r: s[4] }; } } if (o) o.d = Math.sqrt(B); return o; }

  lampMap() {   // allt gatljus bakas till en ljuskarta i stället för tusentals ljuskällor
    const N = 4096, c = document.createElement('canvas'); c.width = c.height = N; const g = c.getContext('2d'), k = N / this.W.size; g.fillStyle = '#000'; g.fillRect(0, 0, N, N); g.globalCompositeOperation = 'lighter';
    const s = document.createElement('canvas'); s.width = s.height = 32; const h = s.getContext('2d'), gr = h.createRadialGradient(16, 16, 0, 16, 16, 16); for (let i = 0; i <= 8; i++) { const q = i / 8; gr.addColorStop(q, `rgba(255,255,255,${(.62 * (1 - q) ** 2).toFixed(3)})`); } h.fillStyle = gr; h.fillRect(0, 0, 32, 32);
    const R = 31 * k; for (const l of this.W.lamps) g.drawImage(s, (l[0] + Math.cos(l[2]) * 1.2 - this.W.x0) * k - R, (l[1] - Math.sin(l[2]) * 1.2 - this.W.z0) * k - R, R * 2, R * 2);
    const t = new THREE.CanvasTexture(c); t.flipY = false; t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; U.uLamps.value = t;
  }

  geo(d) { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(d.pos, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(d.nor, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(d.uv, 2)); return g; }
  color(m) { const c = this.vmtl[m] || [128, 128, 128]; return new THREE.Color().setRGB(c[0] / 255, c[1] / 255, c[2] / 255, THREE.SRGBColorSpace); }
  /** Bygger ett enskilt fordon av en .obj */
  object(model, opt) { const g = new THREE.Group(); for (const m in model) { const o = new THREE.Mesh(this.geo(model[m]), objectMaterial(m, this.color(m), opt)); o.castShadow = o.receiveShadow = true; g.add(o); } return g; }

  async models(TR) {
    const names = ['bjork', 'lovtrad', 'gran', 'tall', 'buske', 'lyktstolpe', 'kraftledningsstolpe', 'bil_parkerad', 'bil', 'hjul', 'flygplan', 'propeller'], M = {}; await Promise.all(names.map(async n => M[n] = parseModel(await get(`${this.base}/models/${n}.obj`)))); this.M = M;
    // träd
    const n = TR.byteLength / 6, dv = new DataView(TR), T = this.T = { n, x: new Float32Array(n), y: new Float32Array(n), z: new Float32Array(n), k: new Uint8Array(n), s: new Float32Array(n), cells: new Map() }; const { x0, z0, size } = this.W, big = new Map();
    for (let i = 0; i < n; i++) { const x = T.x[i] = x0 + dv.getUint16(i * 6, true) / 5, z = T.z[i] = z0 + size - dv.getUint16(i * 6 + 2, true) / 5; T.k[i] = dv.getUint8(i * 6 + 4); T.s[i] = dv.getUint8(i * 6 + 5) / 100; T.y[i] = this.height(x, z); const a = Math.floor(x / 25) * 4096 + Math.floor(z / 25); (T.cells.get(a) || T.cells.set(a, []).get(a)).push(i); const c = Math.floor(x / 400) + ',' + Math.floor(z / 400); (big.get(c) || big.set(c, []).get(c)).push(i); }
    const leaf = this.leafMat = leafMaterial(), bark = { bark: barkMaterial(this.color('bark')), bark_birch: barkMaterial(this.color('bark_birch'), true), bark_pine: barkMaterial(this.color('bark_pine')) }, species = names.slice(0, 5);
    this.leafDepth = new THREE.MeshDepthMaterial({ side: THREE.DoubleSide }); this.leafDepth.onBeforeCompile = s => { Object.assign(s.uniforms, U); s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vL;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvL = uv;'); s.fragmentShader = ('varying vec2 vL; uniform float uLeaf, uAutumn, uSpring;\n' + LEAF_COLOR + '\n' + s.fragmentShader).replace('#include <map_fragment>', 'if (leafTex(vL).a < .4) discard;'); };
    this.treeInst = species.map(s => Object.entries(M[s]).map(([m, d]) => { const o = new THREE.InstancedMesh(this.geo(d), m === 'leaves' ? leaf : bark[m], 3200); o.count = 0; o.frustumCulled = false; o.castShadow = o.receiveShadow = true; if (m === 'leaves') o.customDepthMaterial = this.leafDepth; this.scene.add(o); return o; }));
    this.impostors(M, species, big);
    // stolpar, parkerade bilar, kraftledningar
    const field = (model, list, radius, cap, opt = {}) => { const ms = Object.entries(M[model]).map(([m, d]) => { const o = new THREE.InstancedMesh(this.geo(d), objectMaterial(m, m === 'car_paint' ? new THREE.Color(1, 1, 1) : this.color(m), { k: 'i', snow: 1 }), cap); o.count = 0; o.frustumCulled = false; o.castShadow = opt.shadow !== false; o.receiveShadow = true; o.userData.paint = m === 'car_paint'; this.scene.add(o); return o; }); this.near.push({ ms, list, radius, cap, at: null }); };
    const mk = (x, z, r, s = 1, c) => ({ x, z, y: this.height(x, z), r, s, c }), pal = [0xe9eaea, 0x15171a, 0x8e9499, 0x54585d, 0x1f3a63, 0x7d1a1c, 0xb9bcbe, 0x2d4a3c, 0x9a8c72].map(c => new THREE.Color(c));
    field('lyktstolpe', this.W.lamps.map(l => mk(l[0], l[1], l[2])), 420, 900); field('kraftledningsstolpe', this.W.pylons.filter(p => p[3] > 10).map(p => mk(p[0], p[1], p[2])), 5000, 320); this.parked = this.W.cars.map((c, i) => mk(c[0], c[1], c[2], 1, pal[(i * 7919) % 9])); field('bil_parkerad', this.parked, 380, 900);
    const wp = []; for (const w of this.W.wires) for (let i = 1; i < w.length - 2; i += 2) { const [ax, az, bx, bz] = w.slice(i, i + 4), L = Math.hypot(bx - ax, bz - az), nx = -(bz - az) / L, nz = (bx - ax) / L, h = w[0] > 10 ? 19.5 : 8.6, off = w[0] > 10 ? [-5.1, 0, 5.1] : [-.6, 0, .6], ya = this.height(ax, az) + h, yb = this.height(bx, bz) + h; if (L < 1) continue; for (const o of off) for (let k = 0; k < 8; k++) for (const t of [k / 8, (k + 1) / 8]) wp.push(ax + (bx - ax) * t + nx * o, ya + (yb - ya) * t - 4 * t * (1 - t) * L * L * .00011, az + (bz - az) * t + nz * o); }
    const wg = new THREE.BufferGeometry(); wg.setAttribute('position', new THREE.Float32BufferAttribute(wp, 3)); const wm = new THREE.LineSegments(wg, new THREE.LineBasicMaterial({ color: 0x111214, transparent: true, opacity: .55 })); this.wires = wm; this.scene.add(wm); this.grass(); 
  }

  impostors(M, species, big) {
    // varje trädart fotograferas till en atlas (färg + normal) och ritas som skyltar på håll
    const CW = 256, CH = 384, mk = () => new THREE.WebGLRenderTarget(CW * 5, CH, { generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, type: THREE.UnsignedByteType }); this.imp = { a: mk(), n: mk(), key: '' }; this.imp.a.texture.anisotropy = 4;
    const sz = this.imp.sz = species.map(s => { let w = 0, h = 0; for (const m in M[s]) { const p = M[s][m].pos; for (let i = 0; i < p.length; i += 3) { w = Math.max(w, Math.abs(p[i]), Math.abs(p[i + 2])); h = Math.max(h, p[i + 1]); } } return [w * 1.02, h * 1.02]; });
    this.imp.scenes = species.map((s, k) => { const sc = new THREE.Scene(); for (const m in M[s]) { const c = this.color(m); sc.add(new THREE.Mesh(this.geo(M[s][m]), new THREE.ShaderMaterial({ side: THREE.DoubleSide, uniforms: { ...U, uMode: this.imp.mode ||= { value: 0 }, uC: { value: c }, uIs: { value: m === 'leaves' ? 1 : 0 } }, vertexShader: 'varying vec2 vL; varying vec3 vN; void main(){ vL = uv; vN = normal; gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.); }', fragmentShader: `uniform float uLeaf, uAutumn, uSpring, uMode, uIs; uniform vec3 uC; varying vec2 vL; varying vec3 vN; ${LEAF_COLOR} void main(){ vec4 c = uIs > .5 ? leafTex(vL) : vec4(uC * .6, 1.); if (c.a < .4) discard; gl_FragColor = vec4(uMode > .5 ? normalize(vN) * .5 + .5 : sqrt(c.rgb), 1.); }` }))); } const [w, h] = sz[k], cam = new THREE.OrthographicCamera(-w, w, h, 0, .1, 60); cam.position.set(0, 0, 30); return { sc, cam }; });
    const mat = this.impMat = patch(new THREE.MeshStandardMaterial({ roughness: .9, alphaTest: .3 }), { key: 'imp',
      vHead: 'attribute vec4 aP; attribute vec2 aK; uniform vec2 uSz[5]; uniform float uNear; varying vec2 vL; varying vec3 vR, vU2, vF; varying float vD, vH;', uniforms: { uSz: { value: sz.map(s => new THREE.Vector2(...s)) }, uImpA: { value: this.imp.a.texture }, uImpN: { value: this.imp.n.texture } },
      vBody: `int k = int(aK.x + .5); vec2 sz = uSz[k] * aP.w; vec3 toC = cameraPosition - aP.xyz; vD = length(toC); toC /= vD; vF = toC; vec3 up = vec3(0., 1., 0.); vR = normalize(cross(up, toC)); vec3 fu = cross(toC, vR); vU2 = normalize(mix(up, fu, smoothstep(.45, .95, abs(toC.y)) * .85)); float fl = aK.y > .5 ? -1. : 1.; transformed = aP.xyz + vR * position.x * sz.x + vU2 * position.y * sz.y; if (vD < uNear - 16.) transformed = vec3(0., -1e5, 0.); vL = vec2((aK.x + .5 + position.x * .5 * fl) / 5., position.y); vH = position.y; vR *= fl; vNormal = normalize(mat3(viewMatrix) * vec3(0., 1., 0.));`,
      head: 'uniform sampler2D uImpA, uImpN; uniform float uNear; varying vec2 vL; varying vec3 vR, vU2, vF; varying float vD, vH; vec3 iN;',
      color: `{ float dz = h21(floor(gl_FragCoord.xy)); if (smoothstep(uNear, uNear - 14., vD) >= dz) discard; } vec4 q = texture2D(uImpA, vL); float al = smoothstep(.12, .42, q.a * (1. + smoothstep(100., 900., vD) * .9)); vec3 n = texture2D(uImpN, vL).rgb / max(q.a, .01) * 2. - 1.; iN = normalize(vR * n.x + vU2 * n.y + vF * n.z + vec3(0., .001, 0.)); N0 = iN; vec3 c = q.rgb / max(q.a, .01); diffuseColor = vec4(c * c * mix(.55, 1.05, smoothstep(.0, .75, vH)), al); { float s = uSnow * smoothstep(-.1, .7, iN.y); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.8, .84, .9), s * .6); }`,
      normal: 'normal = normalize((viewMatrix * vec4(iN, 0.)).xyz);', emissive: 'emit += diffuseColor.rgb * uSunCol * .18 * pow(max(dot(-vF, uSunDir), 0.), 2.);' });
    const q = new Float32Array([-1, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0]); this.far = new THREE.Group(); this.scene.add(this.far); const T = this.T;
    for (const ids of big.values()) {
      const g = new THREE.InstancedBufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(q, 3)); g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1]), 3)); g.setIndex([0, 1, 2, 0, 2, 3]); const P = new Float32Array(ids.length * 4), K = new Uint8Array(ids.length * 2); const bb = new THREE.Box3(), v = new THREE.Vector3();
      ids.sort((a, b) => ((a * 7919) % 1013) - ((b * 7919) % 1013)); ids.forEach((i, j) => { P[j * 4] = T.x[i]; P[j * 4 + 1] = T.y[i]; P[j * 4 + 2] = T.z[i]; P[j * 4 + 3] = T.s[i]; K[j * 2] = T.k[i]; K[j * 2 + 1] = i % 2; bb.expandByPoint(v.set(T.x[i], T.y[i], T.z[i])); });
      g.setAttribute('aP', new THREE.InstancedBufferAttribute(P, 4)); g.setAttribute('aK', new THREE.InstancedBufferAttribute(K, 2)); g.instanceCount = ids.length; bb.max.y += 18; bb.expandByScalar(8); g.boundingSphere = bb.getBoundingSphere(new THREE.Sphere()); const m = new THREE.Mesh(g, mat); m.userData.n = ids.length; m.material.side = THREE.DoubleSide; this.far.add(m);
    }
  }
  bakeImpostors(r) {
    const k = [U.uLeaf.value, U.uAutumn.value, U.uSpring.value].map(v => v.toFixed(2)).join(); if (k === this.imp.key) return; this.imp.key = k; const cc = r.getClearColor(new THREE.Color()), ca = r.getClearAlpha(), ac = r.autoClear; r.setClearColor(0, 0); r.autoClear = false;
    for (const [rt, mode] of [[this.imp.a, 0], [this.imp.n, 1]]) { this.imp.mode.value = mode; r.setRenderTarget(rt); rt.scissorTest = false; rt.viewport.set(0, 0, 1280, 384); r.setRenderTarget(rt); r.clear(); this.imp.scenes.forEach((s, i) => { rt.viewport.set(i * 256, 0, 256, 384); r.setRenderTarget(rt); r.render(s.sc, s.cam); }); rt.viewport.set(0, 0, 1280, 384); }
    r.setRenderTarget(null); r.setClearColor(cc, ca); r.autoClear = ac;
  }

  grass() {
    const N = 52000, S = 46, g = new THREE.InstancedBufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute([-1, 0, 0, 1, 0, 0, -.7, .5, 0, .7, .5, 0, 0, 1, 0], 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute([0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0], 3)); g.setIndex([0, 1, 3, 0, 3, 2, 2, 3, 4]);
    const a = new Float32Array(N * 4); for (let i = 0; i < a.length; i++) a[i] = Math.random(); g.setAttribute('aR', new THREE.InstancedBufferAttribute(a, 4)); g.instanceCount = N;
    const m = patch(new THREE.MeshStandardMaterial({ roughness: .8, side: THREE.DoubleSide }), { key: 'grass',
      vHead: `attribute vec4 aR; uniform sampler2D uHeight, uMaskA, uMaskB, uNoise; uniform vec4 uWorld; uniform vec2 uNG; uniform float uTime, uWind, uSnow; varying float vH; varying vec4 vRn;
        float hh(vec2 g){ return texelFetch(uHeight, ivec2(clamp(g, vec2(0.), vec2(uNG.x - 1.))), 0).r; }
        float ground(vec2 p){ vec2 q = vec2(p.x - uWorld.x, uWorld.y + uWorld.z - p.y) / uNG.y, i = floor(q), f = q - i; float a = hh(i), b = hh(i + vec2(1., 0.)), c = hh(i + 1.), d = hh(i + vec2(0., 1.)); return f.x >= f.y ? a + (b - a) * f.x + (c - b) * f.y : a + (c - d) * f.x + (d - a) * f.y; }`,
      vBody: `vec2 c0 = cameraPosition.xz, w = (floor((c0 - aR.xy * ${S}.) / ${S}. + .5) + aR.xy) * ${S}.; vec2 mu = (w - uWorld.xy) / uWorld.z; vec3 ma = texture2D(uMaskA, mu).rgb, mb = texture2D(uMaskB, mu).rgb; float D = distance(w, c0), cl = texture2D(uNoise, w * .045).r;
        float hgt = (.05 + .16 * aR.z) * (.5 + 1.1 * cl) * (1. + ma.g * .5); hgt *= 1. - smoothstep(${S / 2 - 12}., ${S / 2}., D); if (mb.b > .25 || mb.g > .3 || aR.w > 1. - ma.b * 1.3 || ma.r > .5) hgt = 0.; hgt *= 1. - .8 * uSnow;
        float an = aR.z * 40.; vec2 dr = vec2(cos(an), sin(an)); vec2 wd = vec2(sin(uTime * 1.6 + w.x * .25 + w.y * .1), cos(uTime * 1.3 + w.y * .2)) * .25 * uWind; vec2 lean = (dr.yx * (aR.w - .5) * 1.1 + wd) * position.y * position.y * hgt;
        transformed = vec3(w.x + dr.x * position.x * .009 * (1. + D * .05) + lean.x, ground(w) + position.y * hgt, w.y + dr.y * position.x * .009 * (1. + D * .05) + lean.y); if (hgt < .015) transformed.y = -1e4; vH = position.y; vRn = aR; vNormal = normalize(mat3(viewMatrix) * vec3(dr.y * .25, 1., -dr.x * .25));`,
      head: 'varying float vH; varying vec4 vRn;', color: 'vec3 gg = mix(vec3(.30, .26, .13), mix(vec3(.115, .165, .04), vec3(.20, .22, .075), vRn.w), uGreen * (.75 + .25 * step(.12, vRn.z))); diffuseColor.rgb = gg * (.55 + .75 * vH); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.75, .8, .87), uSnow * .5);', normal: 'normal = normalize(vNormal);', emissive: 'emit += diffuseColor.rgb * uSunCol * .15 * pow(max(dot(normalize(vWP - cameraPosition), uSunDir), 0.), 3.);' });
    this.grassMesh = new THREE.Mesh(g, m); this.grassMesh.frustumCulled = false; this.grassMesh.receiveShadow = true; this.scene.add(this.grassMesh);
  }

  /** Startar inläsningen av alla kartrutor, närmast först. */
  stream(x, z, mirror, onTile) {
    const river = this.riverMat = waterMaterial(true, mirror), lake = waterMaterial(false, mirror); this.lakeMesh = new THREE.Mesh(new THREE.PlaneGeometry(60000, 60000, 24, 24).rotateX(-Math.PI / 2), lake); this.lakeMesh.frustumCulled = false; this.scene.add(this.lakeMesh); this.riverMeshes = [];
    const Q = this.queue = [...this.W.tiles, { f: 'omland.obj', x: 0, z: 0, far: true }]; let id = 0; const wait = new Map(); this.focus = { x, z }; const d = t => t.far ? 3000 : Math.hypot(t.x - this.focus.x, t.z - this.focus.z);
    const add = (t, out) => { const g = new THREE.Group(); for (const k in out) { const o = out[k], b = new THREE.BufferGeometry(); b.setAttribute('position', new THREE.BufferAttribute(o.pos, 3)); const ib = new THREE.InterleavedBuffer(o.nor, 4); b.setAttribute('normal', new THREE.InterleavedBufferAttribute(ib, 3, 0, true)); b.setAttribute('aSeed', new THREE.InterleavedBufferAttribute(ib, 1, 3, true)); b.setAttribute('uv', new THREE.BufferAttribute(o.uv, 2)); b.setAttribute('aCol', new THREE.BufferAttribute(o.col, 4)); b.computeBoundingSphere(); const m = new THREE.Mesh(b, k === 'water' ? river : TILE_MATERIALS[k]); m.receiveShadow = k !== 'water'; m.castShadow = k === 'wall' || k === 'roof'; m.renderOrder = k === 'ground' ? 1 : k === 'road' ? 2 : k === 'mark' ? 3 : 0; if (k === 'water') this.riverMeshes.push(m); if (t.far) m.receiveShadow = false; g.add(m); } this.tiles.set(t.f, g); this.scene.add(g); this.loaded++; onTile(t); };
    const local = async t => parseTile(await get(`${this.base}/models/${t.f}`), this.mtl, this.slope);
    const next = w => { if (!Q.length) { w?.terminate(); return; } Q.sort((a, b) => d(a) - d(b)); const t = Q.shift(); if (w) { wait.set(++id, t); w.postMessage({ id, url: new URL(`${this.base}/models/${t.f}`, document.baseURI).href }); } else local(t).then(o => { add(t, o); next(); }, e => { onTile(t, e); next(); }); };
    let ok = 0; for (let i = 0; i < 3; i++) { let w; try { w = new Worker(new URL('./objworker.js', import.meta.url), { type: 'module' }); } catch { break; } ok++; const mine = new Set(); w.onmessage = ({ data }) => { const t = wait.get(data.id); wait.delete(data.id); data.error ? onTile(t, data.error) : add(t, data.out); next(w); }; w.onerror = () => { w.terminate(); for (const [k, t] of wait) { Q.push(t); wait.delete(k); } if (!this.fall) { this.fall = 1; next(null); } }; w.postMessage({ init: 1, mtl: this.mtlText, H: this.H, W: { x0: this.W.x0, z0: this.W.z0, ng: this.W.ng, grid: this.W.grid, size: this.W.size } }); next(w); }
    if (!ok) next(null);
  }

  /** Fyller närzonen med riktiga trädmodeller, stolpar och bilar när man rört sig. */
  update(cam, near, treeRange) {
    const { x, z } = cam; U.uNear.value = near; const o = new THREE.Object3D();
    if (!this.at || Math.hypot(x - this.at.x, z - this.at.z) > 12 || this.at.near !== near) {
      this.at = { x, z, near }; const R = near + 14, T = this.T, c = [0, 0, 0, 0, 0]; for (let i = Math.floor((x - R) / 25); i <= Math.floor((x + R) / 25); i++) for (let j = Math.floor((z - R) / 25); j <= Math.floor((z + R) / 25); j++) for (const t of this.T.cells.get(i * 4096 + j) || []) { const k = T.k[t]; if (c[k] >= 3200 || Math.hypot(T.x[t] - x, T.z[t] - z) > R) continue; o.position.set(T.x[t], T.y[t], T.z[t]); o.rotation.set(0, t * 2.4, 0); const s = T.s[t]; o.scale.set(s, s * (.92 + (t % 17) * .01), s); o.updateMatrix(); for (const m of this.treeInst[k]) m.setMatrixAt(c[k], o.matrix); c[k]++; }
      this.treeInst.forEach((ms, k) => ms.forEach(m => { m.count = c[k]; m.instanceMatrix.needsUpdate = true; }));
    }
    for (const f of this.near) { if (f.at && Math.hypot(x - f.at.x, z - f.at.z) < f.radius * .08) continue; f.at = { x, z }; let n = 0; for (const p of f.list) { if (n >= f.cap || p.gone || Math.hypot(p.x - x, p.z - z) > f.radius) continue; o.position.set(p.x, p.y + .03, p.z); o.rotation.set(0, p.r, 0); o.scale.setScalar(p.s); o.updateMatrix(); for (const m of f.ms) { m.setMatrixAt(n, o.matrix); if (m.userData.paint && p.c) m.setColorAt(n, p.c); } n++; } for (const m of f.ms) { m.count = n; m.instanceMatrix.needsUpdate = true; if (m.instanceColor) m.instanceColor.needsUpdate = true; } }
    for (const m of this.far.children) { const s = m.geometry.boundingSphere, d = Math.hypot(s.center.x - x, s.center.z - z) - s.radius; m.visible = d < treeRange; if (m.visible) m.geometry.instanceCount = Math.ceil(m.userData.n * (d < 900 ? 1 : d < 2200 ? .6 : .35)); }
  }
}
