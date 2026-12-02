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
"""
from __future__ import annotations

import functools
import glob
import os

import numpy as np
from PIL import Image

from nornir_imageregistration import noise_crush


def filter_name() -> str:
    """The filter the caller chose (RESCUE_FILTER), e.g. Leveled or Quantized."""
    name = os.environ.get("RESCUE_FILTER")
    if not name:
        raise SystemExit("Set RESCUE_FILTER to the filter the rescue reads (Leveled for a classic volume, Quantized for "
                         "a crushed one); see rescue-damaged-section/SKILL.md.")
    return name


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


def read_tile(path: str, params: noise_crush.CrushParams | None) -> np.ndarray:
    """A tile as float32 grey on a 0..255 scale (crushed codes scaled by the section's largest code)."""
    with Image.open(path) as im:
        if params is not None:
            return np.asarray(im, dtype=np.float32) * (255.0 / params.max_code)
        return np.asarray(im if im.mode == "L" else im.convert("L"), dtype=np.float32)


def valid_mask(a: np.ndarray, params: noise_crush.CrushParams | None) -> np.ndarray:
    """Pixels that hold tissue: all of a crushed tile, the non-zero pixels of a Leveled one."""
    return np.ones(a.shape, bool) if params is not None else a > 0


def display_u8(a: np.ndarray, valid: np.ndarray | None, params: noise_crush.CrushParams | None) -> np.ndarray:
    """An image on the 0..255 scale as 8-bit for people: crushed images stretched from their 0.5th to 99.5th
    percentile of valid pixels; Leveled images as they are."""
    a = np.nan_to_num(np.asarray(a, dtype=np.float32))
    if params is not None:
        values = a[valid] if valid is not None and valid.any() else a[a > 0]
        if values.size:
            lo, hi = np.percentile(values, [0.5, 99.5])
            if hi > lo:
                a = (a - lo) * (255.0 / (hi - lo))
    return np.clip(a, 0, 255).astype(np.uint8)
