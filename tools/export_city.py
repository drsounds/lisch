"""Slår ihop hela staden till EN .glb och EN .blend.

    pip install numpy scipy pillow bpy
    python tools/export_city.py public ut

.glb:   sammanslagen per stadsdel och material, enkla träd, alla texturer inbäddade.
.blend: ett objekt per hus, samlingar per kategori, detaljerade träd och bilar som instanser.
Enhet meter. Origo är Nya stadens torg, höjd 0 är Vänerns yta.
"""
import base64, io, json, math, os, struct, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SRC, OUT = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
W = json.load(open(f'{SRC}/data/world.json'))
X0, Z0, SIZE, NG, GRID = W['x0'], W['z0'], W['size'], W['ng'], W['grid']
b64 = lambda n, t: np.frombuffer(base64.b64decode(open(f'{SRC}/data/{n}.txt').read()), t)
H = b64('heights', '<i2').reshape(NG, NG) / 100
# grå marklager lyfts lite extra i .glb så att de inte flimrar på långt håll i vanliga visare
LIFT = {'road': .10, 'mark': .16, 'ballast': .10, 'sleeper': .10, 'steel': .10, 'pitch': .08, 'sand': .08}


def height(x, z):
    u, w = (x - X0) / GRID, (Z0 + SIZE - z) / GRID; i, j = np.clip(u.astype(int), 0, NG - 2), np.clip(w.astype(int), 0, NG - 2); u, w = u - i, w - j
    a, b, c, d = H[j, i], H[j, i + 1], H[j + 1, i + 1], H[j + 1, i]
    return np.where(u >= w, a + (b - a) * u + (c - b) * w, a + (c - d) * u + (d - a) * w)


def read_mtl(p):
    m, k = {}, None
    for l in open(p):
        q = l.split()
        if q[:1] == ['newmtl']: k = q[1]
        elif q[:1] == ['Kd']: m[k] = tuple(map(float, q[1:4]))
    return m


KD = {**read_mtl(f'{SRC}/models/fordon.mtl'), **read_mtl(f'{SRC}/models/lidkoping.mtl')}


def parse(name):
    """-> V (n,3), T (m,2), {objekt: {material: [(vert-index, uv-index), ...]}}"""
    V, T, O = [], [], {}; cur = O.setdefault(name, {}); F = None
    for l in open(f'{SRC}/models/{name}.obj'):
        k = l[:2]
        if k == 'v ': V.append(l[2:].split())
        elif k == 'vt': T.append(l[3:].split())
        elif k == 'f ':
            p = [q.split('/') for q in l[2:].split()]; F.append(([int(q[0]) - 1 for q in p], [int(q[1]) - 1 if len(q) > 1 and q[1] else -1 for q in p]))
        elif k == 'o ': cur = O.setdefault(l[2:].strip(), {})
        elif k == 'us': F = cur.setdefault(l[7:].strip(), [])
    return np.array(V, np.float64).reshape(-1, 3), np.array(T or [(0, 0)], np.float64).reshape(-1, 2), {a: b for a, b in O.items() if b}


# ---------------------------------------------------------------- texturer
def wall_tex(name):
    """En ruta = ett fönsterfack x en våning, samma uv som i .obj-filerna."""
    _, kind, _ = name.split('_'); n = 256; S = n * 2; rng = np.random.default_rng(sum(map(ord, name))); base = np.array(KD[name]); bw, bh = (5., 4.5) if kind == 'metal' else (2.9, 2.9)
    y, x = np.mgrid[0:S, 0:S] / S; y = 1 - y; f = np.ones((S, S))
    if kind == 'wood': p = np.abs((x * round(bw / .19)) % 1 - .5) * 2; f = np.where(p > .72, 1.04, .9) * np.where(np.abs(p - .72) < .07, .7, 1)
    elif kind == 'brick' or name == 'wall_shop_red':
        ny, nx = 36, 11; r = np.floor(y * ny); u = x * nx + .5 * (r % 2); t = rng.uniform(.78, 1.18, (ny, nx)); f = t[r.astype(int) % ny, np.floor(u).astype(int) % nx]; m = ((y * ny) % 1 < .13) | (u % 1 < .045); f = np.where(m, 1.25 if base.mean() < .5 else .85, f)
    elif kind == 'metal': p = (x * 18) % 1; f = np.where(p < .5, 1.0, .88) * np.where((p < .08) | (np.abs(p - .5) < .06), .86, 1)
    else: f = 1 + rng.normal(0, .02, (S, S))
    im = Image.fromarray((np.clip(base * f[..., None], 0, 1) * 255).astype(np.uint8)); d = ImageDraw.Draw(im); a, b = dict(wood=((.29, .30), (.71, .80)), plaster=((.31, .24), (.69, .82)), brick=((.22, .32), (.78, .80)), metal=((.12, .62), (.88, .82)), shop=((.31, .22), (.69, .80)))[kind]
    P = lambda u, v: (u * S, (1 - v) * S); box = lambda u0, v0, u1, v1, c: d.rectangle([*P(u0, v1), *P(u1, v0)], fill=c)
    tr = (140, 140, 138) if kind in ('brick', 'metal') else (45, 55, 52) if base.mean() > .85 and kind == 'wood' else (232, 230, 224); box(a[0] - .04, a[1] - .04, b[0] + .04, b[1] + .035, tr); box(*a, *b, (34, 40, 46)); box(a[0], b[1] - .12, b[0], b[1], (58, 68, 78)); box(a[0], a[1], b[0], a[1] + .05, (24, 27, 30))
    w = b[0] - a[0]; e = .014
    for q in ([.33] if kind == 'brick' else [.5]): c = a[0] + w * q; box(c - e, a[1], c + e, b[1], tr)
    if kind in ('wood', 'plaster', 'shop'): c = a[1] + (b[1] - a[1]) * .66; box(a[0], c - .012, b[0], c + .012, tr)
    return im.resize((n, n), Image.LANCZOS)


