"""Bygger hela Lidköping som Wavefront .obj från öppna kartdata.

    python tools/build_world.py data-cache public

Koordinater i alla filer: meter, X = öster, Y = upp (0 = Vänerns yta, +44 m ö.h.), Z = söder.
Origo är Nya stadens torg. Filerna kan öppnas direkt i Blender (Y upp, -Z framåt).
"""
import base64, hashlib, json, math, os, sys
from collections import Counter, defaultdict
from multiprocessing import Pool
import numpy as np, shapely
import mapbox_earcut as earcut
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box, shape
from shapely.ops import unary_union, linemerge
from shapely.strtree import STRtree

SRC, OUT = sys.argv[1], sys.argv[2]
LON0, LAT0 = 13.158, 58.504
KX, KY = 111320 * math.cos(math.radians(LAT0)), 111412.0
W0, S0, NT, TILE, G = -5000, -6000, 11, 1000, 25      # världens hörn, antal rutor, rutstorlek, rutnät
SIZE = NT * TILE
NG = SIZE // G + 1
SEA = 44.0
world = box(W0, S0, W0 + SIZE, S0 + SIZE)

proj = lambda c: np.column_stack([(c[:, 0] - LON0) * KX, (c[:, 1] - LAT0) * KY])
xy = lambda lo, la: ((lo - LON0) * KX, (la - LAT0) * KY)


def load(t):
    out = []
    for l in open(f'{SRC}/{t}.jsonl'):
        r = json.loads(l); g = shape(r['geometry'])
        g = shapely.transform(g, proj)
        if not g.is_valid: g = g.buffer(0)
        if t == 'water' or g.length > 60000:
            g = g.intersection(world.buffer(300))
        if g.is_empty or not g.intersects(world): continue
        out.append((g, r['p']))
    return out


def b64(name, a):
    """Binärdata som text, så att filerna kan ligga på vilken webbplats som helst."""
    open(f'{OUT}/data/{name}.txt', 'w').write(base64.b64encode(a.tobytes()).decode())


def rnd(*k):
    return int.from_bytes(hashlib.md5(repr(k).encode()).digest()[:4], 'big') / 2 ** 32


def polys(g):
    if g is None or g.is_empty: return []
    if g.geom_type == 'Polygon': return [g]
    return [p for q in getattr(g, 'geoms', []) for p in polys(q)]


def lines(g):
    if g is None or g.is_empty: return []
    if g.geom_type in ('LineString', 'LinearRing'): return [LineString(g.coords)]
    if g.geom_type == 'Polygon': return lines(g.boundary)
    return [p for q in getattr(g, 'geoms', []) for p in lines(q)]


# ---------------------------------------------------------------- höjdmodell
class Dem:
    def __init__(s, name):
        d = np.load(f'{SRC}/{name}.npz'); s.h = d['h']; s.z = int(d['z']); s.x0 = int(d['x0']); s.y0 = int(d['y0'])

    def px(s, x, n):
        lo = np.asarray(x) / KX + LON0; la = np.radians(np.asarray(n) / KY + LAT0); N = 2 ** s.z
        return ((lo + 180) / 360 * N - s.x0) * 256 - .5, ((1 - np.arcsinh(np.tan(la)) / np.pi) / 2 * N - s.y0) * 256 - .5

    def at(s, a, x, n):
        px, py = s.px(x, n)
        return ndi.map_coordinates(a, [py, px], order=1, mode='nearest')


def raster(gs, dem):
    im = Image.new('L', (dem.h.shape[1], dem.h.shape[0])); d = ImageDraw.Draw(im)
    for g in gs:
        for p in polys(g):
            for ring, v in [(p.exterior, 1)] + [(i, 0) for i in p.interiors]:
                c = np.array(ring.coords); a, b = dem.px(c[:, 0], c[:, 1]); d.polygon(list(zip(a, b)), fill=v)
    return np.array(im).astype(np.float32)


def nconv(a, m, s):
    return ndi.gaussian_filter(a * m, s) / np.maximum(ndi.gaussian_filter(m, s), 1e-9)


def heights(water):
    dem = Dem('dem')
    river = [g for g, p in water if p['subtype'] not in ('lake',) and p['class'] != 'swimming_pool' and g.geom_type != 'LineString']
    lake = [g for g, p in water if p['subtype'] == 'lake']
    rm, lm = raster(river, dem), raster(lake, dem)
    # vattennivå längs ån: lokalt minimum under vattenytan, utjämnat
    low = ndi.minimum_filter(np.where(rm > 0, dem.h, 999), 9)
    ok = ((low < 900) & (rm > 0)).astype(np.float32)
    W = nconv(np.where(ok > 0, low, 0), ok, 10); W = np.where(ndi.gaussian_filter(ok, 10) > 1e-7, W, 0)
    # marknivå: fyll igen vattnet från stränderna så att broar får rätt höjd
    land = 1 - ndi.binary_dilation((rm + lm) > 0, iterations=1).astype(np.float32)
    s = nconv(dem.h, land, 1.6)
    far = nconv(dem.h, land, 14); w = np.clip(ndi.gaussian_filter(land, 1.6) * 4, 0, 1)
    H = s * w + far * (1 - w)
    n, x = np.meshgrid(S0 + np.arange(NG) * G, W0 + np.arange(NG) * G, indexing='ij')
    H = dem.at(H, x, n) - SEA; W = dem.at(W, x, n) - SEA
    H = ndi.gaussian_filter(H, .6)
    near = dem.at(ndi.gaussian_filter((rm > 0).astype(np.float32), 3), x, n) > .02
    W = np.maximum(W, .02)
    H = np.where(near, np.maximum(H, W + 1.1), H)
    return np.maximum(H, .75).round(2), W.round(2)


def sample(A, x, n):
    """Exakt samma triangulering som terrängens .obj (diagonal från SV till NO)."""
    fx, fn = (np.asarray(x) - W0) / G, (np.asarray(n) - S0) / G
    i, j = np.clip(fx.astype(int), 0, NG - 2), np.clip(fn.astype(int), 0, NG - 2)
    u, v = fx - i, fn - j
    a, b, c, d = A[j, i], A[j, i + 1], A[j + 1, i + 1], A[j + 1, i]
    return np.where(u >= v, a + (b - a) * u + (c - b) * v, a + (c - d) * u + (d - a) * v)


# ---------------------------------------------------------------- obj-skrivare
class Obj:
    def __init__(s): s.v = {}; s.vt = {}; s.f = defaultdict(list); s.cur = None

    def obj(s, name): s.cur = name

    def _i(s, d, k): return d.setdefault(k, len(d) + 1)

    def tri(s, mat, P, T=None):
        """P: lista av (x, y, n); T: lista av (u, v). Konvexa polygoner, moturs utifrån."""
        ix = []
        for k, p in enumerate(P):
            a = s._i(s.v, (round(p[0], 2), round(p[1], 2), round(-p[2], 2)))
            ix.append((a, s._i(s.vt, (round(T[k][0], 2), round(T[k][1], 2))) if T else None))
        if len({a for a, _ in ix}) < 3: return
        s.f[(s.cur, mat)].append(' '.join(f'{a}/{b}' if b else f'{a}' for a, b in ix))

    def save(s, path, head):
        g = lambda x: ('%.2f' % x).rstrip('0').rstrip('.') if x else '0'
        with open(path, 'w') as f:
            f.write(f'# {head}\n# (c) OpenStreetMap contributors, Overture Maps Foundation, ODbL 1.0\nmtllib lidkoping.mtl\n')
            f.writelines(f'v {g(a)} {g(b)} {g(c)}\n' for a, b, c in s.v)
            f.writelines(f'vt {g(a)} {g(b)}\n' for a, b in s.vt)
            last = None
            for (o, m), fs in sorted(s.f.items(), key=lambda k: (k[0][0], k[0][1])):
                if o != last: f.write(f'o {o}\n'); last = o
                f.write(f'usemtl {m}\n'); f.writelines(f'f {x}\n' for x in fs)


def tess(p):
    """Triangulera polygon -> lista av tre 2D-punkter, moturs."""
    p = shapely.geometry.polygon.orient(p)
    rings = [np.array(r.coords)[:-1, :2] for r in [p.exterior, *p.interiors]]
    v = np.vstack(rings).astype(np.float64); e = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    t = earcut.triangulate_float64(v, e).reshape(-1, 3); out = []
    for a, b, c in v[t]:
        cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cr) < 1e-3: continue
        out.append((a, b, c) if cr > 0 else (a, c, b))
    return out


