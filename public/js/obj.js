// Liten, snabb .obj-läsare. Slår ihop material till ett fåtal "familjer" så att en hel
// kartruta ritas med få anrop, men behåller färg, typ och ett slumpfrö per husobjekt.

export function parseMtl(text) {
  const m = {}; let c;
  for (const l of text.split('\n')) {
    const p = l.trim().split(/\s+/);
    if (p[0] === 'newmtl') c = m[p[1]] = [200, 200, 200];
    else if (p[0] === 'Kd') for (let i = 0; i < 3; i++) c[i] = Math.round(p[i + 1] * 255);
  }
  return m;
}

const WALL = { wood: 0, plaster: 1, brick: 2, metal: 3, shop: 4 }, ROOF = { tile: 0, sheet: 1, felt: 2 };
const ROAD = { road_asphalt: 0, road_parking: 0, road_path: 1, road_paving: 2, road_gravel: 3, ballast: 3, sand: 4, pitch: 5 };
// materialnamn -> [familj, typ]
export function family(n) {
  const p = n.split('_');
  if (p[0] === 'wall') return ['wall', WALL[p[1]]];
  if (p[0] === 'roof') return ['roof', ROOF[p[1]]];
  if (n === 'ground' || n === 'far') return ['ground', 0];
  if (n in ROAD) return ['road', ROAD[n]];
  if (n === 'mark_white') return ['mark', 0];
  if (n === 'water_river') return ['water', 0];
  if (n === 'clock') return ['wall', 6];
  if (n === 'quay') return ['wall', 7];
  return ['wall', 5];
}
const hash = s => { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return (h ^ (h >>> 13)) >>> 0; };

class Buf {
  constructor(T, n) { this.T = T; this.a = new T(n); this.n = 0; }
  need(k) { if (this.n + k > this.a.length) { const b = new this.T(this.a.length * 2); b.set(this.a); this.a = b; } }
  done() { return this.a.slice(0, this.n); }
}

/** Kartrutor: v, vt, f v/vt, usemtl, o. Returnerar { familj: {pos, nor, uv, col, ext} } utan index. */
export function parseTile(text, mtl, slope) {
  const v = [], t = [], out = {}; let g, col, kind, seed = 0, i = 0, first = 0, count = 0; const L = text.length;
  while (i < L) {
    let e = text.indexOf('\n', i); if (e < 0) e = L;
    const c = text.charCodeAt(i), d = text.charCodeAt(i + 1);
    if (c === 118) {                                  // v / vt
      const p = text.slice(i, e).split(' ');
      if (d === 116) t.push(+p[1], +p[2]); else v.push(+p[1], +p[2], +p[3]);
    } else if (c === 102) {                           // f
      const p = text.slice(i + 2, e).split(' '), n = p.length, a = [], b = [];
      for (const q of p) { const s = q.indexOf('/'); if (s < 0) { a.push((q - 1) * 3); b.push(-1); } else { a.push((q.slice(0, s) - 1) * 3); b.push((q.slice(s + 1) - 1) * 2); } }
      const A = a[0]; let nx = 0, ny = 0, nz = 0;
      for (let k = 1; k < n - 1; k++) {
        const B = a[k], C = a[k + 1], ux = v[B] - v[A], uy = v[B + 1] - v[A + 1], uz = v[B + 2] - v[A + 2], wx = v[C] - v[A], wy = v[C + 1] - v[A + 1], wz = v[C + 2] - v[A + 2];
        nx += uy * wz - uz * wy; ny += uz * wx - ux * wz; nz += ux * wy - uy * wx;
      }
      const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
      const m = (n - 2) * 3; g.pos.need(m * 3); g.nor.need(m * 4); g.uv.need(m * 2); g.col.need(m * 4);
      for (let k = 1; k < n - 1; k++) for (const j of [0, k, k + 1]) {
        const q = a[j], r = b[j], x = v[q], z = v[q + 2];
        g.pos.a[g.pos.n++] = x; g.pos.a[g.pos.n++] = v[q + 1]; g.pos.a[g.pos.n++] = z;
        let X = nx, Y = ny, Z = nz; if (g.smooth) [X, Y, Z] = slope(x, z);
        const N = g.nor; N.a[N.n++] = X * 127; N.a[N.n++] = Y * 127; N.a[N.n++] = Z * 127; N.a[N.n++] = seed;
        g.uv.a[g.uv.n++] = r < 0 ? 0 : t[r]; g.uv.a[g.uv.n++] = r < 0 ? 0 : t[r + 1];
        const K = g.col; K.a[K.n++] = col[0]; K.a[K.n++] = col[1]; K.a[K.n++] = col[2]; K.a[K.n++] = kind;
      }
    } else if (c === 117) {                           // usemtl
      const n = text.slice(i + 7, e).trim(), f = family(n); col = mtl[n] || [200, 200, 200]; kind = f[1];
      g = out[f[0]] ||= { pos: new Buf(Float32Array, 9216), nor: new Buf(Int8Array, 12288), uv: new Buf(Float32Array, 6144), col: new Buf(Uint8Array, 12288), smooth: f[0] === 'ground' || f[0] === 'road' || f[0] === 'mark' };
    } else if (c === 111) seed = hash(text.slice(i + 2, e)) % 127;
    i = e + 1;
  }
  const r = {}; for (const k in out) r[k] = { pos: out[k].pos.done(), nor: out[k].nor.done(), uv: out[k].uv.done(), col: out[k].col.done() };
  return r;
}

/** Modeller med normaler (bil, flygplan, träd). Returnerar { material: {pos, nor, uv} }. */
export function parseModel(text) {
  const v = [], t = [], n = [], out = {}; let g;
  for (const l of text.split('\n')) {
    const p = l.split(' ');
    if (p[0] === 'v') v.push(+p[1], +p[2], +p[3]); else if (p[0] === 'vt') t.push(+p[1], +p[2]); else if (p[0] === 'vn') n.push(+p[1], +p[2], +p[3]);
    else if (p[0] === 'usemtl') g = out[p[1].trim()] ||= { pos: [], nor: [], uv: [] };
    else if (p[0] === 'f') {
      const q = p.slice(1).map(s => s.split('/').map(x => x - 1));
      for (let k = 1; k < q.length - 1; k++) for (const [a, b, c] of [q[0], q[k], q[k + 1]]) { g.pos.push(v[a * 3], v[a * 3 + 1], v[a * 3 + 2]); g.uv.push(t[b * 2], t[b * 2 + 1]); g.nor.push(n[c * 3], n[c * 3 + 1], n[c * 3 + 2]); }
    }
  }
  return out;
}

/** Terrängens lutning ur höjdrutnätet, för mjuka marknormaler. */
export function slopeFrom(H, W) {
  const { x0, z0, ng, grid, size } = W, at = (i, j) => H[Math.max(0, Math.min(ng - 1, j)) * ng + Math.max(0, Math.min(ng - 1, i))] / 100;
  const s = (x, z) => { const u = (x - x0) / grid, w = (z0 + size - z) / grid, i = Math.floor(u), j = Math.floor(w), a = u - i, b = w - j; return (at(i, j) * (1 - a) + at(i + 1, j) * a) * (1 - b) + (at(i, j + 1) * (1 - a) + at(i + 1, j + 1) * a) * b; };
  return (x, z) => { const X = s(x - 12, z) - s(x + 12, z), Z = s(x, z - 12) - s(x, z + 12), l = Math.hypot(X, 24, Z); return [X / l, 24 / l, Z / l]; };
}
