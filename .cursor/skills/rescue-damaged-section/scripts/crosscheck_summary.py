"""Summarise a crosscheck_pairs.py TSV: how well the layout agrees with the best correlation peaks.

usage: crosscheck_summary.py <tsv> [more tsv ...]
Immediate neighbours are pairs whose layout distance is under 1.3 tile pitches. For them it prints the median NCC at the
layout, how many score 0.3 or less, and the 'misplaced' pairs: best NCC above 0.6 with the peak more than 640 full-res px
away from the layout offset. Tiles that appear in several misplaced pairs are the likely culprits.

It also sorts the neighbour pairs by the seam-triage rule (SKILL.md, Triage step 8): every placement is judged by its
score against the noise floor of its own overlap size (``rescue_images.band_floors``, the 95th percentile of unrelated
pairs in that size band), never by how much the tiles overlap:
aligned (the layout's score is above its band's floor), peak elsewhere (a placement above its floor lies more than
64 px from the layout; two or more neighbours must agree before a tile moves), no placement above the noise floor
(a tear or capture pass)."""
import collections
import csv
import sys

import numpy as np

import breakdown
import calibrate
import rescue_images

TILE_FULL_PX = 4080.0  # a ds16 tile (255 px) at full resolution; the unit of overlap_frac
AGREE_PX = 64.0  # a placement within this of the layout offset counts as at the layout


def layout_overlap_frac(row: dict) -> float:
    """Overlap, as a fraction of a tile, of the two tiles at the layout's offset (translation tiles)."""
    dy, dx = abs(float(row["layout_dy"])), abs(float(row["layout_dx"]))
    return max(0.0, (TILE_FULL_PX - dy)) * max(0.0, (TILE_FULL_PX - dx)) / TILE_FULL_PX ** 2


def triage_counts(near: list[dict], floors: list[float]) -> collections.Counter:
    """Count the neighbour pairs by triage class (aligned, peak_elsewhere, below_noise_floor, unscored)."""
    counts: collections.Counter = collections.Counter()
    for row in near:
        at = rescue_images._finite(row.get("layout_ncc_any")) or rescue_images._finite(row.get("ncc_at_layout"))
        floor_at_layout = floors[rescue_images.overlap_band(layout_overlap_frac(row))]
        if at is not None and np.isfinite(floor_at_layout) and at >= floor_at_layout:
            counts["aligned"] += 1
            continue
        found = False
        for (score, frac), (dy, dx) in zip(rescue_images.pair_placements(row),
                                           ((float(row["best_dy"]), float(row["best_dx"])),
                                            (float(row.get("small_dy") or "nan"), float(row.get("small_dx") or "nan")))):
            floor = floors[rescue_images.overlap_band(frac)]
            far_from_layout = np.hypot(dy - float(row["layout_dy"]), dx - float(row["layout_dx"])) > AGREE_PX
            if np.isfinite(floor) and score >= floor and far_from_layout:
                found = True
        counts["peak_elsewhere" if found else "below_noise_floor" if at is not None else "unscored"] += 1
    return counts


def summarise(path: str) -> None:
    """Print the layout-agreement summary for one TSV."""
    rows = list(csv.DictReader(open(path), delimiter="\t"))
    pitch = calibrate.section_pitch(breakdown.read_joins(path))  # full-res px, as the TSV's offsets
    near = [r for r in rows if np.hypot(float(r["layout_dy"]), float(r["layout_dx"])) < 1.3 * pitch]
    at_layout = np.array([float(r["ncc_at_layout"]) for r in near])
    at_layout = at_layout[np.isfinite(at_layout)]
    bad = [r for r in near if np.isfinite(float(r["ncc_at_layout"])) and float(r["ncc_at_layout"]) <= 0.3]
    misplaced = [r for r in near if float(r["best_ncc"]) > 0.6 and
                 np.hypot(float(r["best_dy"]) - float(r["layout_dy"]), float(r["best_dx"]) - float(r["layout_dx"])) > 640]
    count = collections.Counter(t for r in misplaced for t in (int(r["A"]), int(r["B"])))
    print(f"{path}: {len(near)} neighbour pairs, median NCC at layout {np.median(at_layout):.2f}, "
          f"{len(bad)} at or below 0.3, {len(misplaced)} misplaced (best NCC > 0.6, peak > 640 px from layout)")
    print("  tiles in most misplaced pairs:", count.most_common(12))
    floors = rescue_images.band_floors(rows, 2.5 * pitch)
    edges = rescue_images.OVERLAP_BAND_EDGES
    print("  noise floor (p95 of unrelated pairs) by overlap size: " + ", ".join(
        f"{100 * edges[b]:.1f}-{min(100 * edges[b + 1], 100):.1f}%: {floors[b]:.2f}" for b in range(len(floors))))
    counts = triage_counts(near, floors)
    print("  triage (score against the floor of its own overlap size): " + ", ".join(
        f"{k} {counts[k]}" for k in ("aligned", "peak_elsewhere", "below_noise_floor", "unscored")))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        summarise(p)