def roof_tex(name):
    _, kind, _ = name.split('_'); n = 256; rng = np.random.default_rng(3); base = np.array(KD[name]); y, x = np.mgrid[0:n, 0:n] / n; y = 1 - y
    if kind == 'tile': u, v = x * 5, y * 4; t = rng.uniform(.82, 1.15, (4, 5))[np.floor(v).astype(int) % 4, np.floor(u).astype(int) % 5]; f = t * (.72 + .34 * np.sin((u % 1) * np.pi)) * np.where(v % 1 < .14, .62, 1)
    elif kind == 'sheet': f = np.where(np.abs((x * 2) % 1 - .5) < .035, 1.35, 1) * np.where(np.abs((x * 2) % 1 - .55) < .03, .7, 1)
    else: f = 1 + rng.normal(0, .06, (n, n))
    return Image.fromarray((np.clip(base * f[..., None], 0, 1) * 255).astype(np.uint8))


ROOFSCALE = {'tile': (1.2, 1.36), 'sheet': (1.2, 1.2), 'felt': (2., 2.)}


def ground_tex():
    """Flygfoto-liknande markbild ur markmaskerna (sommar), hela världen i en bild."""
    a = np.asarray(Image.open(f'{SRC}/data/mask_a.png').convert('RGB')) / 255.; b = np.asarray(Image.open(f'{SRC}/data/mask_b.png').convert('RGB')) / 255.; n = np.asarray(Image.open(f'{SRC}/textures/noise.png').convert('RGB')) / 255.; N = a.shape[0]; t = np.tile(n, (8, 8, 1))[:N, :N]
    lo = np.asarray(Image.fromarray((n[..., 0] * 255).astype(np.uint8)).resize((N, N), Image.BICUBIC)) / 255.; mix = lambda p, q, k: p * (1 - k[..., None]) + q * k[..., None]; C = lambda *v: np.array(v) / 255.
    c = np.ones((N, N, 3)) * C(98, 120, 58); crops = np.array([C(196, 176, 98), C(112, 136, 62), C(134, 150, 74), C(150, 154, 82)]); c = mix(c, crops[(b[..., 0] * 7.13 % 1 * 3.999).astype(int)], np.clip((a[..., 0] - .35) / .3, 0, 1)); c = mix(c, C(58, 70, 36), a[..., 1]); c = mix(c, C(138, 133, 124), np.clip((a[..., 2] - .12) / .43, 0, 1) * .9); c = mix(c, C(205, 186, 145), b[..., 1])
    c *= (.72 + .28 * lo + .28 * t[..., 1])[..., None]; return Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8))


def tint(p, kd, amt=.5):
    a = np.asarray(Image.open(p).convert('RGB').resize((512, 512))) / 255.; g = a.mean(2) / a.mean(); return Image.fromarray((np.clip(np.array(kd) * (1 - amt + amt * g[..., None]), 0, 1) * 255).astype(np.uint8))


def paving(kd):
    n = 512; rng = np.random.default_rng(8); y, x = np.mgrid[0:n, 0:n] / n; v = y * 20; u = x * 10 + .5 * (np.floor(v) % 2); t = rng.uniform(.82, 1.14, (20, 10))[np.floor(v).astype(int) % 20, np.floor(u).astype(int) % 10]; f = np.where((v % 1 < .09) | (u % 1 < .045), .62, t); return Image.fromarray((np.clip(np.array(kd) * f[..., None], 0, 1) * 255).astype(np.uint8))


