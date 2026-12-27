"""Which filter the rescue scripts read, and how to read its tiles.

James (2026-12-02, item 103): "The filter should be set by the questioner, and it should know whether it is quantized
or leveled." So the caller names the filter in RESCUE_FILTER (no default: Leveled for a classic volume, Quantized for
a crushed one), and the scripts tell the two apart from the tiles themselves: a crushed tile carries its quantization
in the PNG's nornir_crush chunk (nornir_imageregistration.noise_crush).

Reading a crushed tile differs from a Leveled one in three ways, all handled here:
- its values are codes (8 or 16 bit, up to 2**bits - 1), so it is scaled to 0..255 by the section's largest code
  rather than read as 8-bit grey (PIL's convert("L") clips 16-bit codes);
- code 0 is dark tissue, not missing data, so every pixel is valid (a Leveled tile's 0 is padding);
- a crushed tile uses a small part of its code range, so pictures for people are stretched by the section's own
  percentiles (display_u8).

QuantMean is the crushed section's correlation filter (prepass_quantmean.py): float block means of the Quantized
level-001 codes, stored as 16-bit 1 + scale * mean at ds4 and ds16. RC3-v2 874 (2026-12-03): ds4 QuantMean
separated near pairs (NCC 0.64-0.78) from far pairs (p95 0.4) where the ds16 codes did not. Its tiles are 16-bit
greyscale without a nornir_crush chunk (prepass_quantmean.py adds a nornir_quantmean chunk with scale and max_code;
RC3's earlier tiles have none). They are read as stored (read_tile), 0 is padding, and pictures are stretched like
crushed ones. The correlation scripts score a filter at score_ds: QUANTMEAN_DS for QuantMean tiles, 16 for every
other filter.
"""
from __future__ import annotations

import functools
import glob
import json
import os
import sys

import numpy as np
from PIL import Image

from nornir_imageregistration import noise_crush

QUANTMEAN_KEY = "nornir_quantmean"  # PNG tEXt chunk of a QuantMean tile: {"scale", "max_code", "downsample"}
QUANTMEAN_DS = 4                    # the downsample the correlation scripts score QuantMean tiles at
DEFAULT_DS = 16                     # ... and every other filter
LEGACY_QUANTMEAN = {"scale": 256, "max_code": 255}  # RC3's prepass before the chunk: 8-bit codes, scale 256
SIXTEEN_BIT = ("I;16", "I;16B", "I;16L", "I")


def require_env(name: str, what: str) -> str:
    """The environment variable's value; exits with status 2 and a message naming it when it is unset or empty.

    The message goes to stderr, and to stdout as well when stdout is captured (a log or a pipe): install_rescue.py
    run with only stdout logged "stopped quietly" without RESCUE_FILTER (RC2 850, 2026-12-03)."""
    value = os.environ.get(name)
    if value:
        return value
    message = f"ERROR: {name} is not set. Set it to {what}; see rescue-damaged-section/SKILL.md."
    if not sys.stdout.isatty():
        print(message, flush=True)
    print(message, file=sys.stderr, flush=True)
    raise SystemExit(2)


def filter_name() -> str:
    """The filter the caller chose (RESCUE_FILTER), e.g. Leveled or Quantized."""
    return require_env("RESCUE_FILTER", "the filter the rescue reads (Leveled for a classic volume, Quantized for a "
                                        "crushed one)")


def section_dir() -> str:
    """The isolated copy's channel folder (RESCUE_SECTION_DIR, <copy>/TEM/<section>/TEM)."""
    return require_env("RESCUE_SECTION_DIR", "the channel folder of the isolated copy (<copy>/TEM/<section>/TEM)")


def level_dir(channel_dir: str, ds: int | str) -> str:
    """The filter's TilePyramid folder at downsample ds."""
    level = ds if isinstance(ds, str) else "%03d" % ds
    return os.path.join(channel_dir, filter_name(), "TilePyramid", level)


@functools.cache
def crush(channel_dir: str) -> noise_crush.CrushParams | None:
    """The section's crush parameters when its tiles are quantized, else None (read from one tile's PNG chunk)."""
    for level in ("001", "004", "016"):
        tiles = sorted(glob.glob(os.path.join(level_dir(channel_dir, level), "*.png")))
        if tiles:
            return noise_crush.read_crush_params(tiles[0])
    return None


def quantmean_params(im: Image.Image) -> dict | None:
    """A QuantMean tile's scale and max_code (its nornir_quantmean chunk, else LEGACY_QUANTMEAN for a 16-bit tile
    without a nornir_crush chunk); None for any other tile. Read only to recognise QuantMean (read_tile, score_ds)."""
    text = getattr(im, "text", {}) or {}
    if QUANTMEAN_KEY in text:
        return json.loads(text[QUANTMEAN_KEY])
    if im.mode in SIXTEEN_BIT and noise_crush.PNG_TEXT_KEY not in text:
        return dict(LEGACY_QUANTMEAN)
    return None


def tile_px(ds: float) -> float:
    """overlap_frac's unit at downsample ds: the pixels of a 255 x 255 ds16 tile (4080 x 4080 full-res)."""
    return (255.0 * 16.0 / ds) ** 2


def position_pitch(positions: dict[int, np.ndarray]) -> float:
    """The tile pitch (full-res px) of a layout: the median distance from a tile's origin to its nearest neighbour's."""
    p = np.array(list(positions.values()), dtype=np.float64)
    if len(p) < 2:
        raise ValueError("a tile pitch needs at least two tiles")
    nearest = [np.partition(np.linalg.norm(p - q, axis=1), 1)[1] for q in p]  # [0] is the tile itself
    return float(np.median(nearest))


