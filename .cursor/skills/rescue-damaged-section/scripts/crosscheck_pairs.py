"""Masked NCC of every tile pair within RADIUS stage pitches of each other; writes crosscheck_pairs.tsv.

The downsample follows the filter (rescue_images.score_ds): ds4 for a crushed section's QuantMean filter
(prepass_quantmean.py), ds16 for every other; the ds column records it for pair_rounds and calibrate. overlap_frac
is in units of a 4080 x 4080 full-res tile at any downsample.

Environment: CROSSCHECK_STAGE_MOSAIC (mosaic whose positions define neighbours), CROSSCHECK_LAYOUT (the layout
to test, a mosaic name in the section folder), CROSSCHECK_EXTREMA=1 (mask large black/white regions as translate
does), CROSSCHECK_OUT (output file name).

Every tile's FFTs are computed once into one shared array (nornir's create_shared_memory_array: /dev/shm, or a
temp-file memmap when it doesn't fit) that all workers read; each pair then costs only its six inverse FFTs. The
array is released when the run ends.

stage_dist is the distance between the two tiles' Stage corners (full-res px). second_ncc is the best NCC more than
SECOND_PX (full-res) from the peak: a peak that barely beats it is not unique.

Pairs more than NULL_PITCHES apart on Stage never overlapped in the capture, so they are the section's null. Trust
(breakdown.trusted) tests a join's NCC at the placement its layout gives, not the best over the whole map, so a far
pair is scored the same way: at the layout offset of a randomly drawn near pair (null_ncc, with its overlap_frac in
null_frac; nan for near pairs). The best over every placement (best_ncc) is a maximum over hundreds of thousands of
placements and scores far higher on noise: on crushed RC3-v2 1619 (ds4 QuantMean, 2026-12-05) far pairs' best_ncc
reached p99 0.81, their NCC at join placements p99 0.33 (1506: 0.93 and 0.68 on a 42-tile sample).

Run with RESCUE_SECTION_DIR set to the channel folder of the isolated copy (<copy>/TEM/<section>/TEM) and RESCUE_FILTER
to the filter to read (rescue_images.py). See ../SKILL.md.

Stage tiles the layout lacks are left out and listed, split into tiles James removed (the "removed" list of a
pair_rounds answers file whose config names this Stage mosaic, in RESCUE_WORK_DIR or one folder below) and other."""
import glob
import os
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image
from scipy import fft

import rescue_images

SECTION = rescue_images.section_dir()
OUT = os.environ.get("RESCUE_WORK_DIR", os.path.dirname(os.path.dirname(os.path.dirname(SECTION))))
DS = rescue_images.score_ds(SECTION)  # 4 for QuantMean, else 16
IMG = rescue_images.level_dir(SECTION, DS)
CRUSH = rescue_images.crush(SECTION)  # quantized tiles: codes, code 0 is tissue
MIN_OVERLAP_PX = rescue_images.min_overlap_px(DS)  # ~4.6% of a tile: the main best_* columns, as before
SMALL_OVERLAP_PX = rescue_images.small_overlap_px(DS)  # ~0.5%: smaller overlaps get their own small_* columns
TILE_PX = rescue_images.tile_px(DS)  # overlap_frac's unit
RADIUS = 4.5           # in stage pitches
NULL_PITCHES = 1.5     # = calibrate.NULL_PITCHES: Stage corners further apart than this never overlapped
SECOND_PX = 50         # full-res px around the peak excluded from second_ncc
WORKERS = 16
LAYOUT = os.environ.get("CROSSCHECK_LAYOUT", "Translated_final.mosaic")

# Set in each worker by _attach: the shared FFT array (tiles x 3 x N x N//2+1), tile id -> row, padded size.
_ffts: np.ndarray | None = None
_slot: dict = {}
N = 0


def _attach(meta, slot: dict) -> None:
    import nornir_imageregistration
    global _ffts, _slot, N
    _ffts = nornir_imageregistration.ImageParamToNumpyImageArray(meta)
    _slot = slot
    N = _ffts.shape[2]


