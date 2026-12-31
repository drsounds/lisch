"""Hämtar öppna kartdata för Lidköping: Overture Maps (OSM m.fl.) + höjddata (Terrain Tiles).

    python tools/fetch_data.py data-cache
"""
import io, json, math, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pyarrow.compute as pc, pyarrow.dataset as ds, pyarrow.fs as fs
from PIL import Image
from shapely import wkb
from shapely.geometry import mapping

RELEASE = '2026-12-16.0'
BBOX = (13.07, 58.445, 13.26, 58.55)
THEMES = [('buildings', 'building'), ('transportation', 'segment'), ('base', 'water'), ('base', 'land'),
          ('base', 'land_use'), ('base', 'land_cover'), ('base', 'infrastructure'), ('places', 'place')]


def overture(out, theme, t):
    s3 = fs.S3FileSystem(anonymous=True, region='us-west-2', proxy_options=os.environ.get('HTTPS_PROXY'))
    d = ds.dataset(f'overturemaps-us-west-2/release/{RELEASE}/theme={theme}/type={t}/', filesystem=s3, format='parquet')
    b = lambda k: pc.field('bbox', k)
    w, s, e, n = BBOX
    rows = d.to_table(filter=(b('xmin') < e) & (b('xmax') > w) & (b('ymin') < n) & (b('ymax') > s)).to_pylist()
    with open(f'{out}/{t}.jsonl', 'w') as f:
        for r in rows:
            g = r.pop('geometry'); r.pop('bbox', None)
            f.write(json.dumps({'geometry': mapping(wkb.loads(g)), 'p': r}, default=str) + '\n')
    print(t, len(rows))


def dem(out, name, z, w, s, e, n):
    """Mosaik i webmercator. Sparar höjder + (zoom, x0, y0)."""
    N = 2 ** z
    tx = lambda lo: int((lo + 180) / 360 * N)
    ty = lambda la: int((1 - math.asinh(math.tan(math.radians(la))) / math.pi) / 2 * N)
    xs, ys = range(tx(w), tx(e) + 1), range(ty(n), ty(s) + 1)

    def get(xy):
        u = f'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{xy[0]}/{xy[1]}.png'
        im = np.array(Image.open(io.BytesIO(urllib.request.urlopen(u).read())).convert('RGB')).astype(np.float32)
        return im @ np.array([256, 1, 1 / 256], np.float32) - 32768
    with ThreadPoolExecutor(8) as p:
        t = list(p.map(get, [(x, y) for y in ys for x in xs]))
    a = np.block([[t[j * len(xs) + i] for i in range(len(xs))] for j in range(len(ys))])
    np.savez_compressed(f'{out}/{name}.npz', h=a.astype(np.float32), z=z, x0=xs[0], y0=ys[0])
    print(name, a.shape, a.min(), a.max())


if __name__ == '__main__':
    out = sys.argv[1]; os.makedirs(out, exist_ok=True)
    dem(out, 'dem', 13, 13.05, 58.43, 13.28, 58.57)
    dem(out, 'dem_far', 10, 12.6, 58.25, 13.75, 58.78)
    for th in THEMES:
        overture(out, *th)