def grid_tris(x0, n0):
    k = TILE // G; T = []
    for j in range(k):
        for i in range(k):
            x, n = x0 + i * G, n0 + j * G
            T += [[(x, n), (x + G, n), (x + G, n + G)], [(x, n), (x + G, n + G), (x, n + G)]]
    return np.array(T, float)


def drape(o, mat, g, A, tris, tp, off, full_only=False):
    """Lägg en platt yta exakt på terrängens trianglar."""
    if g.is_empty: return
    shapely.prepare(g)
    hit = shapely.intersects(g, tp); full = np.zeros_like(hit); full[hit] = shapely.contains(g, tp[hit])
    for t in tris[full]:
        y = sample(A, t[:, 0], t[:, 1]) + off
        o.tri(mat, [(t[k, 0], y[k], t[k, 1]) for k in range(3)])
    part = np.where(hit & ~full)[0]
    if not len(part): return
    cut = shapely.intersection(tp[part], g)
    for ti, c in zip(part, cut):
        t = tris[ti]; ya = sample(A, t[:, 0], t[:, 1])
        # planets ekvation (undviker avrundningsfel längs kanten)
        M = np.linalg.solve(np.column_stack([t, np.ones(3)]), ya)
        for p in polys(c):
            if p.area < .02: continue
            for q in tess(p):
                o.tri(mat, [(a, M[0] * a + M[1] * b + M[2] + off, b) for a, b in q])


# ---------------------------------------------------------------- byggnader
PAL = {'wood': dict(white='e9e6dc', cream='e6d7a6', yellow='d9b45f', falu='7c2a1e', grey='9a9c98', blue='8fa3ae', green='8d9b80', black='34322f'),
       'plaster': dict(white='e4dfd3', yellow='dfc07c', ochre='c9964f', pink='d6a892', grey='b5b2a8', green='a9b196'),
       'brick': dict(red='8a4433', yellow='b89a66', brown='66432f', white='cfc8b8'),
       'metal': dict(white='d5d7d6', grey='8e9497', blue='54708a', red='7d3a30', beige='bdb49c', dark='474c50')}
ROOF = {'tile': dict(red='8f4530', brown='5b3d31', black='3a3938'), 'sheet': dict(black='35383a', red='70352b', green='6d8f7f', grey='7f8486'),
        'felt': dict(dark='45464a', grey='6b6c6b')}


def pick(r, items):
    t = sum(w for _, w in items); r *= t
    for k, w in items:
        r -= w
        if r <= 0: return k
    return items[-1][0]


def rect_cover(poly):
    """Täck en rätvinklig planform med maximala rektanglar (L- och T-hus får riktiga vinkeltak)."""
    c = np.array(poly.exterior.coords)[:, :2]; e = np.diff(c, axis=0); L = np.hypot(*e.T)
    ang = np.degrees(np.arctan2(e[:, 1], e[:, 0])) % 90
    k = max(range(len(L)), key=lambda i: sum(L[j] for j in range(len(L)) if abs((ang[j] - ang[i] + 45) % 90 - 45) < 4))
    th = ang[k]; o = poly.centroid
    p = affinity.rotate(poly, -th, origin=o); q = np.array(p.exterior.coords)[:-1, :2]

    def cl(v):
        v = np.sort(v); out = [[v[0]]]
        for a in v[1:]:
            (out[-1].append(a) if a - out[-1][-1] < .7 else out.append([a]))
        return [float(np.mean(a)) for a in out]
    X, Y = cl(q[:, 0]), cl(q[:, 1])
    if not (2 <= len(X) <= 12 and 2 <= len(Y) <= 12): return None
    I = np.array([[p.contains(Point((X[i] + X[i + 1]) / 2, (Y[j] + Y[j + 1]) / 2)) for i in range(len(X) - 1)] for j in range(len(Y) - 1)])
    left = I.copy(); R = []
    while left.any():
        best = None
        for j0 in range(I.shape[0]):
            for i0 in range(I.shape[1]):
                for j1 in range(j0, I.shape[0]):
                    if not I[j1, i0]: break
                    for i1 in range(i0, I.shape[1]):
                        if not I[j0:j1 + 1, i0:i1 + 1].all(): break
                        a = sum((X[i + 1] - X[i]) * (Y[j + 1] - Y[j]) for j in range(j0, j1 + 1) for i in range(i0, i1 + 1) if left[j, i])
                        a += 1e-3 * (X[i1 + 1] - X[i0]) * (Y[j1 + 1] - Y[j0])
                        if best is None or a > best[0]: best = (a, j0, j1, i0, i1)
        _, j0, j1, i0, i1 = best; left[j0:j1 + 1, i0:i1 + 1] = False
        R.append((X[i0], Y[j0], X[i1 + 1], Y[j1 + 1]))
        if len(R) > 6: return None
    R = [r for r in R if min(r[2] - r[0], r[3] - r[1]) > .8]
    if not R: return None
    U = unary_union([box(*r) for r in R])
    if U.geom_type != 'Polygon' or U.symmetric_difference(p).area > .09 * p.area: return None
    return affinity.rotate(U, th, origin=o), R, th, (o.x, o.y)


def walls(o, mat, ring, yb, y0, y1, floors, bay=3.0):
    for p, q in zip(ring[:-1], ring[1:]):
        L = math.dist(p, q)
        if L < .05: continue
        n = max(1, round(L / bay)) if L > 2.1 and floors else 0
        fh = (y1 - y0) / max(floors, 1); v0 = (yb - y0) / fh if fh else 0
        u0, u1 = (0, n) if n else (-1, -1)
        o.tri(mat, [(p[0], yb, p[1]), (q[0], yb, q[1]), (q[0], y1, q[1]), (p[0], y1, p[1])],
              [(u0, v0), (u1, v0), (u1, max(floors, 1)), (u0, max(floors, 1))])


def bx(o, mat, x0, x1, y0, y1, n0, n1, th=0, c=(0, 0), top=None):
    ca, sa = math.cos(math.radians(th)), math.sin(math.radians(th))
    R = lambda x, n: (c[0] + (x - c[0]) * ca - (n - c[1]) * sa, c[1] + (x - c[0]) * sa + (n - c[1]) * ca)
    q = [R(x0, n0), R(x1, n0), R(x1, n1), R(x0, n1)]
    walls(o, mat, q + q[:1], y0, y0, y1, 0)
    o.tri(top or mat, [(a, y1, b) for a, b in q], [(0, 0), (x1 - x0, 0), (x1 - x0, n1 - n0), (0, n1 - n0)])


def gable(o, wall, roof, r, th, c, ye, pitch, over=.5, gwin=False, maxrise=5.5, hip=False):
    """Sadeltak (eller valmat) över en rektangel r i husets lokala system."""
    ca, sa = math.cos(math.radians(th)), math.sin(math.radians(th))
    lx = r[2] - r[0] >= r[3] - r[1]
    L, W = (r[2] - r[0], r[3] - r[1]) if lx else (r[3] - r[1], r[2] - r[0])
    mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2

    def P(s, t, y):
        x, n = (mx + s, my + t) if lx else (mx - t, my + s)
        return (c[0] + (x - c[0]) * ca - (n - c[1]) * sa, y, c[1] + (x - c[0]) * sa + (n - c[1]) * ca)
    h = W / 2; l = L / 2; rise = min(h * math.tan(math.radians(pitch)), maxrise); k = rise / h; yr = ye + rise + .12
    H, E, yo = h + over, l + (over if not hip else over), ye - over * k + .12
    sl = math.hypot(H, rise + over * k)
    if hip:
        rl = max(l - h, 0)
        for s in (1, -1):
            o.tri(roof, [P(-s * E, -s * H, yo), P(s * E, -s * H, yo), P(s * rl, 0, yr), P(-s * rl, 0, yr)][:4 if rl else 3],
                  [(0, 0), (2 * E, 0), (E + rl, sl), (E - rl, sl)][:4 if rl else 3])
            o.tri(roof, [P(s * E, -s * H, yo), P(s * E, s * H, yo), P(s * rl, 0, yr)], [(0, 0), (2 * H, 0), (H, sl)])
            o.tri('trim_white', [P(-s * E, -s * H, yo - .2), P(s * E, -s * H, yo - .2), P(s * E, -s * H, yo), P(-s * E, -s * H, yo)])
            o.tri('trim_white', [P(s * E, -s * H, yo - .2), P(s * E, s * H, yo - .2), P(s * E, s * H, yo), P(s * E, -s * H, yo)])
        return P, yr
    for s in (1, -1):
        o.tri(roof, [P(-s * E, -s * H, yo), P(s * E, -s * H, yo), P(s * E, 0, yr), P(-s * E, 0, yr)], [(0, 0), (2 * E, 0), (2 * E, sl), (0, sl)])
        o.tri('trim_white', [P(-s * E, -s * H, yo - .18), P(s * E, -s * H, yo - .18), P(s * E, -s * H, yo), P(-s * E, -s * H, yo)])
        for t in (1, -1):       # vindskivor
            a, b = (P(s * E, -H * s, yo), P(s * E, 0, yr)) if t == 1 else (P(s * E, 0, yr), P(s * E, H * s, yo))
            o.tri('trim_white', [(a[0], a[1] - .22, a[2]), (b[0], b[1] - .22, b[2]), b, a])
        o.tri(wall, [P(s * l, -s * h, ye), P(s * l, s * h, ye), P(s * l, 0, ye + rise)], [(-1, 0)] * 3)
        if gwin and rise > 2.4:
            y = ye + .1; e = l + .03
            o.tri(wall, [P(s * e, -s * .9, y), P(s * e, s * .9, y), P(s * e, s * .9, y + 1.9), P(s * e, -s * .9, y + 1.9)], [(0, 1.1), (1, 1.1), (1, 1.95), (0, 1.95)])
    return P, yr