def masked_tile(tid: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One tile at DS as scored here: (tile * mask, mask as float32, mask as bool)."""
    a = rescue_images.read_tile(os.path.join(IMG, "%03d.png" % tid), CRUSH)
    valid = rescue_images.valid_mask(a, CRUSH)
    if os.environ.get("CROSSCHECK_EXTREMA") == "1":
        # Large black/white regions are excluded the way translate does (size cutoff 1% of the tile).
        import nornir_imageregistration
        valid = valid & np.asarray(nornir_imageregistration.CreateExtremaMask(a, mask=valid, size_cutoff=0.01), dtype=bool)
    m = valid.astype(np.float32)
    return a * m, m, valid


def spectra(a: np.ndarray, m: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """FFTs of a masked tile, its square and its mask, padded to size."""
    return fft.rfft2(a, (size, size)), fft.rfft2(a * a, (size, size)), fft.rfft2(m, (size, size))


def fill(tid: int) -> float:
    """Write FFT of a*m, a^2*m and m for one tile into the shared array; return the tile's intensity std."""
    a, m, valid = masked_tile(tid)
    for row, spectrum in zip(_ffts[_slot[tid]], spectra(a, m, N)):
        row[:] = spectrum
    return float(a[valid].std()) if valid.any() else 0.0


def masked_ncc(ta: int, tb: int) -> tuple[np.ndarray, np.ndarray]:
    """masked_ncc_spectra of two tiles in the shared array, which exists only in main's workers."""
    return masked_ncc_spectra(_ffts[_slot[ta]], _ffts[_slot[tb]], N)


def masked_ncc_images(a: np.ndarray, ma: np.ndarray, b: np.ndarray, mb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """masked_ncc_spectra of two masked tiles (image * mask, mask), for callers without the shared array."""
    size = fft.next_fast_len(2 * max(a.shape + b.shape))  # no wrap-around, as main pads
    return masked_ncc_spectra(spectra(a, ma, size), spectra(b, mb, size), size)


def masked_ncc_spectra(sa3: Sequence[np.ndarray], sb3: Sequence[np.ndarray], size: int) -> tuple[np.ndarray, np.ndarray]:
    """NCC and overlap (px) for every placement of tile b relative to tile a; shift s means b sits at +s in a's
    frame. Each tile is given as its spectra() at size."""
    fa, fa2, fma = sa3
    fb, fb2, fmb = sb3
    inv = lambda x: fft.irfft2(x, (size, size))
    n = np.maximum(inv(fma * np.conj(fmb)), 0)
    sa = inv(fa * np.conj(fmb))
    sb = inv(fma * np.conj(fb))
    sab = inv(fa * np.conj(fb))
    saa = inv(fa2 * np.conj(fmb))
    sbb = inv(fma * np.conj(fb2))
    safe = np.where(n >= SMALL_OVERLAP_PX, n, np.inf)
    num = sab - sa * sb / safe
    var_a = saa - sa * sa / safe
    var_b = sbb - sb * sb / safe
    # intensity std below ~2 grey levels in the overlap is flat resin or background: NCC is meaningless there
    ok = (n >= SMALL_OVERLAP_PX) & (var_a > 4.0 * safe) & (var_b > 4.0 * safe)
    den = np.sqrt(np.where(ok, var_a * var_b, 1.0))
    ncc = np.where(ok, num / den, -np.inf)
    ncc = np.where(ncc > 1.0001, -np.inf, ncc)
    return ncc, n


def second_best(ncc: np.ndarray, iy: int, ix: int) -> float:
    """The best NCC more than SECOND_PX full-res px from the peak at (iy, ix) (wrapped shifts)."""
    r = int(np.ceil(SECOND_PX / DS))
    k = np.arange(ncc.shape[0])
    yy = np.minimum(np.abs(k - iy), ncc.shape[0] - np.abs(k - iy))
    xx = np.minimum(np.abs(k - ix), ncc.shape[1] - np.abs(k - ix))
    disk = (yy[:, None] ** 2 + xx[None, :] ** 2) <= r * r
    return float(np.max(np.where(disk, -np.inf, ncc)))


def at_shift(ncc: np.ndarray, n: np.ndarray, shift: tuple) -> tuple[float, float]:
    """NCC and overlap_frac with b at shift (DS px, b's origin in a's frame)."""
    y, x = int(round(shift[0])) % N, int(round(shift[1])) % N
    return float(ncc[y, x]), float(n[y, x]) / TILE_PX


def work(job):
    # exp: {tb: (dy, dx) expected shift in DS px}; sd: {tb: Stage corner distance, full-res px};
    # std: {tile: intensity std}; nul: {tb: a near pair's layout shift (DS px) to score a far pair at}
    ta, partners, exp, sd, std, nul = job
    rows = []
    for tb in partners:
        every, n = masked_ncc(ta, tb)  # every placement from SMALL_OVERLAP_PX up
        ncc = np.where(n >= MIN_OVERLAP_PX, every, -np.inf)  # the overlaps the best_* columns have always covered
        small = np.where(n < MIN_OVERLAP_PX, every, -np.inf)  # the smaller ones, scored since q002240
        sy, sx = np.unravel_index(int(np.argmax(small)), small.shape)
        small_best = float(small[sy, sx])
        iy, ix = np.unravel_index(int(np.argmax(ncc)), ncc.shape)
        best = float(ncc[iy, ix])
        dy = iy if iy < N // 2 else iy - N
        dx = ix if ix < N // 2 else ix - N
        ey, ex = exp[tb]
        at_expected, _ = at_shift(ncc, n, (ey, ex))
        null_ncc, null_frac = at_shift(ncc, n, nul[tb]) if tb in nul else (float("nan"), float("nan"))
        rows.append((ta, tb, best, dy * DS, dx * DS, float(n[iy, ix]) / TILE_PX, at_expected, ey * DS, ex * DS,
                     std[ta], std[tb], sd[tb], second_best(ncc, iy, ix), null_ncc, null_frac, DS,
                     small_best, (sy if sy < N // 2 else sy - N) * DS, (sx if sx < N // 2 else sx - N) * DS,
                     float(n[sy, sx]) / TILE_PX, at_shift(every, n, (ey, ex))[0]))
    return rows


def expected_offset(a, b, corner_offset: np.ndarray) -> tuple:
    """Where the layout puts tile b's image origin in tile a's image frame, in DS px.

    Points in the two tiles' target-space overlap are mapped back through each tile's own transform; for a point
    seen at source pa in a and pb in b, b's origin sits at pa - pb. For a translation this equals the difference of
    the bounding-box corners, but a warped (Grid) tile's corners move with the mesh, so corners give wrong offsets
    there. Tiles whose boxes don't overlap fall back to the corner difference (their NCC at the layout has no overlap
    to score anyway)."""
    import nornir_imageregistration
    ba, bb = a.TargetSpaceBoundingBox, b.TargetSpaceBoundingBox
    y0, x0 = max(ba.MinY, bb.MinY), max(ba.MinX, bb.MinX)
    y1, x1 = min(ba.MaxY, bb.MaxY), min(ba.MaxX, bb.MaxX)
    if y1 > y0 and x1 > x0:
        gy, gx = np.meshgrid(np.linspace(y0, y1, 9), np.linspace(x0, x1, 9), indexing="ij")
        pts = np.column_stack((gy.ravel(), gx.ravel()))
        pa = nornir_imageregistration.EnsureNumpyArray(a.Transform.InverseTransform(pts)).astype(float)
        pb = nornir_imageregistration.EnsureNumpyArray(b.Transform.InverseTransform(pts)).astype(float)

        def inside(p, box):
            return (np.isfinite(p).all(axis=1) & (p[:, 0] >= box.MinY) & (p[:, 0] <= box.MaxY)
                    & (p[:, 1] >= box.MinX) & (p[:, 1] <= box.MaxX))

        ok = inside(pa, a.SourceSpaceBoundingBox) & inside(pb, b.SourceSpaceBoundingBox)
        if ok.any():
            return tuple(np.median(pa[ok] - pb[ok], axis=0) / DS)
    return tuple(corner_offset / DS)


def removed_in_answers(folder: str, stage_path: str) -> set[int]:
    """Tiles James removed: the "removed" lists of the answers files of every pair_rounds config in *folder* or one
    level below whose "stage" is this Stage mosaic (the same section)."""
    import json
    removed: set[int] = set()
    for path in sorted(glob.glob(os.path.join(folder, "*.json")) + glob.glob(os.path.join(folder, "*", "*.json"))):
        try:
            if os.path.getsize(path) > 1 << 20:
                continue
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
            if not (isinstance(cfg, dict) and isinstance(cfg.get("stage"), str) and isinstance(cfg.get("answers"), str)
                    and os.path.exists(cfg["stage"]) and os.path.samefile(cfg["stage"], stage_path)
                    and os.path.exists(cfg["answers"])):
                continue
            with open(cfg["answers"], encoding="utf-8") as f:
                removed |= {int(t) for t in json.load(f).get("removed", [])}
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return removed


def restrict_to_layout(stage_ids: set[int], layout_ids: set[int], removed: set[int]
                       ) -> tuple[list[int], list[int], list[int]]:
    """The Stage tiles the layout holds (the ones scored), and the ones it lacks split into removed in answers and
    other. A pair with a tile the layout lacks has no layout offset to score. RC3-v2 1506 Translated_r03 (2026-12-05)
    lacks 35 Stage tiles, 13 of them removed by James; refusing the layout, or putting them back with
    replace_tiles.py plus, would undo his removals."""
    missing = sorted(stage_ids - layout_ids)
    return (sorted(stage_ids & layout_ids), [t for t in missing if t in removed],
            [t for t in missing if t not in removed])


def main() -> None:
    import nornir_imageregistration.mosaic_tileset
    from nornir_imageregistration import Mosaic

    def tileset(name):
        return nornir_imageregistration.mosaic_tileset.CreateFromMosaic(
            Mosaic.LoadFromMosaicFile(os.path.join(SECTION, name)), image_folder=IMG, image_to_source_space_scale=DS)

    def corners(ts, ids):
        return np.array([[ts[i].TargetSpaceBoundingBox.MinY, ts[i].TargetSpaceBoundingBox.MinX] for i in ids])

    # The pre-2026-11-04 pruned mosaic (moved to the backup folder), so the pair list matches the earlier run.
    stage_name = os.environ["CROSSCHECK_STAGE_MOSAIC"]
    stage_ts = tileset(stage_name)
    layout_ts = tileset(LAYOUT)
    ids, removed, other = restrict_to_layout(set(stage_ts), set(layout_ts),
                                             removed_in_answers(OUT, os.path.join(SECTION, stage_name)))
    if removed or other:
        print(f"{LAYOUT} lacks {len(removed) + len(other)} tiles of {stage_name}; scoring the {len(ids)} it holds. "
              f"Removed in pair_rounds answers: {len(removed)} {removed}; other (translate drops, prunes): "
              f"{len(other)} {other}", flush=True)
    stage = corners(stage_ts, ids)
    layout = corners(layout_ts, ids)
    d = np.linalg.norm(stage[:, None] - stage[None], axis=2)
    pitch = np.median(np.sort(d, axis=1)[:, 1])
    jobs = []
    for i, ta in enumerate(ids):
        near = [j for j in range(i + 1, len(ids)) if d[i, j] <= RADIUS * pitch]
        if near:
            exp = {ids[j]: expected_offset(layout_ts[ta], layout_ts[ids[j]], layout[j] - layout[i]) for j in near}
            jobs.append((ta, [ids[j] for j in near], exp, {ids[j]: float(d[i, j]) for j in near}))
    # The null placements: the layout offsets of the pairs that were neighbours in the capture, each far pair one of
    # them drawn at random (fixed seed), so the null sees the joins' overlaps and the far tiles' own masks.
    donors = [e[tb] for _, partners, e, sd in jobs for tb in partners if sd[tb] <= NULL_PITCHES * pitch]
    rng = np.random.default_rng(0)
    nuls = []
    for _, partners, _, sd in jobs:
        far = [tb for tb in partners if sd[tb] > NULL_PITCHES * pitch]
        nuls.append({tb: donors[k] for tb, k in zip(far, rng.integers(len(donors), size=len(far)))} if donors else {})
    print(f"{rescue_images.filter_name()} at ds{DS}: {IMG}", flush=True)
    print("tiles", len(ids), "pairs", sum(len(j[1]) for j in jobs), "pitch", pitch, "null pairs",
          sum(len(x) for x in nuls), flush=True)

    # Pad to twice the largest tile so every relative placement is scored without wrap-around.
    size = max(max(Image.open(os.path.join(IMG, f"{t:03d}.png")).size) for t in ids)
    n_pad = fft.next_fast_len(2 * size)
    shape = (len(ids), 3, n_pad, n_pad // 2 + 1)
    meta, ffts = nornir_imageregistration.create_shared_memory_array(shape, np.complex64, read_only=False)
    print(f"tile FFTs {ffts.nbytes / 2**30:.1f} GB ({type(meta).__name__})", flush=True)
    slot = {t: k for k, t in enumerate(ids)}

    workers = min(WORKERS, os.cpu_count() or 4)
    t0 = time.perf_counter()
    out = os.path.join(OUT, os.environ.get("CROSSCHECK_OUT", "crosscheck_pairs.tsv"))
    try:
        with open(out, "w", encoding="ascii") as f, \
                ProcessPoolExecutor(workers, initializer=_attach, initargs=(meta, slot)) as pool:
            # pool.map returns only after every tile is filled, so the pair phase never reads an unfilled row.
            std = dict(zip(ids, pool.map(fill, ids, chunksize=8)))
            print(f"tile FFTs done {time.perf_counter() - t0:.0f}s", flush=True)
            jobs = [(ta, partners, exp, sd, {t: std[t] for t in (ta, *partners)}, nul)
                    for (ta, partners, exp, sd), nul in zip(jobs, nuls)]
            f.write("A\tB\tbest_ncc\tbest_dy\tbest_dx\toverlap_frac\tncc_at_layout\tlayout_dy\tlayout_dx\tstdA\tstdB"
                    "\tstage_dist\tsecond_ncc\tnull_ncc\tnull_frac\tds"
                    "\tsmall_ncc\tsmall_dy\tsmall_dx\tsmall_overlap_frac\tlayout_ncc_any\n")
            for k, rows in enumerate(pool.map(work, jobs, chunksize=4)):
                for r in rows:
                    f.write("\t".join(f"{v:.4f}" if isinstance(v, float) else str(v) for v in r) + "\n")
                if k % 100 == 0:
                    print(f"{k}/{len(jobs)} {time.perf_counter() - t0:.0f}s", flush=True)
    finally:
        del ffts
        nornir_imageregistration.unlink_shared_memory(meta)
    print("done", time.perf_counter() - t0, "s ->", out, flush=True)


if __name__ == "__main__":
    main()
