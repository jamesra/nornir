"""Read-only: sections whose stored import gains carry a trend or a wide range. Reads only PNG headers.
usage: gain_scan.py <volume TEM folder> <out.tsv> [section ...]"""
import json, os, re, struct, sys, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np

def import_gain(path):
    """The import_gain in a tile's nornir_crush text chunk (chunks before the first IDAT), 1 when not applied."""
    with open(path, 'rb') as f:
        f.read(8)
        while True:
            n, kind = struct.unpack('>I4s', f.read(8))
            if kind == b'IDAT': return None
            data = f.read(n); f.read(4)
            key, _, rest = data.partition(b'\0')
            if key == b'nornir_crush':
                if kind == b'zTXt': rest = zlib.decompress(rest[1:])
                if kind == b'iTXt':
                    flag = rest[0]; rest = rest[2:].split(b'\0', 2)[2]; rest = zlib.decompress(rest) if flag else rest
                j = json.loads(rest); return float(j['import_gain']) if j.get('import_gain_corrected') else 1.0

def trend(g, x, y):
    """p95-p5 (percent) of the degree-2 surface through log gain."""
    u = (x-x.mean())/max(np.ptp(x), 1)*2; w = (y-y.mean())/max(np.ptp(y), 1)*2
    m = np.stack([np.ones_like(u), u, w, u*u, w*w, u*w], 1)
    s = m @ np.linalg.lstsq(m, np.log(g), rcond=None)[0]
    return 100*(np.percentile(s, 95)-np.percentile(s, 5))

if __name__ == '__main__':
    root, out = sys.argv[1:3]; secs = sys.argv[3:] or sorted(d for d in os.listdir(root) if d.isdigit())
    with open(out, 'w') as f:
        f.write('section\ttiles\tgain_p1\tgain_p99\tgain_trend_pct\n')
        for s in secs:
            t = os.path.join(root, s, 'TEM'); lv = [os.path.join(t, 'Quantized/TilePyramid', l) for l in ('016', '004', '001')]
            lv = next((l for l in lv if os.path.isdir(l)), None)
            if lv is None or not os.path.exists(t+'/Stage.mosaic'): continue
            p = [(n, float(a), float(b)) for n, a, b in re.findall(r'image:\s*(\S+)\s+\S+\s+vp 3 [\d.-]+ ([\d.-]+) ([\d.-]+)', open(t+'/Stage.mosaic').read())]
            p = [q for q in p if os.path.exists(os.path.join(lv, q[0]))]
            with ThreadPoolExecutor(16) as e: g = list(e.map(lambda q: import_gain(os.path.join(lv, q[0])), p))
            k = [i for i, v in enumerate(g) if v and v > 0]
            if len(k) < 20: continue
            g = np.array([g[i] for i in k]); x = np.array([p[i][1] for i in k]); y = np.array([p[i][2] for i in k])
            f.write('%s\t%d\t%.3f\t%.3f\t%.1f\n' % (s, len(k), *np.percentile(g, [1, 99]), trend(g, x, y))); f.flush()