def cyl(o, mat, x, n, r0, r1, y0, y1, k=16, cap=None):
    a = [2 * math.pi * i / k for i in range(k + 1)]
    for i in range(k):
        p = lambda t, r, y: (x + r * math.cos(t), y, n + r * math.sin(t))
        if r1 > .01: o.tri(mat, [p(a[i], r0, y0), p(a[i + 1], r0, y0), p(a[i + 1], r1, y1), p(a[i], r1, y1)], [(-1, 0)] * 4)
        else: o.tri(mat, [p(a[i], r0, y0), p(a[i + 1], r0, y0), (x, y1, n)], [(-1, 0)] * 3)
    if cap: o.tri(cap, [(x + r1 * math.cos(t), y1, n + r1 * math.sin(t)) for t in a[:-1]], [(0, 0)] * k)


def building(o, b, H):
    g, st = b['g'], b['s']; key = b['id']; r = lambda k: rnd(key, k)
    for poly in polys(g):
        poly = poly.simplify(.25)
        if poly.area < 4: continue
        poly = shapely.geometry.polygon.orient(poly)
        c = np.array(poly.exterior.coords); hs = sample(H, c[:, 0], c[:, 1])
        y0 = float(hs.mean()) + .25; yb = float(hs.min()) - .4
        kind = st['kind']; ye = y0 + st['eave']; wall, roof = st['wall'], st['roof']
        rc = rect_cover(poly) if st['pitch'] else None
        if kind == 'radhus':
            _, R, th, o0 = rect_cover(poly); q = R[0]; ring = list(affinity.rotate(box(*q), th, origin=o0).exterior.coords)
            ring = list(Polygon(ring).exterior.coords) if Polygon(ring).exterior.is_ccw else ring[::-1]
            walls(o, 'wall_wood_falu', ring, yb, y0, y0 + 7.4, 2, 2.6)
            cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
            gable(o, 'wall_wood_falu', 'roof_sheet_black', q, th, o0, y0 + 7.4, 42, .7, hip=True, maxrise=9)
            C = affinity.rotate(Point(cx, cy), th, origin=o0); t = y0 + 13.6
            sq = lambda w: (cx - w, cy - w, cx + w, cy + w)

            def tower(w, a, z, m, fl=0):
                rr = list(shapely.geometry.polygon.orient(affinity.rotate(box(*sq(w)), th, origin=o0)).exterior.coords)
                walls(o, m, rr, a, a, z, fl, 2.4)
                o.tri('trim_white', [(p[0], z, p[1]) for p in rr[:-1]])
            tower(3.4, t - 2, t + 3.4, 'wall_wood_falu', 1); tower(3.8, t + 3.4, t + 3.7, 'trim_white')
            gable(o, 'trim_white', 'roof_sheet_black', sq(3.4), th, o0, t + 3.6, 45, .5, hip=True)
            tower(1.6, t + 5, t + 8.4, 'trim_white'); gable(o, 'trim_white', 'roof_sheet_black', sq(1.7), th, o0, t + 8.4, 62, .3, hip=True)
            cyl(o, 'metal_gold', C.x, C.y, .07, .04, t + 11.4, t + 14.2, 6)
            for k in range(4):   # tornur
                a = math.radians(th + 90 * k); d = (math.cos(a), math.sin(a)); e = (-d[1], d[0]); m = []
                for i in range(20):
                    s = 2 * math.pi * i / 20; w, z = 1.05 * math.cos(s), 1.05 * math.sin(s)
                    m.append((C.x + d[0] * 3.46 + e[0] * w, t + 1.9 + z, C.y + d[1] * 3.46 + e[1] * w))
                o.tri('clock', m, [(.5 + .5 * math.cos(2 * math.pi * i / 20), .5 + .5 * math.sin(2 * math.pi * i / 20)) for i in range(20)])
            continue
        if kind == 'church' and rc:
            U, R, th, o0 = rc; tw = st['tower']
            walls(o, wall, list(shapely.geometry.polygon.orient(U).exterior.coords), yb, y0, ye, 1, 5)
            for q in R: gable(o, wall, roof, q, th, o0, ye, 48, .35, maxrise=8)
            if tw:
                m = poly.minimum_rotated_rectangle; mc = np.array(m.exterior.coords)[:-1]
                e = [((mc[i] + mc[(i + 1) % 4]) / 2, math.dist(mc[i], mc[(i + 1) % 4])) for i in range(4)]
                w = min(e, key=lambda k: k[0][0] + (0 if k[1] < min(x[1] for x in e) + 1 else 1e6))   # västgaveln
                ce = np.array(m.centroid.coords[0]); d = (ce - w[0]) / np.linalg.norm(ce - w[0]); s = st['tw'] / 2
                T = w[0] + d * s; a = math.degrees(math.atan2(d[1], d[0]))
                sq = affinity.rotate(box(T[0] - s, T[1] - s, T[0] + s, T[1] + s), a, origin=tuple(T))
                walls(o, wall, list(shapely.geometry.polygon.orient(sq).exterior.coords), yb, y0, y0 + tw, 3, 5)
                q = (T[0] - s, T[1] - s, T[0] + s, T[1] + s)
                gable(o, wall, roof, q, a, tuple(T), y0 + tw, 45, .3, hip=True)
                cyl(o, roof, T[0], T[1], s * .72, .02, y0 + tw + s * .3, y0 + tw + st['spire'], 8)
                cyl(o, 'metal_gold', T[0], T[1], .08, .05, y0 + tw + st['spire'] - .5, y0 + tw + st['spire'] + 2, 6)
            continue
        if rc:
            U, R, th, o0 = rc; U = shapely.geometry.polygon.orient(U)
            walls(o, wall, list(U.exterior.coords), yb, y0, ye, st['fl'], st['bay'])
            for i, q in enumerate(R):
                P, yr = gable(o, wall, roof, q, th, o0, ye, st['pitch'], st['over'], st.get('gwin'), st.get('maxrise', 5.5), hip=st.get('hip', False) and len(R) == 1)
                if i == 0 and st.get('chim'):
                    L = max(q[2] - q[0], q[3] - q[1]); p = P(L * (r('ch') - .5) * .5, .55, 0)
                    bx(o, 'wall_brick_red', p[0] - .4, p[0] + .4, yr - 1.4, yr + .9, p[2] - .3, p[2] + .3, th, (p[0], p[2]), 'roof_felt_dark')
        else:
            walls(o, wall, list(poly.exterior.coords), yb, y0, ye + .4, st['fl'], st['bay'])
            for i in poly.interiors: walls(o, wall, list(i.coords), yb, y0, ye + .4, st['fl'], st['bay'])
            for q in tess(poly): o.tri(roof if 'felt' in roof else 'roof_felt_dark', [(a, ye + .15, b_) for a, b_ in q], [(a, b_) for a, b_ in q])
            ring = poly.exterior.coords
            for p, q in zip(ring[:-1], ring[1:]):    # krönplåt, insida
                o.tri('roof_sheet_grey', [(q[0], ye + .15, q[1]), (p[0], ye + .15, p[1]), (p[0], ye + .42, p[1]), (q[0], ye + .42, q[1])], [(0, 0)] * 4)
            if poly.area > 500:
                m = poly.representative_point()
                for k in range(min(6, int(poly.area / 500))):   # ventilation på taket
                    x, n = m.x + (r(('vx', k)) - .5) * 30, m.y + (r(('vn', k)) - .5) * 30; w = 1 + r(('w', k)) * 1.4
                    if poly.buffer(-4).contains(Point(x, n)): bx(o, 'wall_metal_grey', x - w, x + w, ye, ye + 1.2 + w * .5, n - 1, n + 1)
        if st.get('balc'):
            ring = list((rc[0] if rc else poly).exterior.coords); fh = st['eave'] / st['fl']
            for i, (p, q) in enumerate(zip(ring[:-1], ring[1:])):
                L = math.dist(p, q); n = round(L / st['bay'])
                if L < 14 or (st['balc'] == 1 and (q[1] - p[1]) < 0 and abs(q[1] - p[1]) > abs(q[0] - p[0])): continue
                d = ((q[0] - p[0]) / L, (q[1] - p[1]) / L); a = math.degrees(math.atan2(d[1], d[0]))
                for k in range(1, n - 1, 3):
                    s = (k + .5) * L / n; X = (p[0] + d[0] * s, p[1] + d[1] * s)
                    for f in range(1, st['fl']):
                        y = y0 + f * fh
                        bx(o, 'concrete', X[0] - 1.6, X[0] + 1.6, y - .16, y, X[1] - 1.4, X[1], a, X)
                        bx(o, 'balcony', X[0] - 1.6, X[0] + 1.6, y, y + 1.0, X[1] - 1.4, X[1] - 1.33, a, X)
                        for sx in (-1.6, 1.54): bx(o, 'balcony', X[0] + sx, X[0] + sx + .06, y, y + 1.0, X[1] - 1.4, X[1], a, X)


