"""Read-only test of the tile brightness correction on real sections.

usage: brightness_test.py <volume TEM folder> <out folder> <section> [section ...]

Reads each section's Quantized tiles (level 016, else 004), puts the import gain back so the tiles are as captured, and
compares three versions: as captured; as stored today; new. New is three steps, each run once, on its own: shading,
then beam brightness, then a shading touch-up. Writes <out>/results.tsv (one row per section and version) and
<out>/<section>.jpg (three labelled panels, one contrast). Nothing in the volume is written. The order was settled on
2026-12-27 with 32 RC2-v2 sections (shading first; beam first leaves the slow warm-up in).

Columns: mismatch_median / mismatch_p95: brightness difference between neighbouring tiles where they overlap, percent.
worst_step: the largest jump along a row or column of tiles (median of 5 neighbouring overlaps), percent.
trend_x / trend_y: size of the smooth brightness change across the section, percent (part of it can be tissue).
gain_p1 / gain_p99: range of the per-tile correction. touchup_s: seconds the optional shading touch-up takes.
"""
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from nornir_imageregistration import noise_crush, tile_gains, tile_shading
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation, uniform_filter
from scipy.sparse import coo_matrix, diags, identity
from scipy.sparse.linalg import spsolve

SIDE = 32          # full-res px per px of the reduced tiles the measures use
WINDOW = 100       # tiles per shading fit along the capture (PROVISIONAL: 224's shading drifts over a few hundred tiles)
TOUCHUP_SIGMA = 40  # tiles of capture time the touch-up smooths over (PROVISIONAL)
FLAT = .25         # of the median tile's texture: below it is blank resin (measured: resin under 0.1, tissue over 0.3)
FLAT_WINDOW = 5    # reduced px over which a pixel's own texture is measured
AGREE_PITCHES = 1.5  # reach, in tile pitches, of the agreement with the tiles' own brightness (PROVISIONAL)


def read_section(tem: str, section: str) -> dict:
    """The section's tiles in counts as captured, reduced to SIDE px, with stage positions and stored import gains."""
    base = os.path.join(tem, section, "TEM")
    with open(os.path.join(base, "Stage.mosaic"), encoding="utf-8") as f:
        found = re.findall(r"image:\s*(\S+)\s+\S+\s+vp 3 [\d.-]+ ([\d.-]+) ([\d.-]+)", f.read())
    tiles = sorted(((int(n[:-4]), n, float(x), float(y)) for n, x, y in found))
    level = next((v for v in (16, 4) if os.path.isdir(os.path.join(base, "Quantized", "TilePyramid", f"{v:03d}"))), None)
    if level is None:
        raise ValueError("no Quantized level 016 or 004 (a legacy section?)")
    folder, red = os.path.join(base, "Quantized", "TilePyramid", f"{level:03d}"), SIDE // level

    def read(t: tuple) -> tuple[np.ndarray, float] | None:
        path = os.path.join(folder, t[1])
        if not os.path.exists(path):
            return None
        with Image.open(path) as im:
            text = im.text["nornir_crush"]
            codes = np.array(im)
        params, info = noise_crush.CrushParams.from_json(text), json.loads(text)
        gain = float(info["import_gain"]) if info.get("import_gain_corrected") else 1.0
        counts = np.where((codes == 0) | (codes >= params.max_code), np.nan, noise_crush.uncrush(codes, params) * gain)
        h, w = codes.shape[0] // red, codes.shape[1] // red
        with np.errstate(all="ignore"):
            return np.nanmean(counts[:h * red, :w * red].reshape(h, red, w, red), axis=(1, 3)), gain

    with ThreadPoolExecutor(8) as pool:
        got = [(t, r) for t, r in zip(tiles, pool.map(read, tiles)) if r is not None]
    shape = got[0][1][0].shape
    got = [(t, r) for t, r in got if r[0].shape == shape]
    return {"tiles": np.stack([r[0] for _, r in got]), "gain": np.array([r[1] for _, r in got]),
            "x": np.array([t[2] for t, _ in got]), "y": np.array([t[3] for t, _ in got]), "listed": len(tiles)}


def passes(x: np.ndarray) -> np.ndarray:
    """Capture pass of each tile: runs whose columns advance in one direction."""
    col = np.round((x - x.min()) / np.median(np.diff(np.unique(np.round(x))))).astype(int)
    lab, cur, sign = np.zeros(len(x), int), 0, 0
    for i in range(1, len(x)):
        d = np.sign(col[i] - col[i - 1])
        if d and d != sign:
            cur, sign = cur + 1, d
        lab[i] = cur
    return lab


