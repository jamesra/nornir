"""Tests for the per-overlap-size noise floors (rescue_images.band_floors) behind the seam-triage rule."""
import numpy as np

import rescue_images


def _row(far: bool, best: float, frac: float, small: float | None = None, small_frac: float | None = None) -> dict:
    row = {"layout_dy": "9000" if far else "3600", "layout_dx": "0", "best_ncc": str(best), "overlap_frac": str(frac)}
    if small is not None:
        row["small_ncc"], row["small_overlap_frac"] = str(small), str(small_frac)
    return row


def test_overlap_band_edges() -> None:
    """A fraction falls in the band whose lower edge it reaches; the top band takes everything above."""
    assert rescue_images.overlap_band(0.001) == 0
    assert rescue_images.overlap_band(0.03) == 1
    assert rescue_images.overlap_band(0.0462) == 2
    assert rescue_images.overlap_band(0.5) == 3
    assert rescue_images.overlap_band(1.0) == 3


def test_floors_rise_for_small_overlaps() -> None:
    """Chance scores are higher on small overlaps, and each band's floor is its own 95th percentile."""
    rng = np.random.default_rng(1)
    rows = [_row(True, float(rng.uniform(0.2, 0.7)), float(rng.uniform(0.2, 0.9))) for _ in range(200)]
    rows += [_row(True, 0.3, 0.3, float(rng.uniform(0.6, 0.9)), float(rng.uniform(0.005, 0.015))) for _ in range(200)]
    floors = rescue_images.band_floors(rows, 2.5 * 3590.0)
    assert floors[0] > floors[3] + 0.15
    assert 0.55 < floors[3] < 0.70


def test_near_pairs_do_not_set_the_floor_and_thin_bands_borrow() -> None:
    """Only far pairs are samples; a band with too few samples takes the nearest band that has enough."""
    rows = [_row(False, 0.99, 0.5) for _ in range(50)] + [_row(True, 0.5, 0.5) for _ in range(30)]
    floors = rescue_images.band_floors(rows, 2.5 * 3590.0)
    assert floors == [0.5, 0.5, 0.5, 0.5]


def test_no_far_pairs_gives_nan() -> None:
    """Without unrelated pairs there is no noise floor to judge against."""
    assert all(np.isnan(f) for f in rescue_images.band_floors([_row(False, 0.9, 0.5)], 2.5 * 3590.0))