def min_overlap_px(ds: float) -> float:
    """The smallest overlap the masked NCC scores at downsample ds: 3000 ds16 px (~4.6% of a tile)."""
    return 3000.0 * (16.0 / ds) ** 2


#: The smallest overlap (ds16 px, ~0.5% of a tile) the masked NCC is defined on: it needs enough textured pixels to
#: correlate. No overlap size above it is excluded (James, q002240, 2026-12-18); a score is judged against the noise
#: floor of its own overlap size (:func:`band_floors`).
SMALL_OVERLAP_PX16 = 300.0
#: Overlap-size bands, as fractions of a tile, the noise floor is measured in; the third edge is the old 3000 px floor.
OVERLAP_BAND_EDGES = (0.0, 0.02, 3000.0 / 65025.0, 0.15, 2.0)


def small_overlap_px(ds: float) -> float:
    """The smallest overlap the masked NCC is scored on at downsample ds: 300 ds16 px (~0.5% of a tile)."""
    return SMALL_OVERLAP_PX16 * (16.0 / ds) ** 2


def overlap_band(frac: float) -> int:
    """Index of the overlap-size band (:data:`OVERLAP_BAND_EDGES`) that ``frac`` of a tile falls in."""
    for band in range(len(OVERLAP_BAND_EDGES) - 1):
        if frac < OVERLAP_BAND_EDGES[band + 1]:
            return band
    return len(OVERLAP_BAND_EDGES) - 2


def _finite(value: str | None) -> float | None:
    """A TSV cell as a finite float, else None (missing column, blank, nan, -inf)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def pair_placements(row: dict) -> list[tuple[float, float]]:
    """The (score, overlap fraction) placements a crosscheck row records: the best at 4.6% of a tile or more, and the
    best smaller one (``small_ncc`` columns), whichever the TSV has."""
    out = []
    for score, frac in (("best_ncc", "overlap_frac"), ("small_ncc", "small_overlap_frac")):
        s, f = _finite(row.get(score)), _finite(row.get(frac))
        if s is not None and f is not None:
            out.append((s, f))
    return out


def band_floors(rows: list[dict], far_distance: float, percentile: float = 95.0, min_pairs: int = 20) -> list[float]:
    """The section's noise floor in each overlap-size band: the ``percentile`` of the best scores of unrelated (far)
    pairs whose placement falls in that band. A band with fewer than ``min_pairs`` samples takes the nearest band
    that has enough; nan when no band does."""
    samples: list[list[float]] = [[] for _ in range(len(OVERLAP_BAND_EDGES) - 1)]
    for row in rows:
        dy, dx = _finite(row.get("layout_dy")), _finite(row.get("layout_dx"))
        if dy is None or dx is None or float(np.hypot(dy, dx)) <= far_distance:
            continue
        for score, frac in pair_placements(row):
            samples[overlap_band(frac)].append(score)
    floors = [float(np.percentile(v, percentile)) if len(v) >= min_pairs else float("nan") for v in samples]
    valid = [b for b, f in enumerate(floors) if np.isfinite(f)]
    return [floors[min(valid, key=lambda v: abs(v - b))] if valid else float("nan") for b in range(len(floors))]


@functools.cache
def score_ds(channel_dir: str) -> int:
    """The downsample the correlation scripts read the filter at: QUANTMEAN_DS when its ds4 tiles are QuantMean,
    else DEFAULT_DS."""
    tiles = sorted(glob.glob(os.path.join(level_dir(channel_dir, QUANTMEAN_DS), "*.png")))
    if tiles:
        with Image.open(tiles[0]) as im:
            if quantmean_params(im) is not None:
                return QUANTMEAN_DS
    return DEFAULT_DS


def read_tile(path: str, params: noise_crush.CrushParams | None) -> np.ndarray:
    """A tile as float32 grey on a 0..255 scale (crushed codes scaled by the section's largest code), except a
    QuantMean tile: its stored values (1 + scale * mean code, 0 padding), as RC3's crosscheck scored them. On the
    0..255 scale a crushed tile's texture spans a grey level or two (RC3-v2 1619: std 1.6-1.9), under the masked NCC's
    flat-overlap floor (std 2) meant for Leveled tiles; in stored units that floor is 2/scale of a code."""
    with Image.open(path) as im:
        if params is not None:
            return np.asarray(im, dtype=np.float32) * (255.0 / params.max_code)
        if quantmean_params(im) is not None:
            return np.asarray(im, dtype=np.float32)
        return np.asarray(im if im.mode == "L" else im.convert("L"), dtype=np.float32)


def valid_mask(a: np.ndarray, params: noise_crush.CrushParams | None) -> np.ndarray:
    """Pixels that hold tissue: all of a crushed tile, the non-zero pixels of a Leveled one."""
    return np.ones(a.shape, bool) if params is not None else a > 0


def display_u8(a: np.ndarray, valid: np.ndarray | None, params: noise_crush.CrushParams | None) -> np.ndarray:
    """An image as 8-bit for people: crushed images, and QuantMean ones (values past 255), stretched from their
    0.5th to 99.5th percentile of valid pixels; Leveled images as they are."""
    a = np.nan_to_num(np.asarray(a, dtype=np.float32))
    if params is not None or (a.size and float(a.max()) > 255.0):
        values = a[valid] if valid is not None and valid.any() else a[a > 0]
        if values.size:
            lo, hi = np.percentile(values, [0.5, 99.5])
            if hi > lo:
                a = (a - lo) * (255.0 / (hi - lo))
    return np.clip(a, 0, 255).astype(np.uint8)