def agreed(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """What two log brightnesses both show: the smaller where they have the same sign, else nothing."""
    return np.where(np.sign(a) == np.sign(b), np.sign(a) * np.minimum(abs(a), abs(b)), 0.)


def resin(tiles: np.ndarray) -> np.ndarray:
    """Bright blank resin (tears), with a margin. Tiles overlap there on nothing but the tear's edge, whose misplacement
    reads as a brightness difference. Looked for only in sections that have wholly blank tiles."""
    level = np.nanmedian(tiles, (1, 2))
    texture = np.nanstd(tiles, (1, 2)) / level
    blank = (texture < FLAT * np.nanmedian(texture)) & (level > np.nanmedian(level))
    if not blank.any():
        return np.zeros(tiles.shape, bool)
    filled, size = np.nan_to_num(tiles), (0, FLAT_WINDOW, FLAT_WINDOW)
    mean = uniform_filter(filled, size)
    local = np.sqrt(np.maximum(uniform_filter(filled ** 2, size) - mean ** 2, 0)) / np.maximum(mean, 1)
    flat = (local < FLAT * np.median(local[~blank])) & (mean > np.nanmedian(level))
    return binary_dilation(flat, np.ones((1, 2 * FLAT_WINDOW + 1, 2 * FLAT_WINDOW + 1), bool))


class Section:
    """One section's tiles, their neighbours and the separate correction steps."""

    def __init__(self, tiles: np.ndarray, x: np.ndarray, y: np.ndarray) -> None:
        self.tiles, self.x, self.y, self.n = np.where(resin(tiles), np.nan, tiles), x, y, len(x)
        _, h, w = tiles.shape
        self.place = {k: tile_gains.TilePlacement(float(y[k]), float(x[k]), h * SIDE, w * SIDE) for k in range(self.n)}
        lx, ly = passes(x), passes(y)
        self.lab = lx if lx.max() <= ly.max() else ly
        pitch = [float(np.median(np.diff(np.unique(np.round(v))))) / SIDE for v in (x, y)]
        self.u = ((np.arange(w) + .5) / w - .5) * w / pitch[0]
        self.v = ((np.arange(h) + .5) / h - .5) * h / pitch[1]

    def overlaps(self, tiles: np.ndarray) -> list:
        return tile_gains.measure_overlaps(self.place, lambda k: tiles[k], SIDE, .5, float("inf"))[0]

    def _windows(self, capture_pass: int) -> list[np.ndarray]:
        """The tiles of a pass in runs of about WINDOW, those with enough tiles for a fit."""
        t = np.flatnonzero(self.lab == capture_pass)
        return [p for p in np.array_split(t, max(1, round(len(t) / WINDOW))) if len(p) >= 25]

    def shading(self) -> np.ndarray:
        """Step: the shade map to divide each tile by, fitted inside the tiles. Its tilt (left-right, top-bottom) follows
        capture time; its round part is one for the section, the median of the fits, because tiles with dark corners
        (RC2 224's last ones, over 20% at the bottom) otherwise bend it for every tile captured with them."""
        a, n = self.tiles, self.n
        level = np.nanmedian(a, (1, 2))
        level = np.where(np.isfinite(level), level / np.nanmedian(level), 1.)

        def fit(t: np.ndarray) -> np.ndarray | None:
            f = tile_shading.field_from_reductions(np.nan_to_num(a[t]), np.isfinite(a[t]) * 64., level[t], min_tiles=20)
            return None if f is None else np.array(f.coefficients)

        basis = np.stack([tile_shading.evaluate(np.eye(6)[k], *a.shape[1:]) for k in range(6)])
        whole = fit(np.arange(n))
        whole = np.eye(6)[0] if whole is None else whole
        every = [c for k in np.unique(self.lab) for p in self._windows(k) if (c := fit(p)) is not None]
        round_part = (np.median(every, 0) if every else whole)[3:]
        out = np.empty_like(a)
        for k in np.unique(self.lab):
            t = np.flatnonzero(self.lab == k)
            fits = [(p.mean(), c) for p in self._windows(k) if (c := fit(p)) is not None]
            if not fits:
                out[t] = np.tensordot(whole, basis, 1)
                continue
            at, c = np.array([f[0] for f in fits]), np.stack([f[1] for f in fits])
            coef = np.stack([np.interp(t, at, c[:, j]) for j in range(6)], 1)
            if len(fits) > 1:  # past the outer window centres, carry on along the last slope
                for side, i, j in ((t < at[0], 0, 1), (t > at[-1], -1, -2)):
                    coef[side] = c[i] + (t[side] - at[i])[:, None] * (c[j] - c[i]) / (at[j] - at[i])
            coef[:, 3:] = round_part
            out[t] = np.tensordot(coef, basis, 1)
        return out

    def beam(self, tiles: np.ndarray, ms: list) -> np.ndarray:
        """Step: log brightness of each tile from the overlaps; its slow part kept only as far as the tiles' own
        brightness shows the same change: first the beam's change over capture time, a white stripe's jump included,
        then what is left across the section."""
        n, m = self.n, len(ms)
        i, j = np.array([q.tile_i for q in ms]), np.array([q.tile_j for q in ms])
        d = np.array([q.log_ratio for q in ms])
        eq = coo_matrix((np.r_[np.ones(m), -np.ones(m)], (np.r_[np.arange(m), np.arange(m)], np.r_[j, i])), (m, n)).tocsr()
        c = np.arange(n - 1)
        tie = coo_matrix((np.r_[np.ones(n - 1), -np.ones(n - 1)], (np.r_[c, c], np.r_[c + 1, c])), (n - 1, n)).tocsr()
        weight, a = np.ones(m), np.zeros(n)
        for _ in range(30):  # Huber: a disagreeing overlap keeps its pull, so error spreads instead of gathering in a line
            a = spsolve((eq.T @ diags(weight) @ eq + 1e-3 * tie.T @ tie + 1e-9 * identity(n)).tocsc(), eq.T @ (weight * d))
            r = np.abs(eq @ a - d)
            weight = np.minimum(1, 3 * max(1.4826 * np.median(r), .002) / np.maximum(r, 1e-9))
        a -= np.median(a)
        raw = np.log(np.nanmedian(tiles, (1, 2)))
        raw -= np.nanmedian(raw)
        ok = np.isfinite(raw)
        dist = np.hypot(self.x[:, None] - self.x, self.y[:, None] - self.y)
        pitch = np.median(np.sort(dist, 1)[:, 1])
        near = dist <= 2.6 * pitch
        dev = np.array([raw[k] - np.median(raw[near[k] & ok]) if ok[k] else np.nan for k in range(n)])
        ok &= np.abs(dev) < 3 * max(1.4826 * np.nanmedian(np.abs(dev - np.nanmedian(dev))), .005)  # hole or resin tiles
        w = np.exp(-.5 * (dist / (AGREE_PITCHES * pitch)) ** 2) * ok
        den = w.sum(1)
        den = np.where(den > 1e-6, den, np.inf)
        raw = np.where(ok, raw, 0.)
        in_time = self._over_time(a, raw, ok)
        smooth, own = w @ (a - in_time) / den, w @ (raw - in_time * ok) / den
        out = a + w @ (agreed(smooth, own) - smooth) / den  # smoothed again, so the rule adds no edges of its own
        linked = np.isin(np.arange(n), np.r_[i, j])
        for k in np.flatnonzero(~linked) if linked.any() else ():  # nothing measured (blank resin): as its neighbours
            reach = max(AGREE_PITCHES * pitch, dist[k][linked].min())
            near_k = np.exp(-.5 * (dist[k] / reach) ** 2) * linked
            out[k] = near_k @ out / near_k.sum()
        return out

    def _over_time(self, a: np.ndarray, raw: np.ndarray, ok: np.ndarray) -> np.ndarray:
        """The change over capture time, within each pass and smoothed over about a column, that both a and raw show."""
        t = np.arange(self.n)
        lab = np.maximum(self.lab, 1) if self.lab.max() == 2 else self.lab  # the first column belongs to the pass it starts
        column = np.median(np.unique(np.round((self.x - self.x.min()) / 500), return_counts=True)[1])
        w = np.exp(-.5 * ((t[:, None] - t) / column) ** 2) * (lab[:, None] == lab) * ok
        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        return agreed(w @ a, w @ raw)

    def overlap_shading(self, ms: list, log_gain: np.ndarray) -> np.ndarray:
        """Step: the shade map left in the overlaps after log_gain, smoothed over capture time (the touch-up)."""
        slope = {}
        for direction in ("TB", "LR"):
            q = [m for m in ms if m.direction == direction]
            e = np.array([-(m.log_ratio + log_gain[m.tile_i] - log_gain[m.tile_j]) for m in q for _ in (0, 1)])
            t = np.array([k for m in q for k in (m.tile_i, m.tile_j)])
            order = np.argsort(e)
            e, t = e[order], t[order]
            slope[direction] = np.zeros(self.n)
            for k in range(self.n):
                w = np.exp(-.5 * ((t - k) / TOUCHUP_SIGMA) ** 2) * (self.lab[t] == self.lab[k])
                if (w > 1e-3).sum() >= 20:
                    c = np.cumsum(w)
                    slope[direction][k] = e[np.searchsorted(c, c[-1] / 2)]
        return np.exp(slope["TB"][:, None, None] * self.v[None, :, None] + slope["LR"][:, None, None] * self.u)

    def score(self, tiles: np.ndarray, ms: list, g: np.ndarray) -> list[float]:
        """The result columns for tiles divided by exp(g)."""
        left = np.array([100 * (m.log_ratio + g[m.tile_i] - g[m.tile_j]) for m in ms])
        lines: dict = {}
        for m, v in zip(ms, left):
            along, across = (self.x, self.y) if m.direction == "TB" else (self.y, self.x)
            lines.setdefault((m.direction, round(across[m.tile_i] / 500)), []).append((along[m.tile_i], v))
        step = max([abs(np.median([v for _, v in sorted(q)][k:k + 5])) for q in lines.values() for k in range(len(q) - 4)] or [0])
        level = np.log(np.nanmedian(tiles, (1, 2))) - g
        u, w = ((v - v.mean()) / np.ptp(v) * 2 for v in (self.x, self.y))
        base, ok = np.stack([np.ones_like(u), u, w, u * u, w * w, u * w], 1), np.isfinite(level)
        for _ in range(4):
            c = np.linalg.lstsq(base[ok], level[ok], rcond=None)[0]
            r = level - base @ c
            ok = np.isfinite(level) & (np.abs(r) < 2.5 * 1.4826 * np.nanmedian(np.abs(r[ok])))
        size = [100 * float(np.ptp(np.percentile(base[:, k] @ c[k], [5, 95]))) for k in ([1, 3], [2, 4])]
        return [*np.percentile(np.abs(left), [50, 95]), step, *size, *np.exp(np.percentile(g, [1, 99]))]


def panel(s: Section, tiles: np.ndarray, g: np.ndarray, title: str, width: int = 700) -> Image.Image:
    """The section drawn from the corrected tiles at one contrast (0.6 to 1.4 of its median)."""
    h, w = tiles.shape[1:]
    x, y = ((v - v.min()) / SIDE for v in (s.x, s.y))
    page = np.full((int(y.max()) + h + 1, int(x.max()) + w + 1), np.nan)
    for k in range(s.n):
        page[int(y[k]):int(y[k]) + h, int(x[k]):int(x[k]) + w] = tiles[k] / np.exp(g[k])
    grey = np.clip((np.nan_to_num(page / np.nanmedian(page)) - .6) / .8 * 255, 0, 255).astype(np.uint8)
    im = Image.fromarray(grey).resize((width, page.shape[0] * width // page.shape[1]), Image.LANCZOS)
    out = Image.new("L", (width, im.height + 30))
    out.paste(im, (0, 30))
    ImageDraw.Draw(out).text((6, 6), title, 255, font_size=18)
    return out


def run(job: tuple[str, str, str]) -> tuple[str, list[str], str]:
    """Correct and score one section; returns its rows, or the reason it was skipped."""
    tem, out, section = job
    try:
        data = read_section(tem, section)
        s = Section(data["tiles"], data["x"], data["y"])
        none = np.zeros(s.n)
        stored = np.log(data["gain"])
        whole = tile_shading.field_from_reductions(np.nan_to_num(s.tiles), np.isfinite(s.tiles) * 64., data["gain"])
        today = np.ones_like(s.tiles[0]) if whole is None else tile_shading.evaluate(whole.coefficients, *s.tiles.shape[1:])
        field = s.shading()
        shaded = s.tiles / field
        ms = s.overlaps(shaded)
        g = s.beam(shaded, ms)
        start = time.perf_counter()
        field = field * s.overlap_shading(ms, g)
        touch_s = time.perf_counter() - start
        versions = [("as captured", np.ones_like(today), none), ("stored today", today, stored), ("new", field, g)]
        rows = ["\t".join([section, str(s.n), str(data["listed"]), name] + [f"{v:.2f}" for v in s.score(s.tiles / t, s.overlaps(s.tiles / t), q)]
                          + [f"{touch_s:.1f}"]) for name, t, q in versions]
        ims = [panel(s, data["tiles"] / t, q, f"{section}: {name}") for name, t, q in versions]
        page = Image.new("L", (710 * len(ims), ims[0].height))
        for k, im in enumerate(ims):
            page.paste(im, (k * 710, 0))
        page.save(os.path.join(out, f"{section}.jpg"), quality=88)
        return section, rows, ""
    except (OSError, ValueError, KeyError, IndexError, np.linalg.LinAlgError) as e:
        return section, [], f"{type(e).__name__}: {e}"


def main() -> None:
    tem, out, sections = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "results.tsv"), "a", encoding="utf-8") as f, ProcessPoolExecutor(4) as pool:
        if not f.tell():
            f.write("section\ttiles\tlisted\tversion\tmismatch_median\tmismatch_p95\tworst_step\ttrend_x\ttrend_y\tgain_p1\tgain_p99\ttouchup_s\n")
        for section, rows, error in pool.map(run, [(tem, out, s) for s in sections]):
            f.writelines(r + "\n" for r in rows)
            f.flush()
            print(section, error or "done", flush=True)


if __name__ == "__main__":
    main()
