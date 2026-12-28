"""Read-only test of the tile brightness correction on real sections.

usage: brightness_test.py <volume TEM folder> <out folder> <section> [section ...]

Reads each section's Quantized tiles (level 016, else 004), puts the import gain back so the tiles are as captured, and
compares three versions: as captured; as stored today; new, which is what a new import does
(nornir_imageregistration.section_brightness). Writes <out>/results.tsv (one row per section and version) and
<out>/<section>.jpg (three labelled panels, one contrast). Nothing in the volume is written.

Columns: mismatch_median / mismatch_p95: brightness difference between neighbouring tiles where they overlap, percent.
worst_step: the largest jump along a row or column of tiles (median of 5 neighbouring overlaps), percent.
trend_x / trend_y: size of the smooth brightness change across the section, percent (part of it can be tissue).
gain_p1 / gain_p99: range of the per-tile correction (new: relative to the strongest tile). solve_s: seconds to solve.
Runs before 2026-12-28 compared strip medians, not pixels, so their numbers are not comparable with these.
"""
import json
import os
import re
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from nornir_imageregistration import (
    noise_crush,
    section_brightness,
    tile_gains,
    tile_shading,
)
from PIL import Image, ImageDraw

SIDE = 32          # full-res px per px of the reduced tiles the measures use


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


def score(s: section_brightness.SectionBrightness, field: np.ndarray, g: np.ndarray) -> list[float]:
    """The result columns for tiles divided by field and exp(g)."""
    overlaps = s.overlaps(field)
    left = np.array([100 * (m.log_ratio + g[m.tile_i] - g[m.tile_j]) for m in overlaps])
    lines: dict = {}
    for m, v in zip(overlaps, left):
        along, across = (s.x, s.y) if m.direction == tile_gains.TOP_BOTTOM else (s.y, s.x)
        lines.setdefault((m.direction, round(across[m.tile_i] / 500)), []).append((along[m.tile_i], v))
    step = max([abs(np.median([v for _, v in sorted(q)][k:k + 5])) for q in lines.values() for k in range(len(q) - 4)] or [0])
    level = np.log(np.nanmedian(s.tiles / field, (1, 2))) - g
    u, w = ((v - v.mean()) / np.ptp(v) * 2 for v in (s.x, s.y))
    base, ok = np.stack([np.ones_like(u), u, w, u * u, w * w, u * w], 1), np.isfinite(level)
    for _ in range(4):
        c = np.linalg.lstsq(base[ok], level[ok], rcond=None)[0]
        r = level - base @ c
        ok = np.isfinite(level) & (np.abs(r) < 2.5 * 1.4826 * np.nanmedian(np.abs(r[ok])))
    size = [100 * float(np.ptp(np.percentile(base[:, k] @ c[k], [5, 95]))) for k in ([1, 3], [2, 4])]
    return [*np.percentile(np.abs(left), [50, 95]), step, *size, *np.exp(np.percentile(g, [1, 99]))]


def panel(s: section_brightness.SectionBrightness, tiles: np.ndarray, g: np.ndarray, title: str, width: int = 700) -> Image.Image:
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
    warnings.simplefilter('ignore', RuntimeWarning)  # tiles without data
    try:
        data = read_section(tem, section)
        n, h, w = data["tiles"].shape
        placements = {k: tile_gains.TilePlacement(float(data["y"][k]), float(data["x"][k]), h * SIDE, w * SIDE)
                      for k in range(n)}
        s = section_brightness.SectionBrightness(data["tiles"], list(placements.values()), SIDE)
        whole = tile_shading.field_from_reductions(np.nan_to_num(s.tiles), np.isfinite(s.tiles) * 64., data["gain"])
        flat = np.ones((1, h, w))
        today = flat if whole is None else tile_shading.evaluate(whole.coefficients, h, w)[None]
        start = time.perf_counter()
        new = section_brightness.solve(dict(enumerate(data["tiles"])), placements, SIDE)
        seconds = time.perf_counter() - start
        field = s.fields(np.array([new.shading[k] for k in range(n)]))
        versions = [("as captured", flat, np.zeros(n)), ("stored today", today, np.log(data["gain"])),
                    ("new" if new.accepted else "new (rejected)", field, np.log([new.gains[k] for k in range(n)]))]
        rows = ["\t".join([section, str(n), str(data["listed"]), name] + [f"{v:.2f}" for v in score(s, t, q)]
                          + [f"{seconds:.1f}"]) for name, t, q in versions]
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
            f.write("section\ttiles\tlisted\tversion\tmismatch_median\tmismatch_p95\tworst_step\ttrend_x\ttrend_y\tgain_p1\tgain_p99\tsolve_s\n")
        for section, rows, error in pool.map(run, [(tem, out, s) for s in sections]):
            f.writelines(r + "\n" for r in rows)
            f.flush()
            print(section, error or "done", flush=True)


if __name__ == "__main__":
    main()
