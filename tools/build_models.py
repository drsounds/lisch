"""Bygger fordon, träd, stolpar (.obj) och texturer (egna, procedurella).   python tools/build_models.py public"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi
from scipy.interpolate import PchipInterpolator as Pc

OUT = sys.argv[1]; rng = np.random.default_rng(7)
A = np.array


class Mesh:
    """Samlar polygoner; normaler mjukas inom en brytvinkel om de inte anges."""
    def __init__(s): s.f = []

    def add(s, m, P, T=None, N=None): s.f.append((m, [A(p, float) for p in P], T, N))

    def box(s, m, a, b):
        (x0, y0, z0), (x1, y1, z1) = a, b; c = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)): s.add(m, [c[i] for i in q])

    def tube(s, m, p, q, r0, r1, k=8, cap=False):
        p, q = A(p, float), A(q, float); d = q - p; d /= np.linalg.norm(d); u = np.cross(d, [0, 1, 0] if abs(d[1]) < .9 else [1, 0, 0]); u /= np.linalg.norm(u); v = np.cross(d, u)
        R = lambda i: math.cos(2 * math.pi * i / k) * u + math.sin(2 * math.pi * i / k) * v
        for i in range(k):
            a, b = R(i), R(i + 1); s.add(m, [p + a * r0, p + b * r0, q + b * r1, q + a * r1], [(i / k, 0), ((i + 1) / k, 0), ((i + 1) / k, 1), (i / k, 1)], [a, b, b, a])
        if cap:
            s.add(m, [q + R(i) * r1 for i in range(k)]); s.add(m, [p + R(-i) * r0 for i in range(k)])

    def save(s, name, crease=38):
        fn = []
        for m, P, T, N in s.f:
            n = sum((np.cross(P[i] - P[0], P[i + 1] - P[0]) for i in range(1, len(P) - 1)), np.zeros(3)); fn.append(n)
        at = {}
        for i, (m, P, T, N) in enumerate(s.f):
            for p in P: at.setdefault(tuple(p.round(3)), []).append(i)
        un = [n / (np.linalg.norm(n) or 1) for n in fn]; cc = math.cos(math.radians(crease)); V, VT, VN = {}, {}, {}; F = {}
        ix = lambda d, k: d.setdefault(k, len(d) + 1)
        for i, (m, P, T, N) in enumerate(s.f):
            w = []
            for k, p in enumerate(P):
                if N is not None: n = A(N[k], float)
                else: n = sum(fn[j] for j in at[tuple(p.round(3))] if un[i] @ un[j] > cc)
                if np.ndim(n) == 0: n = un[i]
                n = n / (np.linalg.norm(n) or 1); t = T[k] if T else (0, 0)
                w.append(f"{ix(V, tuple(p.round(3)))}/{ix(VT, tuple(np.round(t, 3)))}/{ix(VN, tuple(n.round(2)))}")
            F.setdefault(m, []).append('f ' + ' '.join(w))
        with open(f'{OUT}/models/{name}.obj', 'w') as f:
            f.write(f'# {name} - Lidkoping-simulatorn\nmtllib fordon.mtl\no {name}\n')
            for k, d in (('v', V), ('vt', VT), ('vn', VN)): f.writelines(f'{k} ' + ' '.join('%g' % c for c in q) + '\n' for q in d)
            for m, fs in F.items(): f.write(f'usemtl {m}\n' + '\n'.join(fs) + '\n')
        print(name, len(V), 'v', sum(len(f) for f in F.values()), 'f')


# ---------------------------------------------------------------- bil (egen design, herrgårdsvagn)
def car(name, dx, rows):
    m = Mesh()
    st = A([[2.38, .50, .36, .60], [2.33, .68, .27, .69], [2.18, .81, .21, .765], [1.9, .88, .2, .83], [1.4, .915, .2, .895], [.95, .92, .2, .955], [0, .925, .2, .975], [-1, .925, .2, .985],
            [-1.8, .91, .21, .995], [-2.15, .87, .25, .985], [-2.32, .79, .32, .95], [-2.37, .70, .40, .88]])[::-1]
    fw, fb, ft = [Pc(st[:, 0], st[:, i]) for i in (1, 2, 3)]
    xs = np.unique(np.r_[np.linspace(-2.37, 2.38, int(4.75 / dx)), 2.3, 2.35, -2.35, -2.28]); wh = [(1.42, .335), (-1.38, .335)]
    prof = Pc([0, .12, .2, .32, .5, .68, .8, .88, 1], [0, .80, .93, .975, 1, .985, .955, .88, 0]); ph = Pc([0, .12, .2, .32, .5, .68, .8, .88, 1], [0, 0, .06, .2, .5, .78, .94, .985, 1])
    ts = np.unique(np.r_[0, np.linspace(.12, .88, rows), .94, 1])

    def pt(x, t, s):
        w, b, h = fw(x), fb(x), ft(x); y = b + (h - b) * ph(t) + (.02 * math.cos((1 - min(1, (1 - t) / .12)) * 0 + (1 - t) / .12 * 0) if t == 1 else 0)
        return (x, y, s * w * prof(t))
    for s in (1, -1):
        for a, b in zip(xs[:-1], xs[1:]):
            for t0, t1 in zip(ts[:-1], ts[1:]):
                P = [pt(a, t0, s), pt(b, t0, s), pt(b, t1, s), pt(a, t1, s)]; c = np.mean(P, 0)
                if any(math.hypot(c[0] - wx, c[1] - wy) < .385 and c[1] > .15 and abs(c[2]) > .5 for wx, wy in wh): continue
                z = abs(c[2]); k = 'car_paint'
                if c[1] < .33: k = 'car_trim'
                if c[0] > 2.0 and .60 < c[1] < .735 and z > .42 and t0 < .9: k = 'light_front'
                if c[0] > 2.2 and .40 < c[1] < .66 and z < .40: k = 'car_trim'
                if c[0] < -2.18 and .60 < c[1] < .93 and z > .5: k = 'light_rear'
                m.add(k, P if s == 1 else P[::-1])
        for a, b in ((xs[-1], 1), (xs[0], -1)):
            P = [pt(a, t, s) for t in ts]; m.add('car_trim' if b == 1 else 'car_paint', P if s * b == -1 else P[::-1])
        for wx, wy in wh:      # hjulhus med skärmkant
            n = 18; ang = [math.radians(-14 + 208 * i / n) for i in range(n + 1)]
            for i in range(n):
                q = lambda r, th, z: (wx + r * math.cos(th), wy + r * math.sin(th), s * z); a, b = ang[i], ang[i + 1]
                P = [q(.365, a, .945), q(.365, b, .945), q(.44, b, .925), q(.44, a, .925)]; m.add('car_trim', P if s == -1 else P[::-1])
                P = [q(.365, a, .945), q(.365, b, .945), q(.365, b, .5), q(.365, a, .5)]; m.add('car_dark', P if s == 1 else P[::-1])
    # kupé
    yb, yr = .955, 1.475; wb, wr = .835, .615
    side = lambda x, f: (x, yb + (yr - .05 - yb) * f, wb + (wr + .02 - wb) * f)
    fr = lambda f: 1.02 - .80 * f; rr = lambda f: -2.22 + .42 * f
    for s in (1, -1):
        Z = lambda p, o=0: (p[0], p[1], s * (p[2] + o))
        W = lambda k, P: m.add(k, P if s == 1 else P[::-1])
        W('car_glass', [Z(side(rr(0), 0)), Z(side(fr(0), 0)), Z(side(fr(1), 1)), Z(side(rr(1), 1))])
        for a0, a1, b0, b1 in ((fr(0), fr(0) - .1, fr(1), fr(1) - .07), (-.18, -.29, -.22, -.31), (-1.12, -1.22, -1.14, -1.24), (rr(0) + .2, rr(0), rr(1) + .14, rr(1))):
            W('car_paint' if a0 > .5 or a0 < -1.5 else 'car_trim', [Z(side(a1, 0), .008), Z(side(a0, 0), .008), Z(side(b0, 1), .008), Z(side(b1, 1), .008)])
        W('car_trim', [Z(side(rr(0), 0), .012), Z(side(fr(0), 0), .012), Z(side(fr(.05), .05), .012), Z(side(rr(.05), .05), .012)])
        m.tube('chrome', (-1.6, 1.5, s * .56), (.0, 1.5, s * .56), .014, .014, 6, True)
        m.box('car_paint', (.62, .98, s * .97 - .1), (.78, 1.1, s * .97 + .1)); m.box('mirror', (.612, .99, s * .97 - .085), (.62, 1.09, s * .97 + .085))
    m.add('car_glass', [(fr(0), yb, wb), (fr(0), yb, -wb), (fr(1), yr - .05, -wr - .02), (fr(1), yr - .05, wr + .02)]); m.add('car_glass', [(rr(0), yb, -wb), (rr(0), yb, wb), (rr(1), yr - .05, wr + .02), (rr(1), yr - .05, -wr - .02)])
    rx = np.linspace(rr(1) - .06, fr(1) + .0, 9); rz = np.linspace(-1, 1, 9); R = lambda x, z: (x, yr - .05 + .055 * (1 - z ** 4) * min(1, .35 + 4 * min(x - rx[0], rx[-1] - x)), z * (wr + .035))
    for a, b in zip(rx[:-1], rx[1:]):
        for c, d in zip(rz[:-1], rz[1:]): m.add('car_paint', [R(a, c), R(a, d), R(b, d), R(b, c)])
    m.box('plate', (2.375, .42, -.26), (2.40, .53, .26)); m.box('plate', (-2.40, .62, -.26), (-2.365, .73, .26))
    m.save(name)


def wheel():
    m = Mesh(); k = 28; w = .105; r = .335; ri = .235
    q = lambda R, i, z: (R * math.cos(2 * math.pi * i / k), R * math.sin(2 * math.pi * i / k), z)
    for i in range(k):
        for (R0, z0), (R1, z1) in zip([(ri, -w), (r - .03, -w), (r, -w + .03), (r, w - .03), (r - .03, w)], [(r - .03, -w), (r, -w + .03), (r, w - .03), (r - .03, w), (ri, w)]):
            m.add('tire', [q(R0, i, z0), q(R1, i, z1), q(R1, i + 1, z1), q(R0, i + 1, z0)][::-1])
        for s in (1, -1): m.add('car_dark', [q(ri, i, s * .03), q(ri, i + 1, s * .03), (0, 0, s * .03)][::s])
    for s in (1, -1):
        for j in range(5):
            a = 2 * math.pi * j / 5; d = A([math.cos(a), math.sin(a), 0]); e = A([-d[1], d[0], 0]); z = A([0, 0, s * .085])
            m.add('chrome', [d * .02 - e * .045 + z, d * .24 - e * .03 + z * .9, d * .24 + e * .03 + z * .9, d * .02 + e * .045 + z][::s])
        for i in range(k): m.add('chrome', [q(ri - .015, i, s * .075), q(ri + .012, i, s * w), q(ri + .012, i + 1, s * w), q(ri - .015, i + 1, s * .075)][::s])
    m.save('hjul')


def plane():
    m = Mesh(); S = A([[3.05, .28, .30, .10], [2.9, .42, .40, .08], [2.4, .52, .50, .05], [1.55, .56, .58, .05], [.9, .60, .86, .28], [.2, .60, .90, .32], [-.8, .56, .82, .26], [-1.8, .40, .55, .12], [-3.2, .22, .30, .10], [-4.4, .08, .16, .16]])[::-1]
    f = [Pc(S[:, 0], S[:, i]) for i in (1, 2, 3)]; xs = np.linspace(-4.4, 3.05, 46); k = 24

    def pt(x, i):
        a = 2 * math.pi * i / k; c, s = math.cos(a), math.sin(a); e = .72; return (x, f[2](x) + f[1](x) * abs(s) ** e * np.sign(s), f[0](x) * abs(c) ** e * np.sign(c))
    for a, b in zip(xs[:-1], xs[1:]):
        for i in range(k):
            P = [pt(a, i), pt(b, i), pt(b, i + 1), pt(a, i + 1)]; c = np.mean(P, 0); z = abs(c[2]); mt = 'plane_white'
            if -1.15 < c[0] < 1.45 and c[1] > .42 and not (.28 < c[0] < .4 or -.5 < c[0] < -.38) and c[1] < 1.12: mt = 'car_glass'
            elif -.12 < c[1] < .12: mt = 'plane_blue'
            elif -.2 < c[1] <= -.12: mt = 'plane_yellow'
            m.add(mt, P[::-1])
    m.add('plane_white', [pt(3.05, i) for i in range(k)][::-1]); m.tube('chrome', (3.05, .1, 0), (3.42, .1, 0), .17, .02, 14)

    def wing(mt, tip, root, y0, dih, cr, ct, th, x0, sweep, vert=False):
        pr = [(0, 0), (.02, .35), (.1, .8), (.3, 1), (.6, .7), (1, .03)]; L = [(-x, y) for x, y in pr] + [(-x, -y * .45) for x, y in pr[-2:0:-1]]; ss = np.linspace(root, tip, 9)
        for sg in ((1,) if vert else (1, -1)):
            def q(s, i):
                t = (s - root) / (tip - root); c = cr + (ct - cr) * max(0, t - .35) / .65; px, py = L[i % len(L)]; x = x0 - sweep * t + px * c; h = py * th * c
                return (x, y0 + s, h * (1 if i <= 5 else 1.6)) if vert else (x, y0 + dih * s + h, sg * s)
            for a, b in zip(ss[:-1], ss[1:]):
                for i in range(len(L)):
                    P = [q(a, i), q(b, i), q(b, i + 1), q(a, i + 1)]; m.add(mt if b < tip - .01 else 'plane_blue', P if (sg == 1) != vert else P[::-1])
            P = [q(tip, i) for i in range(len(L))]; m.add('plane_blue', P if (sg == 1) != vert else P[::-1])
    wing('plane_white', 5.5, 0, 1.16, .03, 1.6, 1.15, .11, 1.05, .1); wing('plane_white', 1.75, .05, .28, 0, 1.0, .7, .07, -3.45, .2); wing('plane_white', 1.6, 0, .25, 0, 1.25, .65, .07, -3.1, .75, True)
    for s in (1, -1):
        m.tube('plane_white', (.35, -.38, s * .5), (.45, 1.2, s * 2.6), .035, .035, 8); m.tube('chrome', (-.1, -.4, s * .4), (-.15, -1.0, s * 1.2), .05, .035, 8)
        m.tube('tire', (-.15, -1.0, s * 1.14), (-.15, -1.0, s * 1.30), .2, .2, 16, True)
    m.tube('chrome', (2.1, -.35, 0), (2.25, -1.0, 0), .04, .04, 8); m.tube('tire', (2.25, -1.02, -.07), (2.25, -1.02, .07), .18, .18, 16, True)
    m.tube('light_red', (-4.3, 1.86, 0), (-4.3, 1.96, 0), .05, .05, 8, True); m.save('flygplan', 45)
    p = Mesh()
    for s in (1, -1):
        r = np.linspace(.1, .95, 8)
        for a, b in zip(r[:-1], r[1:]):
            c = lambda t: .075 * (1 - (t - .5) ** 2 * 1.6); tw = lambda t: 1.0 - .7 * t
            q = lambda t, e: (math.sin(tw(t)) * e * c(t), s * t, s * math.cos(tw(t)) * e * c(t)); P = [q(a, -1), q(a, 1), q(b, 1), q(b, -1)]; mt = 'plane_yellow' if b > .9 else 'car_dark'
            p.add(mt, P); p.add(mt, P[::-1])
    p.save('propeller')


# ---------------------------------------------------------------- träd
def card(m, c, ex, ey, col, n):
    u0, u1 = col / 4 + .004, (col + 1) / 4 - .004; c, ex, ey = A(c, float), A(ex, float), A(ey, float); m.add('leaves', [c - ex - ey, c + ex - ey, c + ex + ey, c - ex + ey], [(u0, .504), (u1, .504), (u1, .996), (u0, .996)], [n] * 4 if np.ndim(n[0]) == 0 else n)


def rv(): v = rng.normal(size=3); return v / np.linalg.norm(v)


def broad(name, h, blobs, n, size, col, bark, tr):
    m = Mesh(); top = A([0, h * .62, 0.]); m.tube(bark, (0, -.4, 0), (0, h * .32, 0), tr * 1.25, tr, 7); m.tube(bark, (0, h * .32, 0), top, tr, tr * .35, 6); cen = np.mean([b[0] for b in blobs], 0) - A([0, h * .12, 0])
    for b, r in blobs:
        b = A(b, float); s = A([0, min(h * .5, b[1] * .62), 0]); m.tube(bark, s, s + (b - s) * .9, tr * .42, tr * .1, 4)
        for _ in range(n):
            d = rv(); d[1] = d[1] * .8 + .12; p = b + d * r * rng.uniform(.55, 1); a = np.cross(d, rv()); a /= np.linalg.norm(a); e = np.cross(d, a) + rv() * .35; e /= np.linalg.norm(e); z = size * rng.uniform(.8, 1.2)
            nn = (p - cen) / np.linalg.norm(p - cen) * .8 + d * .4; card(m, p, a * z, e * z, col, nn / np.linalg.norm(nn))
    m.save(name)


def conifers():
    m = Mesh(); h = 15; m.tube('bark', (0, -.4, 0), (0, h * .95, 0), .2, .03, 6)
    for i in range(24):
        t = i / 23; y = 1.1 + (h - 1.4) * t; R = 2.7 * (1 - t) ** .85 + .25; k = max(4, int(8 - 4 * t)); off = rng.uniform(0, 6)
        for j in range(k):
            a = off + 2 * math.pi * j / k + rng.uniform(-.2, .2); d = A([math.cos(a), 0, math.sin(a)]); s = A([-d[2], 0, d[0]]); dr = -.42 + .5 * t; up = A([d[0], dr, d[2]]); up /= np.linalg.norm(up)
            w = R * .46 + .1; n = d * .75 + A([0, .75, 0]); q = rng.normal() * .45; e = s * math.cos(q) + np.cross(up, s) * math.sin(q); card(m, A([0, y + rng.uniform(-.2, .2), 0]) + up * R * .5, e * w, up * R * rng.uniform(.44, .58), 2, n)
    m.save('gran')
    m = Mesh(); h = 14; m.tube('bark_pine', (0, -.4, 0), (.2, h * .55, .1), .22, .16, 7); m.tube('bark_pine', (.2, h * .55, .1), (0, h * .92, 0), .16, .05, 6)
    for i in range(12):
        a = i * 2.4; y = h * (.56 + .4 * i / 11); r = 2.3 * (1 - .55 * i / 11); b = A([math.cos(a) * r * .75, y + .35, math.sin(a) * r * .75]); m.tube('bark_pine', (.1, y - .5, 0), b, .06, .02, 4)
        for _ in range(9):
            d = rv(); d[1] *= .5; p = b + d * 1.05; q = np.cross(d, rv()); q /= np.linalg.norm(q); e = np.cross(d, q); e /= np.linalg.norm(e); z = rng.uniform(.65, .95); n = d * .6 + A([0, .7, 0]); card(m, p, q * z, e * z, 3, n / np.linalg.norm(n))
    m.save('tall')


def trees():
    broad('bjork', 12, [((0, 10.3, 0), 1.6), ((.7, 8.6, .4), 1.9), ((-.8, 7.4, -.5), 2.0), ((.5, 5.9, -.9), 1.9), ((-.5, 5.0, .9), 1.7)], 44, .8, 1, 'bark_birch', .15)
    broad('lovtrad', 11, [((0, 8.9, 0), 2.1), ((1.9, 7.2, .5), 2.1), ((-1.7, 7.0, 1.0), 2.1), ((-.4, 6.8, -1.9), 2.1), ((.8, 5.4, 1.9), 1.8), ((-1.6, 5.2, -1.0), 1.7), ((1.7, 5.0, -1.2), 1.6)], 42, .92, 0, 'bark', .27); conifers()
    m = Mesh()
    for _ in range(44): d = rv(); d[1] = abs(d[1]); p = d * A([.75, 1.0, .75]) * rng.uniform(.5, 1); a = np.cross(d, rv()); a /= np.linalg.norm(a); e = np.cross(d, a); n = d * .7 + A([0, .5, 0]); card(m, p + A([0, .25, 0]), a * .42, e * .42, 0, n / np.linalg.norm(n))
    m.save('buske')


def street():
    m = Mesh(); m.tube('steel', (0, -.3, 0), (0, 6, 0), .07, .045, 8); m.tube('steel', (0, 5.95, 0), (1.1, 6.25, 0), .035, .03, 6); m.box('steel', (.9, 6.2, -.12), (1.5, 6.3, .12)); m.add('lamp_glow', [(.95, 6.195, -.1), (1.45, 6.195, -.1), (1.45, 6.195, .1), (.95, 6.195, .1)]); m.save('lyktstolpe')
    m = Mesh(); h = 24; w = lambda y: 1.9 * (1 - y / h) ** 1.1 + .28; ys = [0, 3.6, 6.8, 9.6, 12.2, 14.5, 16.6, 18.6, 20.6, 22.4, h]; T = lambda p, q, r=.05: m.tube('steel', p, q, r, r, 4)
    for a, b in zip(ys[:-1], ys[1:]):
        A0, B0 = w(a), w(b); c = [(1, 1), (1, -1), (-1, -1), (-1, 1)]
        for i in range(4):
            (x, z), (u, v) = c[i], c[(i + 1) % 4]; T((x * A0, a, z * A0), (x * B0, b, z * B0), .07); T((x * A0, a, z * A0), (u * B0, b, v * B0), .035); T((u * A0, a, v * A0), (x * B0, b, z * B0), .035)
    for z in (1, -1): T((.25, 20.2, 0), (0, 20.9, z * 5.2), .06); T((-.25, 20.2, 0), (0, 20.9, z * 5.2), .06); T((0, 22, 0), (0, 20.9, z * 5.2), .045); T((0, 20.9, z * 5.1), (0, 19.6, z * 5.1), .07)
    T((0, 20.9, 0), (0, 19.6, 0), .07); m.save('kraftledningsstolpe')


# ---------------------------------------------------------------- texturer
def noise(n, beta, seed):
    r = np.random.default_rng(seed); f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n)); f[0, 0] = 1
    a = np.fft.ifft2(np.fft.fft2(r.normal(size=(n, n))) * f ** -beta).real; a = (a - a.mean()) / a.std(); return np.clip(.5 + a * .18, 0, 1)


def textures():
    d = f'{OUT}/textures'; os.makedirs(d, exist_ok=True); n = 512; sv = lambda a, k, q=86: Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(f'{d}/{k}', quality=q)
    sv(np.dstack([noise(n, 1.7, 1), noise(n, 1.0, 2), noise(n, .35, 3)]), 'noise.png')
    N = 1024; im = Image.new('RGB', (N, N), (52, 62, 26)); dr = ImageDraw.Draw(im); r = np.random.default_rng(5); K = 46000; base = noise(N, 1.6, 9)
    for i in range(K):       # gräs: tusentals strån
        x, y = r.integers(0, N, 2); a = r.uniform(0, 2 * math.pi); L = r.uniform(8, 26); t = i / K; v = .42 + .62 * t + (base[y, x] - .5) * .7 + r.normal() * .09; dry = r.random() < .12
        c = tuple(int(max(0, min(255, q * v))) for q in ((168, 150, 88) if dry else (112 + r.integers(-14, 14), 138, 58)))
        for ox in (0, N if x < 30 else -N if x > N - 30 else 0):
            for oy in (0, N if y < 30 else -N if y > N - 30 else 0): dr.line([(x + ox, y + oy), (x + ox + math.cos(a) * L, y + oy + math.sin(a) * L)], fill=c, width=2 if r.random() < .6 else 1)
    im.resize((n, n), Image.LANCZOS).save(f'{d}/grass.jpg', quality=88)

    def stones(k, rmin, rmax, lo, hi, tint, seed):
        r = np.random.default_rng(seed); im = Image.new('RGB', (N, N), tuple(int(c * lo) for c in tint)); dr = ImageDraw.Draw(im)
        for _ in range(k):
            x, y = r.uniform(0, N, 2); R = r.uniform(rmin, rmax); v = r.uniform(lo, hi); c = tuple(int(q * v * r.uniform(.94, 1.06)) for q in tint); e = r.uniform(.6, 1)
            for ox in (0, N if x < 20 else -N if x > N - 20 else 0):
                for oy in (0, N if y < 20 else -N if y > N - 20 else 0): X, Y = x + ox, y + oy; dr.ellipse([X - R, Y - R * e, X + R, Y + R * e], fill=tuple(int(q * .7) for q in c)); dr.ellipse([X - R, Y - R * e - R * .25, X + R * .85, Y + R * e * .7], fill=c)
        return np.array(im.resize((n, n), Image.LANCZOS)) / 255
    sv(stones(52000, 1.5, 4.2, .42, .85, (150, 150, 152), 1) * (.85 + .3 * noise(n, 1.4, 4)[..., None]), 'asphalt.jpg'); sv(stones(17000, 2, 9, .45, 1.0, (178, 160, 132), 2) * (.75 + .5 * noise(n, 1.5, 6)[..., None]), 'dirt.jpg')
    # lövatlas: rad 1 löv, rad 2 kala kvistar. R = ljushet, G = slump per löv, A = mask
    S = 512; at = np.zeros((S * 2, S * 4, 4), np.uint8); r = np.random.default_rng(11)

    def cell(fn):
        im = Image.new('RGBA', (S, S), (90, 0, 0, 0)); fn(ImageDraw.Draw(im)); return np.array(im)

    def leaf(dr, x, y, a, L, w, v):
        c, s = math.cos(a), math.sin(a); P = [(x + c * L * t - s * w * math.sin(math.pi * t) * k, y + s * L * t + c * w * math.sin(math.pi * t) * k) for k, R in ((1, np.linspace(0, 1, 7)), (-1, np.linspace(1, 0, 7))) for t in R]; g = int(r.integers(0, 256)); dr.polygon(P, fill=(v, g, 0, 255)); dr.line([P[0], P[6]], fill=(int(v * .75), g, 0, 255))

    def leaves(k, L, w):
        def f(dr):
            for i in range(k):
                R = S * .46 * r.uniform(0, 1) ** .55; t = r.uniform(0, 6.283); x, y = S / 2 + R * math.cos(t), S / 2 + R * math.sin(t); leaf(dr, x, y, t + r.normal() * .9, L * r.uniform(.7, 1.2), w * r.uniform(.7, 1.2), int(110 + 120 * i / k + r.integers(-18, 18)))
        return f

    def twig(dr, x, y, a, L, w, dep, v=150):
        if dep == 0 or L < 5: return
        X, Y = x + math.cos(a) * L, y + math.sin(a) * L; dr.line([(x, y), (X, Y)], fill=(v, 0, 0, 255), width=max(2, int(w)))
        for k in range(3): t = r.uniform(.45, 1); twig(dr, x + (X - x) * t, y + (Y - y) * t, a + r.normal() * .65, L * r.uniform(.55, .8), w * .65, dep - 1, v)

    def twigs(k):
        def f(dr):
            for i in range(k): twig(dr, S / 2, S / 2, 6.283 * i / k + r.normal() * .3, S * .2, 6, 5)
        return f

    def spruce(dr):
        dr.line([(S / 2, S), (S / 2, 12)], fill=(70, 0, 0, 255), width=7)
        for y in range(S, 10, -30):
            t = 1 - y / S; L = S * .47 * (1 - t) ** .7 * min(1, .5 + t * 4) + 14
            for s in (1, -1):
                a = -math.pi / 2 + s * (1.0 + r.normal() * .1); X, Y = S / 2, y; q = 0
                while q < L:
                    x, z = X + math.cos(a) * q, Y + math.sin(a) * q; v = int(105 + 110 * q / L + r.integers(-20, 20)); g = int(r.integers(0, 256))
                    for b in (.75, -.75): dr.line([(x, z), (x + math.cos(a + b) * 19, z + math.sin(a + b) * 19)], fill=(max(50, min(255, v)), g, 0, 255), width=3)
                    q += 9

    def pine(dr):
        for i in range(34):
            R = S * .36 * r.uniform(0, 1) ** .6; t = r.uniform(0, 6.283); x, y = S / 2 + R * math.cos(t), S / 2 + R * math.sin(t); g = int(r.integers(0, 256)); v0 = 95 + 110 * i / 34
            for _ in range(46): b = r.uniform(0, 6.283); L = r.uniform(28, 58); dr.line([(x, y), (x + math.cos(b) * L, y + math.sin(b) * L)], fill=(int(np.clip(v0 + r.normal() * 20, 40, 255)), g, 0, 255), width=3)
    sp, pi = cell(spruce), cell(pine)
    for j, row in enumerate([[cell(leaves(150, 46, 14)), cell(leaves(210, 30, 10)), sp, pi], [cell(twigs(6)), cell(twigs(8)), sp, pi]]):
        for i, c in enumerate(row): at[j * S:(j + 1) * S, i * S:(i + 1) * S] = c
    # blöd ut färgen under masken så mipmappar inte får mörka kanter
    m = at[..., 3] > 0; ix = ndi.distance_transform_edt(~m, return_distances=False, return_indices=True)
    for c in (0, 1): at[..., c] = at[..., c][tuple(ix)]
    Image.fromarray(at).resize((S * 2, S), Image.BOX).save(f'{d}/leaves.png', optimize=True)


def mtl():
    M = dict(car_paint='1f3d5c', car_trim='17181a', car_dark='08090a', car_glass='0c1013', light_front='f2f4f5', light_rear='8c1111', chrome='b9bcc0', mirror='c9d4dc', plate='f2f2ee', tire='141414', plane_white='eceeee', plane_blue='1d4f91', plane_yellow='f0c419',
             light_red='ff2211', leaves='4c6b2a', bark='4d4238', bark_birch='d8d5cc', bark_pine='8a5a3c', steel='7c8084', lamp_glow='ffe2b0')
    with open(f'{OUT}/models/fordon.mtl', 'w') as f:
        for k, v in M.items(): c = [int(v[i:i + 2], 16) / 255 for i in (0, 2, 4)]; f.write(f'newmtl {k}\nKd {c[0]:.3f} {c[1]:.3f} {c[2]:.3f}\n' + ('map_d ../textures/leaves.png\n' if k == 'leaves' else '') + '\n')


if __name__ == '__main__':
    os.makedirs(f'{OUT}/models', exist_ok=True); car('bil', .055, 26); car('bil_parkerad', .26, 9); wheel(); plane(); trees(); street(); textures(); mtl()