def style(g, p, zone, centrum, farm):
    """Välj hustyp. Höjder saknas nästan helt i källdata och uppskattas därför från klass, yta och läge."""
    cls = p['class']; a = g.area; key = p['id']; r = lambda k: rnd(key, k); nm = (p['names'] or {}).get('primary', ''); fl = p['num_floors']
    S = dict(kind='house', bay=3.0, over=.5, pitch=0)
    if nm == 'Lidköpings rådhus': return dict(S, kind='radhus', eave=7.4, fl=2, wall='wall_wood_falu', roof='roof_sheet_black', pitch=40)
    if nm == 'Sankt Nicolai kyrka': return dict(S, kind='church', eave=9.5, fl=1, wall='wall_plaster_white', roof='roof_sheet_black', pitch=45, tower=26, tw=8.8, spire=22)
    if cls in ('church', 'chapel'):
        if nm in ('Hovby kyrka', 'Råda kyrka', 'Sävare kyrka'):
            return dict(S, kind='church', eave=6, fl=1, wall='wall_plaster_white', roof='roof_tile_black', pitch=45, tower=13, tw=6.5, spire=9)
        return dict(S, eave=5.5, fl=1, bay=4, wall='wall_brick_' + pick(r('c'), [('yellow', 2), ('red', 2), ('white', 1)]), roof='roof_sheet_black', pitch=28, maxrise=6)
    if nm == 'R-skrapan': return dict(S, eave=8 * 3.1, fl=8, wall='wall_brick_yellow', roof='roof_felt_dark')
    if nm == 'Lidköpings resecentrum': return dict(S, eave=7, fl=2, wall='wall_plaster_yellow', roof='roof_tile_red', pitch=32, chim=1)
    if nm == 'Panncentralen': return dict(S, eave=12, fl=3, bay=4, wall='wall_brick_red', roof='roof_felt_dark')
    if cls == 'hospital': return dict(S, eave=5 * 3.4, fl=5, wall='wall_brick_yellow', roof='roof_felt_grey')
    small = a < 48
    if cls in ('garage', 'garages', 'shed', 'carport', 'hut', 'shelter', 'roof') or (small and cls is None):
        w = pick(r('w'), [('falu', 4), ('white', 4), ('cream', 2), ('grey', 2), ('green', 1)])
        return dict(S, eave=2.3 + r('h') * .3, fl=0, over=.25, wall='wall_wood_' + w, roof=pick(r('r'), [('roof_tile_red', 2), ('roof_tile_black', 2), ('roof_sheet_black', 2)]), pitch=22)
    if cls == 'barn' or (farm and a > 230):
        return dict(S, eave=4.4 + r('h') * 1.5, fl=0, wall='wall_wood_falu', roof=pick(r('r'), [('roof_sheet_grey', 3), ('roof_tile_red', 2), ('roof_sheet_black', 1)]), pitch=33, maxrise=6.5)
    if cls in ('school', 'kindergarten', 'civic', 'college'):
        n = fl or (1 if cls == 'kindergarten' or a < 500 else 2)
        return dict(S, eave=n * 3.6, fl=n, bay=2.6, wall='wall_brick_' + pick(r('w'), [('red', 3), ('yellow', 2), ('brown', 1)]), roof='roof_sheet_black' if a < 1500 else 'roof_felt_dark', pitch=16 if a < 1500 else 0)
    ind = cls in ('industrial', 'retail', 'warehouse', 'commercial', 'supermarket', 'sports_hall', 'stadium', 'service', 'fire_station') or zone == 'ind'
    if ind and a > 60 or (a > 1700 and not centrum and cls != 'apartments'):
        n = 1 if a > 500 else 1 + (r('n') < .4)
        shop = cls in ('retail', 'supermarket', 'commercial')
        return dict(S, eave=(4.2 + min(a, 5000) ** .5 * .06) * (1 if n == 1 else 1.5), fl=n, bay=5, wall='wall_metal_' + pick(r('w'), [('white', 4), ('grey', 4), ('blue', 2), ('red', 1), ('beige', 2), ('dark', 2)]) if not shop or r('b') < .7 else 'wall_shop_red', roof='roof_felt_' + pick(r('r'), [('dark', 2), ('grey', 1)]))
    if centrum and a > 75:
        n = fl or (2 if a < 330 else pick(r('n'), [(2, 2), (3, 5), (4, 1)]))
        shop = a > 150 and r('s') < .75
        w = ('wall_wood_' + pick(r('w'), [('cream', 3), ('falu', 2), ('white', 3), ('yellow', 2), ('grey', 1)])) if a < 330 and r('m') < .7 else \
            ('wall_shop_' if shop else 'wall_plaster_') + pick(r('w'), [('white', 3), ('yellow', 4), ('ochre', 2), ('pink', 2), ('grey', 2), ('green', 1)] if r('br') < .7 or not shop else [('red', 1)])
        return dict(S, eave=n * 3.15 + .4, fl=n, bay=2.7, wall=w, roof=pick(r('r'), [('roof_tile_red', 5), ('roof_sheet_black', 2), ('roof_sheet_green', .6), ('roof_tile_black', 1)]), pitch=30 if a < 1800 else 0, chim=1, hip=r('hip') < .25)
    if cls == 'apartments' or (zone == 'res' and a > 330 and cls not in ('terrace', 'semidetached_house', 'detached', 'house')):
        n = fl or pick(r('n'), [(2, 2), (3, 6), (4, 1.5)])
        w = pick(r('w'), [('wall_brick_yellow', 3), ('wall_brick_red', 4), ('wall_plaster_white', 2), ('wall_plaster_yellow', 2), ('wall_brick_brown', 1)])
        return dict(S, eave=n * 2.85, fl=n, bay=2.9, wall=w, roof=pick(r('r'), [('roof_tile_red', 3), ('roof_tile_black', 2), ('roof_felt_dark', 1)]), pitch=18, maxrise=3.2, balc=pick(r('b'), [(1, 5), (2, 1), (0, 1)]))
    # småhus
    t = r('t'); n = fl or (2 if t < .32 else 1); hi = n == 1 and t < .72
    if cls == 'terrace': n = 2 if t < .5 else 1; hi = False
    fam = r('f')
    w = 'wall_wood_' + pick(r('w'), [('white', 5), ('cream', 4), ('yellow', 2), ('falu', 4 if not farm else 9), ('grey', 2), ('blue', 1), ('green', 1), ('black', .4)]) if fam < .62 else \
        ('wall_brick_' + pick(r('w'), [('red', 4), ('yellow', 3), ('brown', 2), ('white', 2)]) if fam < .86 else 'wall_plaster_' + pick(r('w'), [('white', 3), ('yellow', 2), ('grey', 1), ('pink', .5)]))
    return dict(S, eave=n * 2.7 + (.5 if hi else .1), fl=n, bay=2.8, wall=w, roof='roof_tile_' + pick(r('r'), [('red', 6), ('black', 4), ('brown', 2)]), pitch=42 if hi else (24 if n == 1 else 27), gwin=hi, chim=r('c') < .8, over=.45)