def leaves_tex():
    """Lövatlasen färgad för sommar, för de detaljerade träden i .blend."""
    a = np.asarray(Image.open(f'{SRC}/textures/leaves.png').convert('RGBA')).copy(); h, w = a.shape[:2]; cols = [(.075, .125, .022), (.10, .155, .03), (.034, .062, .022), (.05, .078, .034)]
    for i, c in enumerate(cols): s = np.s_[:, i * w // 4:(i + 1) * w // 4]; l = np.array(c) * (.35 + 1.1 * a[s][..., :1] / 255.); a[(*s, np.s_[:3])] = (1.055 * np.clip(l, .0031308, 1) ** (1 / 2.4) - .055) * 255
    return Image.fromarray(a[:h // 2])


def clock_tex():
    im = Image.new('RGB', (256, 256), '#eeeade'); d = ImageDraw.Draw(im); d.ellipse([3, 3, 252, 252], outline='#111', width=10)
    for i in range(12): s, c = math.sin(i * math.pi / 6), math.cos(i * math.pi / 6); d.line([128 + s * 92, 128 - c * 92, 128 + s * 110, 128 - c * 110], fill='#111', width=7)
    d.line([128, 128, 128 + 48, 128 - 28], fill='#111', width=9); d.line([128, 128, 128, 40], fill='#111', width=6); return im


PLANAR = {'road_asphalt': 4, 'road_parking': 4, 'road_path': 4, 'road_paving': 4.2, 'road_gravel': 4, 'ballast': 3, 'sand': 4, 'pitch': 5}


def material(n):
    """-> dict(img, color, rough, metal, alpha)"""
    m = dict(img=None, color=KD.get(n, (.6, .6, .6)), rough=.9, metal=0., alpha=None)
    if n.startswith('wall_'): m['img'] = ('jpg', wall_tex(n)); m['rough'] = .8
    elif n.startswith('roof_'): m['img'] = ('jpg', roof_tex(n)); m['rough'] = .5 if 'sheet' in n else .85
    elif n == 'ground': m['img'] = ('jpg', ground_tex()); m['rough'] = .95
    elif n in ('road_asphalt', 'road_parking', 'road_path'): m['img'] = ('jpg', tint(f'{SRC}/textures/asphalt.jpg', KD[n]))
    elif n in ('road_gravel', 'ballast', 'sand'): m['img'] = ('jpg', tint(f'{SRC}/textures/dirt.jpg', KD[n]))
    elif n == 'pitch': m['img'] = ('jpg', tint(f'{SRC}/textures/grass.jpg', KD[n], .7))
    elif n == 'road_paving': m['img'] = ('jpg', paving(KD[n]))
    elif n == 'clock': m['img'] = ('jpg', clock_tex())
    elif n == 'trees': m['img'] = ('png', Image.open(f'{HERE}/trad_sommar.png')); m['alpha'] = .4
    elif n == 'leaves': m['img'] = ('png', leaves_tex()); m['alpha'] = .4
    elif n in ('water_river', 'lake'): m.update(color=(.10, .17, .18) if n == 'lake' else KD[n], rough=.06)
    elif n in ('car_glass', 'mirror'): m.update(color=(.04, .05, .06), rough=.05)
    elif n in ('steel', 'chrome', 'railing', 'metal_gold'): m.update(rough=.4, metal=.6)
    elif n.startswith('car_paint'): m.update(rough=.3, metal=.2)
    return m


def uvs(mat, P, uv):
    """uv enligt texturens skala. P: (n,3) världskoordinater."""
    if mat == 'ground': return np.column_stack([(P[:, 0] - X0) / SIZE, 1 - (P[:, 2] - Z0) / SIZE])
    if mat in PLANAR: return P[:, [0, 2]] * (1, -1) / PLANAR[mat]
    if mat.startswith('roof_'): return uv / ROOFSCALE[mat.split('_')[1]]
    return uv


PAINT = ['e9eaea', '15171a', '8e9499', '54585d', '1f3a63', '7d1a1c', 'b9bcbe', '2d4a3c', '9a8c72']
for i, c in enumerate(PAINT): KD[f'car_paint_{i}'] = tuple(int(c[k:k + 2], 16) / 255 for k in (0, 2, 4))


def tree_data():
    r = b64('trees', [('x', '<u2'), ('n', '<u2'), ('k', 'u1'), ('s', 'u1')]); x = X0 + r['x'] / 5; z = Z0 + SIZE - r['n'] / 5; m = np.asarray(Image.open(f'{SRC}/data/mask_a.png').convert('RGB'))[..., 1]; N = m.shape[0]; fo = m[np.clip(((z - Z0) / SIZE * N).astype(int), 0, N - 1), np.clip(((x - X0) / SIZE * N).astype(int), 0, N - 1)] > 110
    return x, height(x, z), z, r['k'].astype(int), r['s'] / 100., fo


TREES = ['bjork', 'lovtrad', 'gran', 'tall', 'buske']


def tree_size():
    out = []
    for s in TREES: V, _, _ = parse(s); out.append((max(np.abs(V[:, 0]).max(), np.abs(V[:, 2]).max()) * 1.02, V[:, 1].max() * 1.02))
    return out


def rot(x, z, r): c, s = np.cos(r), np.sin(r); return x * c + z * s, -x * s + z * c


# ---------------------------------------------------------------- .glb
class Glb:
    def __init__(s): s.b = bytearray(); s.j = dict(asset=dict(version='2.0', generator='Lidkoping export_city.py', copyright='(c) OpenStreetMap contributors, Overture Maps Foundation, ODbL 1.0'), scene=0, scenes=[dict(name='Lidkoping', nodes=[])], nodes=[], meshes=[], materials=[], textures=[], images=[], samplers=[dict(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)], accessors=[], bufferViews=[]); s.m = {}

    def view(s, raw, target=None):
        while len(s.b) % 4: s.b.append(0)
        v = dict(buffer=0, byteOffset=len(s.b), byteLength=len(raw)); s.b += raw
        if target: v['target'] = target
        s.j['bufferViews'].append(v); return len(s.j['bufferViews']) - 1

    def acc(s, a, t, kind):
        a = np.ascontiguousarray(a); d = dict(bufferView=s.view(a.tobytes(), 34963 if kind == 'i' else 34962), componentType=5125 if kind == 'i' else 5126, count=len(a), type=t)
        if kind == 'p': d['min'] = a.min(0).astype(float).tolist(); d['max'] = a.max(0).astype(float).tolist()
        s.j['accessors'].append(d); return len(s.j['accessors']) - 1

    def mat(s, n):
        if n in s.m: return s.m[n]
        q = material(n); lin = [((c + .055) / 1.055) ** 2.4 if c > .04045 else c / 12.92 for c in q['color']]; p = dict(roughnessFactor=q['rough'], metallicFactor=q['metal'])
        if q['img']:
            ext, im = q['img']; f = io.BytesIO(); im.save(f, 'JPEG', quality=88) if ext == 'jpg' else im.save(f, 'PNG'); s.j['images'].append(dict(name=n, mimeType='image/jpeg' if ext == 'jpg' else 'image/png', bufferView=s.view(f.getvalue()))); s.j['textures'].append(dict(sampler=0, source=len(s.j['images']) - 1)); p['baseColorTexture'] = dict(index=len(s.j['textures']) - 1)
        else: p['baseColorFactor'] = [*lin, 1]
        m = dict(name=n, pbrMetallicRoughness=p, doubleSided=n.split('_')[0] in ('wall', 'roof', 'steel', 'railing', 'trim', 'concrete', 'balcony', 'car', 'pier'))
        if q['alpha']: m.update(alphaMode='MASK', alphaCutoff=q['alpha'])
        s.j['materials'].append(m); s.m[n] = len(s.j['materials']) - 1; return s.m[n]

    def prim(s, mat, P, uv, I, N=None):
        a = dict(POSITION=s.acc(P.astype('<f4'), 'VEC3', 'p'))
        if uv is not None: a['TEXCOORD_0'] = s.acc(np.column_stack([uv[:, 0], 1 - uv[:, 1]]).astype('<f4'), 'VEC2', 'a')
        if N is not None: a['NORMAL'] = s.acc(N.astype('<f4'), 'VEC3', 'a')
        return dict(attributes=a, indices=s.acc(I.astype('<u4'), 'SCALAR', 'i'), material=s.mat(mat))

    def mesh(s, name, prims): s.j['meshes'].append(dict(name=name, primitives=prims)); return len(s.j['meshes']) - 1

    def node(s, name, root=True, **k): s.j['nodes'].append(dict(name=name, **k)); i = len(s.j['nodes']) - 1; root and s.j['scenes'][0]['nodes'].append(i); return i

    def save(s, p):
        while len(s.b) % 4: s.b.append(0)
        s.j['buffers'] = [dict(byteLength=len(s.b))]; j = json.dumps(s.j, separators=(',', ':'), ensure_ascii=False).encode(); j += b' ' * (-len(j) % 4)
        with open(p, 'wb') as f: f.write(struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(s.b))); f.write(struct.pack('<II', len(j), 0x4E4F534A)); f.write(j); f.write(struct.pack('<II', len(s.b), 0x004E4942)); f.write(s.b)


def tris(mat, V, T, F, smooth=False):
    """Trianglar med delade hörn -> P, uv, I"""
    a, b = [], []
    for v, t in F:
        for k in range(1, len(v) - 1): a += (v[0], v[k], v[k + 1]); b += (t[0], t[k], t[k + 1])
    a, b = np.array(a), np.array(b); key, first, inv = np.unique(a.astype(np.int64) << 32 | (b + 1), return_index=True, return_inverse=True); P = V[a[first]]; uv = np.where(b[first][:, None] >= 0, T[b[first]], 0.); return P, uvs(mat, P, uv), inv.reshape(-1)


def slope(P):
    f = lambda dx, dz: height(np.clip(P[:, 0] + dx, X0, X0 + SIZE - .1), np.clip(P[:, 2] + dz, Z0, Z0 + SIZE - .1)); n = np.column_stack([f(-12, 0) - f(12, 0), np.full(len(P), 24.), f(0, -12) - f(0, 12)]); return n / np.linalg.norm(n, axis=1)[:, None]


GROUNDY = ('ground', 'road_asphalt', 'road_parking', 'road_path', 'road_paving', 'road_gravel', 'pitch', 'sand', 'mark_white')


def glb(tiles):
    g = Glb(); blocks = defaultdict(lambda: defaultdict(list))
    for (i, j), (V, T, O) in tiles.items():
        per = defaultdict(list)
        for o in O.values():
            for m, F in o.items(): per[m] += F
        for m, F in per.items():
            P, uv, I = tris(m, V, T, F); P = P.copy(); P[:, 1] += LIFT.get(m.split('_')[0], 0); blocks[(i // 3, j // 3)][m].append((P, uv, I))
    needuv = lambda m: m.split('_')[0] in ('wall', 'roof') or m in PLANAR or m in ('ground', 'clock')
    for (i, j), ms in sorted(blocks.items()):
        pr = []
        for m, L in sorted(ms.items()):
            o = np.cumsum([0] + [len(p[0]) for p in L]); P = np.concatenate([p[0] for p in L]); pr.append(g.prim(m, P, np.concatenate([p[1] for p in L]) if needuv(m) else None, np.concatenate([p[2] + k for p, k in zip(L, o)]), slope(P) if m in GROUNDY else None))
        g.node(f'Stad_{i}_{j}', mesh=g.mesh(f'Stad_{i}_{j}', pr))
    V, T, O = parse('omland'); P, _, I = tris('far', V, T, [f for o in O.values() for f in o['far']]); g.node('Omland', mesh=g.mesh('Omland', [g.prim('far', P, None, I)]))
    R = 28000.; g.node('Vanern', mesh=g.mesh('Vanern', [g.prim('lake', np.array([[-R, 0, -R], [-R, 0, R], [R, 0, R], [R, 0, -R]]), None, np.array([0, 1, 2, 0, 2, 3]), np.tile([0., 1, 0], (4, 1)))]))
    # träd: korsade skivor, skogen utglesad
    x, y, z, k, s, fo = tree_data(); r = np.random.default_rng(1); keep = np.where(fo, r.random(len(x)) < .28, (k != 4) | (r.random(len(x)) < .35)); x, y, z, k, s, fo = [q[keep] for q in (x, y, z, k, s, fo)]; s = np.where(fo, s * 1.12, s); sz = np.array(tree_size()); w, h = sz[k, 0] * s, sz[k, 1] * s; an = r.uniform(0, math.pi, len(x)); bl = np.clip((x - X0) // 3000, 0, 3) * 10 + np.clip((z - Z0) // 3000, 0, 3)
    for q in np.unique(bl):
        i = np.where(bl == q)[0]; P, U = [], []
        for t in (0, math.pi / 2):
            c, sn = np.cos(an[i] + t) * w[i], np.sin(an[i] + t) * w[i]
            for e, v in ((-1, 0), (1, 0), (1, 1), (-1, 1)): P.append(np.column_stack([x[i] + e * c, y[i] + v * h[i] - .05, z[i] + e * sn])); U.append(np.column_stack([(k[i] + .5 + e * .49) / 5, np.full(len(i), v * .995 + .002)]))
        P = np.stack(P, 1).reshape(-1, 3); U = np.stack(U, 1).reshape(-1, 2); I = (np.arange(len(i) * 2)[:, None] * 4 + np.array([0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2])).reshape(-1)   # båda sidor, annars svart baksida
        g.node(f'Trad_{int(q):02d}', mesh=g.mesh(f'Trad_{int(q):02d}', [g.prim('trees', P, U, I, np.tile([0., 1, 0], (len(P), 1)))]))
    # parkerade bilar (förenklade) och lyktstolpar, sammanslagna
    def sweep(items, model):
        V, F = model; V = np.array(V, float); I = np.array([t for f in F for n in range(1, len(f) - 1) for t in (f[0], f[n], f[n + 1])]); q = np.array(items, float); X, Zz = rot(V[None, :, 0], V[None, :, 2], q[:, 2:3]); yy = height(q[:, 0], q[:, 1]) + .13; return np.stack([X + q[:, :1], V[None, :, 1] + yy[:, None], Zz + q[:, 1:2]], 2).reshape(-1, 3), (I[None] + np.arange(len(q))[:, None] * len(V)).reshape(-1)

    def loft(secs):     # låda med sneda sidor: (x0,x1,y,halv bredd)
        V, F = [], []
        for x0, x1, yy, w_ in secs: V += [(x0, yy, -w_), (x1, yy, -w_), (x1, yy, w_), (x0, yy, w_)]
        for a in range(len(secs) - 1):
            for c in range(4): d = (c + 1) % 4; F.append((a * 4 + d, a * 4 + c, a * 4 + 4 + c, a * 4 + 4 + d))
        e = (len(secs) - 1) * 4; F.append((e + 3, e + 2, e + 1, e)); return V, F
    pr = []; C = W['cars']
    for c in range(9):
        L = [q for n, q in enumerate(C) if (n * 7919) % 9 == c]; P, I = sweep(L, loft([(-2.3, 2.3, .25, .86), (-2.36, 2.34, .55, .92), (-2.3, 2.0, .92, .88), (-2.22, .95, .97, .83)])); P2, I2 = sweep(L, loft([(-1.8, .2, 1.44, .62), (-1.75, .15, 1.48, .58)])); pr.append(g.prim(f'car_paint_{c}', np.concatenate([P, P2]), None, np.concatenate([I, I2 + len(P)])))
    P, I = sweep(C, loft([(-2.2, .95, .97, .82), (-1.8, .2, 1.45, .61)])); pr.append(g.prim('car_glass', P, None, I)); tv, tf = [], []
    for cx in (1.42, -1.38):
        for cz in (.80, -.80):
            o = len(tv); tv += [(cx + .33 * math.cos(n * math.pi / 4), .33 + .33 * math.sin(n * math.pi / 4), cz + e * .13) for e in (-1, 1) for n in range(8)]; tf += [tuple(o + n for n in range(7, -1, -1)), tuple(o + 8 + n for n in range(8))] + [(o + n, o + (n + 1) % 8, o + 8 + (n + 1) % 8, o + 8 + n) for n in range(8)]
    P, I = sweep(C, (tv, tf)); pr.append(g.prim('tire', P, None, I)); g.node('Parkerade_bilar', mesh=g.mesh('Parkerade_bilar', pr))

    def pole(x0, z0, y0, x1, z1, y1, r0, r1): V = [(x0 + a * r0, y0, z0 + b * r0) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))] + [(x1 + a * r1, y1, z1 + b * r1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]; return V, [((c + 1) % 4, c, 4 + c, 4 + (c + 1) % 4) for c in range(4)] + [(7, 6, 5, 4)]
    a = pole(0, 0, -.2, 0, 0, 6.1, .07, .05); head = ([(x_, y_, z_) for y_ in (6.1, 6.22) for x_, z_ in ((0, -.09), (1.4, -.12), (1.4, .12), (0, .09))], [(0, 1, 2, 3), (7, 6, 5, 4)] + [((c + 1) % 4, c, 4 + c, 4 + (c + 1) % 4) for c in range(4)]); P, I = sweep(W['lamps'], (a[0] + head[0], a[1] + [tuple(v + 8 for v in f) for f in head[1]])); g.node('Lyktstolpar', mesh=g.mesh('Lyktstolpar', [g.prim('steel', P, None, I)]))
    V, T, O = parse('kraftledningsstolpe'); P, _, I = tris('steel', V, T, [f for o in O.values() for f in o['steel']]); py = g.mesh('Kraftledningsstolpe', [g.prim('steel', P, None, I)]); ch = []
    for q in W['pylons']:
        if q[3] > 10: ch.append(g.node('Kraftledningsstolpe', False, mesh=py, translation=[q[0], float(height(np.array(q[0]), np.array(q[1]))), q[1]], rotation=[0, math.sin(q[2] / 2), 0, math.cos(q[2] / 2)]))
    g.node('Kraftledning', children=ch); os.makedirs(OUT, exist_ok=True); g.save(f'{OUT}/lidkoping.glb'); print('glb', round(os.path.getsize(f'{OUT}/lidkoping.glb') / 1e6, 1), 'MB', len(g.j['meshes']), 'nät', sum(g.j['accessors'][p['indices']]['count'] for m in g.j['meshes'] for p in m['primitives']) // 3, 'trianglar', int(keep.sum()), 'träd')


# ---------------------------------------------------------------- .blend
def blend(tiles):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; sc.name = 'Lidköping'; sc.unit_settings.system = 'METRIC'; MM = {}; tmp = f'{OUT}/_tex'; os.makedirs(tmp, exist_ok=True)

    def mat(n):
        if n in MM: return MM[n]
        q = material(n); m = MM[n] = bpy.data.materials.new(n); lin = [((c + .055) / 1.055) ** 2.4 if c > .04045 else c / 12.92 for c in q['color']]; m.diffuse_color = (*lin, 1); m.use_nodes = True; nt = m.node_tree; bs = next(x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED'); bs.inputs['Base Color'].default_value = (*lin, 1); bs.inputs['Roughness'].default_value = q['rough']; bs.inputs['Metallic'].default_value = q['metal']
        if q['img']:
            p = os.path.abspath(f'{tmp}/{n}.{q["img"][0]}'); q['img'][1].save(p, quality=90); im = bpy.data.images.load(p); im.name = n; im.pack(); im.filepath = im.filepath_raw = f'//{n}.{q["img"][0]}'; t = nt.nodes.new('ShaderNodeTexImage'); t.image = im; t.location = (-320, 200); nt.links.new(t.outputs['Color'], bs.inputs['Base Color'])
            if q['alpha']: c = nt.nodes.new('ShaderNodeMath'); c.operation = 'GREATER_THAN'; c.inputs[1].default_value = q['alpha']; c.location = (-160, 0); nt.links.new(t.outputs['Alpha'], c.inputs[0]); nt.links.new(c.outputs[0], bs.inputs['Alpha'])
        return m

    def col(n, parent=None): c = bpy.data.collections.new(n); (parent or sc.collection).children.link(c); return c

    def mesh(name, V, T, parts, origin=(0, 0, 0), smooth=False):
        """parts: {material: [(vert, uv)]}, .obj-axlar (Y upp) -> Blender (Z upp)"""
        lo, ts, lens, mi = [], [], [], []; names = sorted(parts)
        for i, m in enumerate(names):
            for v, t in parts[m]: lo += v; ts += t; lens.append(len(v)); mi.append(i)
        lo, ts, lens, mi = np.array(lo), np.array(ts), np.array(lens), np.array(mi); u, inv = np.unique(lo, return_inverse=True); P = V[u] - np.array(origin); me = bpy.data.meshes.new(name); me.vertices.add(len(u)); me.vertices.foreach_set('co', np.column_stack([P[:, 0], -P[:, 2], P[:, 1]]).astype('f4').ravel()); me.loops.add(len(lo)); me.loops.foreach_set('vertex_index', inv.astype('i4').ravel()); me.polygons.add(len(lens)); me.polygons.foreach_set('loop_start', np.r_[0, np.cumsum(lens)[:-1]].astype('i4')); me.polygons.foreach_set('material_index', mi.astype('i4')); uv = np.where(ts[:, None] >= 0, T[ts], 0.); lm = np.repeat(mi, lens); W3 = V[lo]
        for i, m in enumerate(names): k = lm == i; uv[k] = uvs(m, W3[k], uv[k])
        me.uv_layers.new(name='UVMap').data.foreach_set('uv', uv.astype('f4').ravel())
        for m in names: me.materials.append(mat(m))
        if smooth: me.polygons.foreach_set('use_smooth', np.ones(len(lens), bool))
        else: me.polygons.foreach_set('use_smooth', np.zeros(len(lens), bool))
        me.update(calc_edges=True); me.validate(); return me

    def obj(name, me, c, loc=(0, 0, 0)): o = bpy.data.objects.new(name, me); o.location = (loc[0], -loc[2], loc[1]); c.objects.link(o); return o
    CN = dict(terrain='Terräng', water='Åar och dammar', banks='Kajer och stränder', roads='Vägar och ytor', markings='Vägmarkeringar', rail='Järnväg', bridges='Broar och bryggor'); cols = {k: col(v) for k, v in CN.items()}; hus = col('Hus'); land = col('Landmärken'); named = [(n, x, z) for n, x, z in W['named']]; cnt = 0
    for (i, j), (V, T, O) in sorted(tiles.items()):
        sub = None
        for o, parts in O.items():
            if o in cols: obj(f'{CN[o]} {i:02d}_{j:02d}', mesh(f'{o}_{i:02d}_{j:02d}', V, T, parts, smooth=o == 'terrain'), cols[o]); continue
            P = V[np.unique([v for F in parts.values() for f in F for v in f[0]])]; org = np.array([(P[:, 0].min() + P[:, 0].max()) / 2, P[:, 1].min(), (P[:, 2].min() + P[:, 2].max()) / 2]); nm, c = o, land
            if o.startswith('hus_'):
                if not sub: sub = col(f'Hus {i:02d}_{j:02d}', hus)
                c = sub; cnt += 1
                fp = W['buildings'][int(o[4:])][1:]; cx, cz = np.mean(fp[0::2]) / 10, np.mean(fp[1::2]) / 10; near = [n for n in named if math.hypot(n[1] - cx, n[2] - cz) < 4]
                if near: nm = f'{near[0][0]} ({o})'
            obj(nm, mesh(nm, V, T, parts, org), c, org)
    V, T, O = parse('omland'); om = col('Omland och Vänern'); obj('Omland', mesh('Omland', V, T, {'far': [f for o in O.values() for f in o['far']]}, smooth=True), om); R = 28000.; obj('Vänern', mesh('Vänern', np.array([[-R, 0, -R], [-R, 0, R], [R, 0, R], [R, 0, -R]]), np.zeros((1, 2)), {'lake': [([0, 1, 2, 3], [0] * 4)]}), om)

    # instanser: ett nät med en liten kvadrat per plats, modellen hänger på som barn
    def scatter(name, x, y, z, r, s, child, c, view=True, render=True):
        n = len(x); q = np.array([(-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)]) * s[:, None, None]; cs, sn = np.cos(r)[:, None], np.sin(r)[:, None]; P = np.stack([x[:, None] + q[..., 0] * cs - q[..., 1] * sn, -z[:, None] + q[..., 0] * sn + q[..., 1] * cs, np.repeat(y[:, None], 4, 1)], 2)
        me = bpy.data.meshes.new(name); me.vertices.add(n * 4); me.vertices.foreach_set('co', P.astype('f4').ravel()); me.loops.add(n * 4); me.loops.foreach_set('vertex_index', np.arange(n * 4, dtype='i4')); me.polygons.add(n); me.polygons.foreach_set('loop_start', np.arange(0, n * 4, 4, dtype='i4')); me.update(calc_edges=True); o = obj(name, me, c); o.instance_type = 'FACES'; o.use_instance_faces_scale = True; o.show_instancer_for_viewport = o.show_instancer_for_render = False; child.parent = o; o.hide_viewport = not view; o.hide_render = not render; return o

    def model(n, swap={}):
        V, T, O = parse(n); return mesh(n, V, T, {swap.get(m, m): F for o in O.values() for m, F in o.items()}, smooth=n in ('bil_parkerad',))
    x, y, z, k, s, _ = tree_data(); hi, lo = col('Träd, detaljerade (rendering)'), col('Träd, enkla (arbetsvy)'); rr = np.random.default_rng(2).uniform(0, 6.28, len(x))
    for i, (n, (w, h)) in enumerate(zip(TREES, tree_size())):
        q = k == i; V = np.array([(-w, 0, 0), (w, 0, 0), (w, h, 0), (-w, h, 0), (0, 0, -w), (0, 0, w), (0, h, w), (0, h, -w)], float); u0, u1 = (i + .01) / 5, (i + .99) / 5; T = np.array([(u0, .002), (u1, .002), (u1, .997), (u0, .997)]); lm = mesh(f'{n}_enkel', V, T, {'trees': [([0, 1, 2, 3], [0, 1, 2, 3]), ([4, 5, 6, 7], [0, 1, 2, 3])]})
        scatter(f'{n} platser', x[q], y[q], z[q], rr[q], s[q], obj(f'{n} modell', model(n), hi), hi, view=False); scatter(f'{n} platser enkel', x[q], y[q], z[q], rr[q], s[q], obj(f'{n} enkel', lm, lo), lo, render=False)
    pr = col('Bilar, lyktstolpar, kraftledning'); A = lambda L: [np.array(v, float) for v in zip(*L)]
    for c in range(9): cx, cz, cr = A([q for n, q in enumerate(W['cars']) if (n * 7919) % 9 == c]); scatter(f'Bilar färg {c + 1}', cx, height(cx, cz) + .05, cz, cr, np.ones(len(cx)), obj(f'Bil {c + 1}', model('bil_parkerad', {'car_paint': f'car_paint_{c}'}), pr), pr)
    for n, L in (('lyktstolpe', W['lamps']), ('kraftledningsstolpe', [q[:3] for q in W['pylons'] if q[3] > 10])): cx, cz, cr = A(L); scatter(f'{n} platser', cx, height(cx, cz), cz, cr, np.ones(len(cx)), obj(n, model(n), pr), pr)
    # ljus, himmel, kamera
    L = bpy.data.lights.new('Sol', 'SUN'); L.energy = 4; L.angle = .009; L.color = (1, .93, .82); o = bpy.data.objects.new('Sol', L); o.rotation_euler = (math.radians(52), 0, math.radians(-50)); sc.collection.objects.link(o); w = bpy.data.worlds.new('Himmel'); w.use_nodes = True; bg = next(x for x in w.node_tree.nodes if x.type == 'BACKGROUND'); bg.inputs[0].default_value = (.36, .55, .85, 1); bg.inputs[1].default_value = .8; sc.world = w
    cam = lambda n, p, r: (lambda c, o: (setattr(c, 'clip_end', 40000), setattr(c, 'lens', 28), setattr(o, 'location', p), setattr(o, 'rotation_euler', [math.radians(a) for a in r]), sc.collection.objects.link(o), o)[-1])(*(lambda c: (c, bpy.data.objects.new(n, c)))(bpy.data.cameras.new(n))); sc.camera = cam('Kamera översikt', (900, -1250, 420), (70, 0, 35)); cam('Kamera Nya stadens torg', (-40, -35, float(height(np.array(-40.), np.array(35.))) + 1.7), (92, 0, -47)); sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
    t = bpy.data.texts.new('LÄS MIG'); t.write('Lidköping. Enhet meter, origo Nya stadens torg, höjd 0 = Vänerns yta.\nEnkla träd visas i arbetsvyn, detaljerade träd används vid rendering.\nHushöjder, tak och fasader är uppskattade.\nKartdata (c) OpenStreetMap contributors, Overture Maps Foundation, Microsoft. ODbL 1.0.\n')
    p = os.path.abspath(f'{OUT}/lidkoping.blend'); bpy.ops.wm.save_as_mainfile(filepath=p, compress=True); import shutil; shutil.rmtree(tmp); print('blend', round(os.path.getsize(p) / 1e6, 1), 'MB', len(bpy.data.objects), 'objekt', cnt, 'hus')


if __name__ == '__main__':
    names = [t['f'][:-4] for t in W['tiles']]
    with ProcessPoolExecutor(4) as p: tiles = {tuple(map(int, n.split('_')[1:])): r for n, r in zip(names, p.map(parse, names))}
    what = sys.argv[3] if len(sys.argv) > 3 else 'alla'
    if what != 'blend': glb(tiles)
    if what != 'glb': blend(tiles)
