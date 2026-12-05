"""Write a crushed section's QuantMean filter: float block means of its full-res codes, for the correlation scripts.

usage: prepass_quantmean.py [<channel folder to read level 001 from>]

RESCUE_SECTION_DIR is the isolated copy's channel folder; QuantMean/TilePyramid/004 and 016 are written there.
RESCUE_FILTER names the crushed filter (Quantized) whose level-001 codes are averaged; they are read from the
folder given, else from RESCUE_SECTION_DIR (a copy without level 001 reads the volume's, as RC3 does). Each output
pixel is 1 + scale * the mean of a 4x4 (16x16) block of codes, rounded, as uint16 PNG; 0 stays free for padding.
scale is the largest power of two that keeps the largest code in uint16: 256 for 8-bit codes, 64 for 10-bit (RC3's
prepass_quantmean.py, 2026-12-02, with its QM_SCALE set by hand). Every tile carries a nornir_quantmean chunk (scale,
max_code, downsample); rescue_images reads the stored values, as RC3's crosscheck did. The output is bit-identical to
RC3's on RC3-v2 1506 tiles 013 and 450 (2026-12-05).

Then run crosscheck_pairs.py, pair_rounds.py and calibrate.py with RESCUE_FILTER=QuantMean: they score it at ds4
(rescue_images.score_ds). RC3-v2 874 (2026-12-03): ds4 QuantMean separated near pairs (0.64-0.78) from far pairs
(p95 0.4) where the ds16 codes did not.
"""
from __future__ import annotations

import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image, PngImagePlugin

import rescue_images

FILTER = "QuantMean"
LEVELS = (4, 16)
WORKERS = 32


def quantmean_scale(max_code: int) -> int:
    """The largest power of two s with 1 + s * max_code <= 65535."""
    return 1 << math.floor(math.log2((65535 - 1) / max_code))


def block_means(codes: np.ndarray, f: int) -> np.ndarray:
    """Means of f x f blocks (the partial last row and column of blocks dropped)."""
    h, w = codes.shape
    return codes[:h // f * f, :w // f * f].reshape(h // f, f, w // f, f).mean(axis=(1, 3))


def encode(codes: np.ndarray, f: int, scale: int, max_code: int) -> tuple[np.ndarray, PngImagePlugin.PngInfo]:
    """One QuantMean level of a tile: uint16 1 + scale * block mean, and its nornir_quantmean chunk."""
    out = np.clip(np.rint(1 + scale * block_means(codes.astype(np.float64), f)), 0, 65535).astype(np.uint16)
    info = PngImagePlugin.PngInfo()
    info.add_text(rescue_images.QUANTMEAN_KEY, json.dumps({"scale": scale, "max_code": max_code, "downsample": f}))
    return out, info


def one(job: tuple[str, list[str], int, int]) -> int:
    """Write every level of one tile."""
    src, dsts, scale, max_code = job
    with Image.open(src) as im:
        codes = np.asarray(im)
    for f, dst in zip(LEVELS, dsts):
        out, info = encode(codes, f, scale, max_code)
        Image.fromarray(out).save(dst, pnginfo=info)
    return 1


def main() -> None:
    """Average every level-001 tile of the crushed filter into QuantMean's levels."""
    if len(sys.argv) > 2:
        raise SystemExit(__doc__)
    copy = rescue_images.section_dir()
    source = sys.argv[1] if len(sys.argv) == 2 else copy
    params = rescue_images.crush(source)
    if params is None:
        raise SystemExit(f"{rescue_images.filter_name()} in {source} is not crushed (no nornir_crush chunk); "
                         "QuantMean is for crushed sections")
    src_dir = rescue_images.level_dir(source, 1)
    scale = quantmean_scale(params.max_code)
    out_dirs = [os.path.join(copy, FILTER, "TilePyramid", f"{f:03d}") for f in LEVELS]
    for d in out_dirs:
        os.makedirs(d, exist_ok=True)
    names = sorted(n for n in os.listdir(src_dir) if n.endswith(".png"))
    jobs = [(os.path.join(src_dir, n), [os.path.join(d, n) for d in out_dirs], scale, params.max_code) for n in names]
    with ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 4)) as pool:
        done = sum(pool.map(one, jobs, chunksize=4))
    print(f"{done} tiles from {src_dir} -> {', '.join(out_dirs)} (scale {scale}, max_code {params.max_code})",
          flush=True)


if __name__ == "__main__":
    main()