# ---------------------------------------------------------------- vägar och yta
WID = dict(primary=9.5, secondary=8.2, tertiary=7.2, residential=6, unclassified=5.8, service=4, living_street=5, pedestrian=6, footway=2.2, path=2.8,
           track=2.8, unknown=3, steps=2.2, cycleway=3, bridleway=2)
CAR = ('primary', 'secondary', 'tertiary', 'residential', 'unclassified', 'service', 'living_street', 'unknown')
D = {}      # delas med processerna via fork


def tile(ij):
    i, j = ij; x0, n0 = W0 + i * TILE, S0 + j * TILE; t = box(x0, n0, x0 + TILE, n0 + TILE); H, W = D['H'], D['W']
    o = Obj(); tris = grid_tris(x0, n0); tp = shapely.polygons(tris)
    near = lambda k, b=0: [D[k][q] for q in D[k + '_tree'].query(t.buffer(b))]
    cut = lambda k: unary_union([g.intersection(t) for g in near(k)])
    water = cut('waterp'); lake = cut('lakep'); wet = unary_union([water, lake])
    land = t.difference(wet)
    o.obj('terrain'); drape(o, 'ground', land, H, tris, tp, 0)
    o.obj('water'); drape(o, 'water_river', water.difference(lake.buffer(.01)), W, tris, tp, 0)
    # kajer och strandbrinkar
    o.obj('banks'); inner = t.buffer(-.01)
    for g, lv in [(water, W), (lake, W * 0)]:
        for ln in lines(unary_union([p.boundary for p in polys(g)])):
            for s in lines(ln.intersection(inner)):
                c = np.array(shapely.segmentize(s, 12).coords)[:, :2]
                hh, ww = sample(H, c[:, 0], c[:, 1]), sample(lv, c[:, 0], c[:, 1]) - 1.2
                m = 'quay' if D['town'].contains(s.centroid) else 'bank'
                for k in range(len(c) - 1):
                    a, b = c[k], c[k + 1]; e = b - a; L = float(np.hypot(*e))
                    if L < .05: continue
                    md = (a + b) / 2 + np.array([e[1], -e[0]]) / L * .3
                    if not wet.contains(Point(md)): a, b = b, a; ha, hb, wa, wb = hh[k + 1], hh[k], ww[k + 1], ww[k]
                    else: ha, hb, wa, wb = hh[k], hh[k + 1], ww[k], ww[k + 1]
                    o.tri(m, [(a[0], wa, a[1]), (b[0], wb, b[1]), (b[0], hb, b[1]), (a[0], ha, a[1])], [(0, wa), (L, wb), (L, hb), (0, ha)])
    # beläggning, lager för lager utan överlapp
    o.obj('roads'); used = None
    for k, off in [('asphalt', .05), ('plaza', .05), ('path', .04), ('gravel', .035), ('apron', .04), ('parking', .03), ('pitch', .03), ('sand', .02)]:
        g = cut(k)
        if used is not None and not g.is_empty: g = g.difference(used)
        if k in ('parking', 'pitch', 'sand') and not g.is_empty: g = g.difference(wet)
        g = g.simplify(.03) if not g.is_empty else g
        drape(o, dict(asphalt='road_asphalt', plaza='road_paving', path='road_path', gravel='road_gravel', apron='road_asphalt', parking='road_parking', pitch='pitch', sand='sand')[k], g, H, tris, tp, off)
        used = g.buffer(.001) if used is None else unary_union([used, g.buffer(.001)])
    o.obj('markings')
    drape(o, 'mark_white', cut('mark'), H, tris, tp, .07)
    o.obj('rail')
    drape(o, 'ballast', cut('ballast'), H, tris, tp, .06); drape(o, 'sleeper', cut('sleeper'), H, tris, tp, .12); drape(o, 'steel', cut('steel'), H, tris, tp, .24)
    # broar och bryggor
    o.obj('bridges'); deck = D['decks'].intersection(t)
    for p in polys(deck):
        for s in lines(p.boundary.difference(D['bank_buf']).intersection(inner)):
            if s.length < 1.5: continue
            c = np.array(shapely.segmentize(s, 2.5).coords)[:, :2]; hh = sample(H, c[:, 0], c[:, 1])
            e = c[1] - c[0]; md = (c[0] + c[1]) / 2 + np.array([e[1], -e[0]]) / max(np.hypot(*e), 1e-6) * .2
            if p.contains(Point(md)): c, hh = c[::-1], hh[::-1]
            for k in range(len(c) - 1):
                a, b = c[k], c[k + 1]
                q = lambda ya, yb: [(a[0], hh[k] + ya, a[1]), (b[0], hh[k + 1] + ya, b[1]), (b[0], hh[k + 1] + yb, b[1]), (a[0], hh[k] + yb, a[1])]
                o.tri('concrete', q(-.75, .12))
                for ya, yb in ((1.0, 1.1), (.55, .6), (.25, .3)): o.tri('railing', q(ya, yb))
                bx(o, 'railing', a[0] - .04, a[0] + .04, hh[k], hh[k] + 1.05, a[1] - .04, a[1] + .04)
    for p in near('piers'):
        if not t.contains(p.representative_point()): continue
        q = shapely.geometry.polygon.orient(p); y = .8
        walls(o, 'pier', list(q.exterior.coords), y - .45, y, y, 0)
        for a in tess(q): o.tri('pier', [(u, y, v) for u, v in a], [(u, v) for u, v in a])
        for s in lines(q.exterior):
            for d in np.arange(0, s.length, 6): c = s.interpolate(d); cyl(o, 'pier', c.x, c.y, .13, .13, -1.5, 1.1, 6)
    for k in D['b_tree'].query(t):
        b = D['b'][k]
        if t.contains(b['g'].centroid): o.obj(f'hus_{k}'); building(o, b, H)
    for f in D['extras']:
        if t.contains(Point(f[1], f[2])): o.obj(f[0]); extra(o, f, float(sample(H, f[1], f[2])))
    if not o.f: return None
    name = f'tile_{i:02d}_{j:02d}.obj'
    o.save(f'{OUT}/models/{name}', f'Lidkoping ruta {i},{j}')
    return dict(f=name, x=x0 + TILE // 2, z=-(n0 + TILE // 2), kb=os.path.getsize(f'{OUT}/models/{name}') // 1024)


def extra(o, f, y):
    k, x, n = f[:3]
    if k == 'chimney': cyl(o, 'wall_brick_red', x, n, 2, 1.3, y, y + 42, 16, 'roof_felt_dark')
    if k == 'water_tower':
        r = max(f[3], 4)
        if f[4]: cyl(o, 'wall_brick_red', x, n, r, r, y - .5, y + 24, 24); cyl(o, 'trim_white', x, n, r + .4, r + .4, y + 24, y + 24.6, 24); cyl(o, 'roof_sheet_green', x, n, r + .5, .02, y + 24.6, y + 31, 24)
        else: cyl(o, 'concrete', x, n, 3.2, 3.2, y - .5, y + 24, 24); cyl(o, 'concrete', x, n, 3.2, 11, y + 24, y + 31, 32); cyl(o, 'concrete', x, n, 11, 11, y + 31, y + 34, 32, 'roof_felt_grey')
    if k == 'mast':
        for a in range(3):
            c, s = math.cos(a * 2.094), math.sin(a * 2.094); cyl(o, 'steel', x + c * .8, n + s * .8, .09, .05, y, y + 55, 5)
        for h in range(0, 54, 3):
            for a in range(3):
                p, q = [(x + .8 * math.cos(b * 2.094), n + .8 * math.sin(b * 2.094)) for b in (a, a + 1)]
                o.tri('steel', [(p[0], y + h, p[1]), (q[0], y + h + 3, q[1]), (q[0], y + h + 3.12, q[1]), (p[0], y + h + .12, p[1])])
        for h in (44, 50): cyl(o, 'trim_white', x + 1.2, n, .5, .5, y + h, y + h + 1.2, 10, 'trim_white')
    if k == 'tank': cyl(o, 'wall_metal_white', x, n, f[3], f[3], y - .4, y + 11, 28); cyl(o, 'wall_metal_white', x, n, f[3], .02, y + 11, y + 12.5, 28)
    if k == 'bell_tower':
        for sx in (-1.6, 1.6):
            for sn in (-1.6, 1.6): bx(o, 'wall_wood_falu', x + sx - .2, x + sx + .2, y, y + 7, n + sn - .2, n + sn + .2)
        gable(o, 'wall_wood_falu', 'roof_tile_black', (x - 2, n - 2, x + 2, n + 2), 0, (x, n), y + 7, 50, .4, hip=True)
    if k == 'fountain': cyl(o, 'concrete', x, n, f[3], f[3], y, y + .6, 20); cyl(o, 'water_river', x, n, f[3] * .92, .5, y + .62, y + .66, 20)
    if k == 'pump': cyl(o, 'metal_green', x, n, .35, .25, y, y + 2.2, 10, 'metal_green'); cyl(o, 'metal_gold', x, n, .3, .02, y + 2.2, y + 2.8, 10)


def main():
    os.makedirs(f'{OUT}/models', exist_ok=True); os.makedirs(f'{OUT}/data', exist_ok=True)
    for f in os.listdir(f'{OUT}/models'):
        if f.startswith('tile_'): os.remove(f'{OUT}/models/{f}')
    water, seg, land, use, cover, infra, blds, place = [load(t) for t in ('water', 'segment', 'land', 'land_use', 'land_cover', 'infrastructure', 'building', 'place')]
    H, W = heights(water); D.update(H=H, W=W)
    print('höjd', H.min(), H.max(), 'åns nivå', np.percentile(W, [1, 50, 99]))
    poly = lambda L, f: [q for g, p in L if f(p) for q in polys(g)]
    lakep = poly(water, lambda p: p['subtype'] == 'lake'); waterp = poly(water, lambda p: p['subtype'] != 'lake')
    lake_u = unary_union(lakep); wet = unary_union(waterp + lakep)
    cx = Point(*xy(13.1577, 58.503)).buffer(480)
    resid = unary_union(poly(use, lambda p: p['class'] == 'residential')); indz = unary_union(poly(use, lambda p: p['class'] in ('industrial', 'retail', 'brownfield')))
    farmy = unary_union(poly(use, lambda p: p['class'] == 'farmyard'))
    town = unary_union([cx.buffer(500), indz.buffer(20)]); D['town'] = town
    for z in (resid, indz, farmy): shapely.prepare(z)

    # byggnader
    B = []
    for g, p in blds:
        if p['is_underground'] or g.area < 5: continue
        c = g.centroid
        if wet.contains(c) and g.area < 30: continue
        zone = 'ind' if indz.contains(c) else 'res' if resid.contains(c) else ''
        s = style(g, p, zone, cx.contains(c), farmy.contains(c) or not zone and g.area > 300 and Point(0, 0).distance(c) > 3000)
        B.append(dict(g=g, id=p['id'], s=s, n=(p['names'] or {}).get('primary')))
    D['b'] = B; D['b_tree'] = STRtree([b['g'] for b in B]); bu = unary_union([b['g'].buffer(0) for b in B])

    # vägar
    lay = defaultdict(list); marks = []; roads = []; bridgeable = []; use_n = Counter(); rails = []
    seg = [(g.intersection(world), p) for g, p in seg if p['subtype'] in ('road', 'rail')]
    for g, p in seg:
        if p['class'] in ('primary', 'secondary', 'tertiary', 'residential', 'unclassified', 'living_street'):
            for k in p['connectors'] or []: use_n[k['connector_id']] += 1 if k['at'] in (0, 1) else 2
    junc = []
    for g, p in seg:
        flags = [f for r in p['road_flags'] or [] if not r['between'] for f in r['values'] or []]
        if 'is_tunnel' in flags or 'is_under_construction' in flags: continue
        for l in lines(g):
            if l.length < .5: continue
            cls = p['class']
            if p['subtype'] == 'rail':
                rails.append(l); continue
            w = WID.get(cls, 3); surf = (p['road_surface'] or [{}])[0].get('value')
            a = l.buffer(w / 2, quad_segs=3, join_style='round')
            gravel = surf in ('unpaved', 'gravel', 'dirt') or cls == 'track' or (cls == 'unknown' and surf is None)
            k = 'gravel' if gravel else 'asphalt' if cls in CAR else 'plaza' if cls == 'pedestrian' or surf == 'paving_stones' else 'path'
            lay[k].append(a); bridgeable.append(a)
            if cls in ('primary', 'secondary', 'tertiary') and k == 'asphalt':
                d = 0; dash, gap = (3, 6)
                while d + dash < l.length: marks.append(shapely.ops.substring(l, d, d + dash).buffer(.07, cap_style='flat')); d += dash + gap
                if cls != 'tertiary':
                    for s in (1, -1): marks.append(l.offset_curve(s * (w / 2 - .45)).buffer(.06, cap_style='flat'))
            nm = (p['names'] or {}).get('primary')
            if cls in CAR and cls not in ('unknown',):
                sp = next((s['max_speed']['value'] for s in p['speed_limits'] or [] if s['max_speed']), None)
                roads.append((l, cls, nm, sp))
            for q in p['connectors'] or []:
                if use_n[q['connector_id']] >= 3: junc.append(l.interpolate(q['at'], normalized=True))
    M = unary_union([m for m in marks if not m.is_empty]).difference(unary_union([j.buffer(8, quad_segs=2) for j in junc]))
    rl = STRtree([r[0] for r in roads]); zeb = []
    for g, p in infra:
        if p['class'] == 'crossing' and g.geom_type == 'Point':
            k = rl.nearest(g); l, cls, _, _ = roads[k]
            if l.distance(g) > 3 or cls == 'service': continue
            w = WID[cls]; s = l.project(g); a, b = l.interpolate(max(0, s - 1)), l.interpolate(s + 1); c = l.interpolate(s)
            if a.distance(b) < .5: continue
            ang = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
            for q in np.arange(-w / 2 + .5, w / 2 - .2, 1.0): zeb.append(affinity.rotate(box(c.x - 1.5, c.y + q - .25, c.x + 1.5, c.y + q + .25), ang, origin=c))
    M = unary_union([M.difference(unary_union([z.buffer(1.2) for z in zeb])), *zeb])
    # flygplatsen
    for g, p in infra:
        if p['class'] == 'runway' and p.get('surface') == 'asphalt':
            lay['asphalt'].append(g.buffer(15, cap_style='flat')); RW = g
            ms = [shapely.ops.substring(g, d, d + 30).buffer(.45, cap_style='flat') for d in range(80, int(g.length) - 90, 50)]
            ms += [g.offset_curve(s * 14).buffer(.45, cap_style='flat') for s in (1, -1)]
            for e in (8, g.length - 38):
                for q in range(-12, 13, 3):
                    if q: ms.append(shapely.ops.substring(g, e, e + 30).parallel_offset(abs(q), 'left' if q > 0 else 'right').buffer(.9, cap_style='flat'))
            M = unary_union([M, *ms])
        if p['class'] == 'taxiway': lay['asphalt'] += [l.buffer(6) for l in lines(g)] if 'Line' in g.geom_type else [g]
        if p['class'] == 'apron': lay['apron'].append(g)
        if p['class'] in ('parking', 'parking_space') and 'Poly' in g.geom_type: lay['parking'].append(g)
        if p['class'] == 'pier': lay['piers'] += [l.buffer(1.3, cap_style='flat') for l in lines(g)] if 'Line' in g.geom_type else [g]
    for g, p in use:
        if 'Poly' not in g.geom_type: continue
        if p['class'] in ('plaza', 'pedestrian'): lay['plaza'].append(g)
        if p['class'] in ('pitch', 'track'): lay['pitch'].append(g)
        if p['class'] == 'playground': lay['sand'].append(g)
    lay['sand'] += poly(land, lambda p: p['class'] == 'beach')
    lay['mark'] = polys(M)
    # räls
    for l in rails:
        lay['ballast'].append(l.buffer(2, cap_style='flat')); lay['steel'] += [l.offset_curve(s * .75).buffer(.05, cap_style='flat') for s in (1, -1)]
        if l.centroid.distance(Point(0, 0)) < 2500:
            for d in np.arange(0, l.length, .9):
                a, b = l.interpolate(d), l.interpolate(d + .3); c = Point((a.x + b.x) / 2, (a.y + b.y) / 2)
                if a.distance(b) > .1: lay['sleeper'].append(affinity.rotate(box(c.x - .13, c.y - 1.25, c.x + .13, c.y + 1.25), math.degrees(math.atan2(b.y - a.y, b.x - a.x)), origin=c))
    for k in ('asphalt', 'plaza', 'path', 'gravel', 'apron', 'parking', 'pitch', 'sand', 'mark', 'ballast', 'sleeper', 'steel', 'piers'):
        L = [q for g in lay[k] for q in polys(g)] or [Point(1e7, 1e7).buffer(1)]
        D[k] = L; D[k + '_tree'] = STRtree(L)
    D.update(waterp=waterp, waterp_tree=STRtree(waterp), lakep=lakep, lakep_tree=STRtree(lakep))
    paved = unary_union([*lay['asphalt'], *lay['path'], *lay['gravel'], *lay['plaza']])
    decks = unary_union([*bridgeable, *[r.buffer(2.2) for r in rails]]).intersection(wet); D['decks'] = decks; D['bank_buf'] = wet.boundary.buffer(.5)

    # extra landmärken
    ex = []
    for g, p in infra:
        c = g.centroid; k = p['class']; r = math.sqrt(g.area / math.pi)
        if not world.contains(c): continue
        if k == 'water_tower': ex.append(('water_tower', c.x, c.y, r, c.distance(Point(0, 0)) < 600))
        if k == 'communication_tower': ex.append(('mast', c.x, c.y))
        if k == 'storage_tank': ex.append(('tank', c.x, c.y, r))
        if k == 'bell_tower': ex.append((k, c.x, c.y))
        if k == 'fountain' and 'Poly' in g.geom_type: ex.append((k, c.x, c.y, r))
        if k == 'artwork' and p['names'] and 'pump' in p['names']['primary']: ex.append(('pump', c.x, c.y))
    pc = next(b for b in B if b['n'] == 'Panncentralen')['g'].centroid; ex.append(('chimney', pc.x + 17, pc.y + 8)); D['extras'] = ex

    # ---- träd: typ 0 björk, 1 lövträd, 2 gran, 3 tall, 4 buske
    rng = np.random.default_rng(1446)        # stadsprivilegiet
    solid = unary_union([paved.buffer(1.6), bu.buffer(2.5), wet.buffer(.8), *lay['parking'], *lay['pitch'], *lay['apron'], *[r.buffer(5) for r in rails], RW.buffer(70)]); shapely.prepare(solid)
    T = []

    def scatter(area, per, mix, s=(.75, 1.25)):
        for q in polys(area):
            a, b, c, d = q.bounds; m = rng.poisson((c - a) * (d - b) / per)
            if not m: continue
            P = np.column_stack([rng.uniform(a, c, m), rng.uniform(b, d, m)]); shapely.prepare(q); pt = shapely.points(P)
            P = P[shapely.contains(q, pt) & ~shapely.intersects(solid, pt)]; k = len(P)
            T.append(np.column_stack([P, rng.choice(5, k, p=np.array(mix) / sum(mix)), rng.uniform(*s, k)]))
    forest = unary_union(poly(land, lambda p: p['subtype'] == 'forest')).intersection(world)
    fc = unary_union(poly(cover, lambda p: p['subtype'] == 'forest')).intersection(world).difference(unary_union([forest, resid, indz, *poly(use, lambda p: p['class'] == 'farmland')]))
    scatter(forest, 75, (2, 1.2, 4, 3.2, .8)); scatter(fc, 130, (3, 3, 2, 1.5, 1.5))
    parks = unary_union(poly(use, lambda p: p['class'] in ('park', 'cemetery', 'grave_yard', 'recreation_ground', 'camp_site', 'golf_course'))).difference(forest)
    scatter(parks, 420, (3, 5, .5, .7, 1.2)); scatter(resid.difference(parks).difference(forest).difference(cx), 330, (3, 3.4, .7, .5, 7), (.4, .95))
    scatter(cx.difference(parks), 900, (1, 4, 0, 0, 1), (.6, 1)); scatter(farmy, 330, (2, 5, 1, 0, 2))
    scatter(unary_union(waterp).buffer(14).difference(unary_union(waterp)), 170, (2, 4, 0, 0, 5), (.5, 1)); scatter(lake_u.buffer(25).difference(lake_u).intersection(world).difference(cx.buffer(700)), 260, (3, 2, 0, 1, 5), (.5, 1))
    scatter(unary_union(poly(land, lambda p: p['subtype'] in ('shrub', 'wetland'))), 120, (2, 1, .5, .8, 7), (.4, .9))
    for g, p in land:
        if p['subtype'] == 'tree':
            for l in ([g] if g.geom_type == 'Point' else [l.interpolate(d) for l in lines(g) for d in np.arange(0, l.length, 9)]): T.append(np.array([[l.x, l.y, 1, 1.05]]))
    T = np.vstack(T); T = T[(T[:, 0] > W0) & (T[:, 0] < W0 + SIZE - 1) & (T[:, 1] > S0) & (T[:, 1] < S0 + SIZE - 1)]
    rec = np.zeros(len(T), dtype=[('x', '<u2'), ('n', '<u2'), ('k', 'u1'), ('s', 'u1')])
    rec['x'] = (T[:, 0] - W0) * 5; rec['n'] = (T[:, 1] - S0) * 5; rec['k'] = T[:, 2]; rec['s'] = T[:, 3] * 100; b64('trees', rec)
    print('träd', len(rec), 'hus', len(B))
    b64('heights', (H * 100).round().astype('<i2')); b64('water', (W * 100).round().astype('<i2'))

    # ---- markmasker
    N = 4096; k = N / SIZE

    def paint(d, g, fill):
        for p in polys(g):
            f = lambda r: [((a - W0) * k, N - (b - S0) * k) for a, b, *_ in r.coords]
            for h in [p.exterior]: d.polygon(f(h), fill=fill)

    def layer(gs):
        im = Image.new('L', (N, N)); d = ImageDraw.Draw(im)
        for g, v in gs: paint(d, g, v)
        return im
    crop = poly(cover, lambda p: p['subtype'] == 'crop'); fields = poly(use, lambda p: p['class'] == 'farmland')
    notfarm = [resid, indz, parks, forest, fc, cx, farmy, *poly(use, lambda p: p['class'] in ('grass', 'meadow', 'school', 'kindergarten')), RW.buffer(160)]
    farm = layer([(g, 255) for g in crop + fields] + [(g, 0) for g in notfarm])
    farm = Image.fromarray(np.where((np.array(layer([(bu.buffer(38), 255), (unary_union(poly(use, lambda p: p['class'] == 'camp_site')), 255), (Point(0, 0).buffer(2300), 255)])) > 0) & (np.array(layer([(g, 255) for g in fields])) == 0), 0, np.array(farm)).astype(np.uint8))
    fo = layer([(forest, 255), (fc, 200)]); ur = layer([(cx, 215), (indz, 200), *[(g, 90) for g in poly(use, lambda p: p['class'] == 'farmyard')], (parks, 0)])
    bl = lambda im, r: im.filter(ImageFilter.GaussianBlur(r))
    Image.merge('RGB', [bl(farm, 1), bl(fo, 2.5), bl(ur, 3)]).save(f'{OUT}/data/mask_a.png', optimize=True)
    fr = layer([(g, 40 + int(rnd('c', i) * 200)) for i, g in enumerate(crop)] + [(g, 20 + int(rnd('f', i) * 230)) for i, g in enumerate(sorted(fields, key=lambda q: -q.area))])
    beach = unary_union(lay['sand'])
    sand = bl(layer([(beach.buffer(4), 255)]), 1.5)
    no = layer([(bu.buffer(.6), 255), (unary_union([paved, *lay['parking'], *lay['apron'], *lay['pitch']]).buffer(1.2), 255), (wet, 255)])
    Image.merge('RGB', [fr, sand, no]).save(f'{OUT}/data/mask_b.png', optimize=True)

    # ---- karta till HUD
    m = 2048; ss = 2; kk = m * ss / SIZE; im = Image.new('RGB', (m * ss, m * ss), '#dfe3cf'); d = ImageDraw.Draw(im)
    pt = lambda r: [((a - W0) * kk, m * ss - (b - S0) * kk) for a, b, *_ in r.coords]
    for gs, col in [([forest, fc], '#a9c49a'), ([parks], '#bcd6a4'), ([resid], '#e9e4d8'), ([indz], '#d9d5dc'), (waterp + lakep, '#7fb4d6'), ([bu], '#a99c8e')]:
        for g in gs:
            for p in polys(g):
                d.polygon(pt(p.exterior), fill=col)
                if col == '#7fb4d6':
                    for h in p.interiors: d.polygon(pt(h), fill='#dfe3cf')
    for l, cls, *_ in roads:
        for q in lines(l): d.line(pt(q), fill={'primary': '#e8a33d', 'secondary': '#f0c75e', 'tertiary': '#f6e08a'}.get(cls, '#ffffff'), width=round(max(WID[cls] * kk * 1.1, 2)))
    for l in rails: d.line(pt(l), fill='#555555', width=3)
    d.line(pt(RW), fill='#707880', width=round(30 * kk))
    im.resize((m, m), Image.LANCZOS).save(f'{OUT}/data/map.jpg', quality=84)

    # ---- små instansobjekt och metadata
    q1 = lambda v: round(v, 1); rr = lambda g: [int(round(v * 10)) for c in list((g.exterior if g.geom_type == 'Polygon' else g).coords)[:-1] for v in (c[0], -c[1])]
    lamps = []
    for g, p in infra:
        if p['class'] == 'street_lamp' and world.contains(g): lamps.append([q1(g.x), q1(-g.y), 0])
    LP = [Point(a, -b) for a, b, _ in lamps]; lt = STRtree(LP); lit = unary_union([resid, indz, cx]); shapely.prepare(lit)
    for i, (l, cls, *_ ) in enumerate(roads):
        if cls == 'service': continue
        for k_, s in enumerate(np.arange(15, l.length, 36)):
            a, b = l.interpolate(s), l.interpolate(min(s + 1, l.length)); L = a.distance(b)
            if L < .3: continue
            sd = 1 if i % 2 else -1; w = WID[cls] / 2 + .9; dx, dn = (b.x - a.x) / L, (b.y - a.y) / L; c = Point(a.x - dn * w * sd, a.y + dx * w * sd)
            if lit.contains(c) and not paved.contains(c) and not wet.contains(c) and not len(lt.query(c, 'dwithin', 22)): lamps.append([q1(c.x), q1(-c.y), round(math.atan2(-dx * sd, dn * sd), 2)])
    cars = []
    for i, g in enumerate(D['parking']):
        if g.area < 90 or not world.contains(g.centroid): continue
        rc = np.array(g.minimum_rotated_rectangle.exterior.coords)[:4]; e = rc[1] - rc[0]; f = rc[3] - rc[0]
        if np.hypot(*e) < np.hypot(*f): e, f = f, e
        L, Wd = np.hypot(*e), np.hypot(*f); e, f = e / L, f / Wd; inn = g.buffer(-1)
        for ri, off in enumerate(np.arange(2.6, Wd - 2, 11 if Wd > 14 else 6)):
            for s in np.arange(1.8, L - 1, 2.6):
                p = rc[0] + e * s + f * off
                if rng.random() < .42 and inn.contains(Point(p)) and not bu.contains(Point(p)): cars.append([q1(p[0]), q1(-p[1]), round(math.atan2(f[1], f[0]) + (math.pi if rng.random() < .3 else 0), 2)])
    pyl = {}; wires = []
    pw = [(g, p) for g, p in infra if p['class'] in ('power_line', 'minor_line')]
    tw = [g for g, p in infra if p['class'] in ('power_tower', 'power_pole')]
    for g, p in pw:
        for l in lines(g):
            c = [q for q in l.coords if world.contains(Point(q[:2]))]
            hgt = 24 if p['class'] == 'power_line' else 9
            for i, q in enumerate(c):
                a, b = c[max(0, i - 1)], c[min(len(c) - 1, i + 1)]; pyl[(q1(q[0]), q1(-q[1]))] = [round(math.atan2(b[1] - a[1], b[0] - a[0]), 2), hgt]
            if len(c) > 1: wires.append([hgt, *[q1(v) for q in c for v in (q[0], -q[1])]])
    road_out = [[cls, nm or '', sp or 0, *[int(round(v)) for c in l.simplify(1).coords for v in (c[0], -c[1])]] for l, cls, nm, sp in roads if cls != 'service' or nm]
    r0, r1 = RW.coords[0], RW.coords[-1]
    meta = dict(origin=[LON0, LAT0], x0=W0, z0=-(S0 + SIZE), size=SIZE, grid=G, ng=NG, sea=SEA,
                runway=[q1(r0[0]), q1(-r0[1]), q1(r1[0]), q1(-r1[1])], lamps=lamps, cars=cars, pylons=[[*k_, *v] for k_, v in pyl.items()], wires=wires, roads=road_out,
                buildings=[[int(b['s']['eave'] * 10), *rr(p)] for b in B for p in [max(polys(b['g']), key=lambda q: q.area).simplify(.4)]],
                named=[[b['n'], q1(b['g'].centroid.x), q1(-b['g'].centroid.y)] for b in B if b['n']],
                water=[[rr(p.simplify(.8)), *[rr(h) for h in p.interiors]] for p in polys(unary_union(waterp).intersection(world))],
                lake=[[rr(p.simplify(1)), *[rr(Polygon(h).simplify(1)) for h in p.interiors]] for p in polys(lake_u.intersection(world))],
                decks=[rr(p.buffer(.8).simplify(.3)) for p in polys(decks)], piers=[rr(p) for p in D['piers'] if p.area > 1.1 and world.contains(p.centroid)])

    # ---- rutor
    ids = [(i, j) for j in range(NT) for i in range(NT)]
    with Pool(os.cpu_count()) as p: meta['tiles'] = [t for t in p.imap(tile, ids, 1) if t]
    json.dump(meta, open(f'{OUT}/data/world.json', 'w'), separators=(',', ':'), ensure_ascii=False)
    print('rutor', len(meta['tiles']), sum(t['kb'] for t in meta['tiles']) // 1024, 'MB obj;', {k: len(v) for k, v in meta.items() if isinstance(v, list)})

    # ---- omland (Kinnekulle, Kålland) i låg upplösning
    dem = Dem('dem_far'); o = Obj(); o.obj('omland'); R, st = 28000, 400
    a = np.arange(-R, R + 1, st); n, x = np.meshgrid(a, a, indexing='ij'); f = dem.at(ndi.gaussian_filter(dem.h, 1.2), x, n) - SEA; f = np.where(f < 1, -4, f)
    hole = box(W0, S0, W0 + SIZE, S0 + SIZE)
    for j in range(len(a) - 1):
        for i in range(len(a) - 1):
            q = box(a[i], a[j], a[i] + st, a[j] + st); h = [f[j, i], f[j, i + 1], f[j + 1, i + 1], f[j + 1, i]]
            if max(h) < 0 or hole.contains(q): continue
            if hole.intersects(q) and hole.intersection(q).area > 0: h = [min(v, sample(H, np.clip(X, W0, W0 + SIZE), np.clip(Y, S0, S0 + SIZE)) - 3) if hole.buffer(1).contains(Point(X, Y)) else v for v, (X, Y) in zip(h, [(a[i], a[j]), (a[i] + st, a[j]), (a[i] + st, a[j] + st), (a[i], a[j] + st)])]
            P = [(a[i], h[0], a[j]), (a[i] + st, h[1], a[j]), (a[i] + st, h[2], a[j] + st), (a[i], h[3], a[j] + st)]
            o.tri('far', P[:3]); o.tri('far', [P[0], P[2], P[3]])
    o.save(f'{OUT}/models/omland.obj', 'Omlandet runt Lidkoping')
    mtl()


def mtl():
    M = {}
    for fam, d in PAL.items():
        for k, v in d.items(): M[f'wall_{fam}_{k}'] = v
    for k, v in {**PAL['plaster'], 'red': PAL['brick']['red']}.items(): M[f'wall_shop_{k}'] = v
    for fam, d in ROOF.items():
        for k, v in d.items(): M[f'roof_{fam}_{k}'] = v
    M.update(ground='5e7038', far='4d6138', water_river='23424a', quay='8b877d', bank='5b5238', road_asphalt='4a4a4b', road_paving='8f877b', road_path='5d5c5a', road_gravel='8d8168',
             road_parking='525253', pitch='4f7d3a', sand='c9b48a', mark_white='e8e8e4', ballast='6d675f', sleeper='55483c', steel='8a8c8e', concrete='a09d96', railing='2c3b34',
             pier='7d6b55', trim_white='e9e7e1', balcony='c9ccca', metal_gold='c79a3b', metal_green='2f5a45', clock='f4f0e0')
    with open(f'{OUT}/models/lidkoping.mtl', 'w') as f:
        for k, v in M.items():
            c = [(int(v[i:i + 2], 16) / 255) for i in (0, 2, 4)]
            f.write(f'newmtl {k}\nKd {c[0]:.3f} {c[1]:.3f} {c[2]:.3f}\nKs 0 0 0\nillum 1\n\n')


if __name__ == '__main__': main()
