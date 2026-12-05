"""calibrate.py: the per-section trust threshold from far Stage pairs, its use in breakdown and pair_rounds, and the
check against James's answers."""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown  # the script folder is not a package
import calibrate
import pair_rounds as pr

COLUMNS = ["A", "B", "best_ncc", "best_dy", "best_dx", "overlap_frac", "ncc_at_layout", "layout_dy", "layout_dx",
           "stdA", "stdB", "stage_dist", "null_ncc", "null_frac"]
NO_STAGE_DIST = [c for c in COLUMNS if c != "stage_dist"]
SIDE, PITCH, SIZE = 12, 900.0, 1000.0
THIN, NORMAL = 0.05, 0.11  # overlap_frac of a strip at the search minimum, and of capture neighbours


def corner(t: int) -> np.ndarray:
    """Stage corner of tile t on a SIDE x SIDE grid."""
    return np.array(divmod(t, SIDE), dtype=float) * PITCH


def section_joins(thin_null: tuple[float, float], seed: int = 3,
                  placed_null: tuple[tuple[float, float], tuple[float, float]] | None = None,
                  normal_null: tuple[float, float] = (0.1, 0.4)) -> list[dict]:
    """Crosscheck rows of every pair within 4.5 pitches: orthogonal neighbours join at 0.9 on the layout (= Stage),
    every other pair is noise: far pairs alternate between a thin strip scoring U(*thin_null) and a normal overlap
    scoring U(*normal_null), away from the layout. Scored at a join placement (null_ncc) they score the same, or
    U(*placed_null[0]) thin and U(*placed_null[1]) normal when given."""
    rng = np.random.default_rng(seed)
    rows = []
    for a in range(SIDE * SIDE):
        for b in range(a + 1, SIDE * SIDE):
            lay = corner(b) - corner(a)
            dist = float(np.hypot(*lay))
            if dist > 4.5 * PITCH:
                continue
            row = {"A": a, "B": b, "layout_dy": lay[0], "layout_dx": lay[1], "stdA": 10.0, "stdB": 10.0,
                   "stage_dist": dist}
            if dist <= PITCH + 1:
                row |= {"best_ncc": 0.9, "best_dy": lay[0], "best_dx": lay[1], "overlap_frac": NORMAL,
                        "ncc_at_layout": 0.9, "null_ncc": math.nan, "null_frac": math.nan}
            else:
                thin = len(rows) % 2 == 0
                score = rng.uniform(*thin_null) if thin else rng.uniform(*normal_null)
                at = score if placed_null is None else rng.uniform(*placed_null[0 if thin else 1])
                row |= {"best_ncc": score, "best_dy": lay[0] + 5000.0, "best_dx": lay[1], "ncc_at_layout": 0.0,
                        "overlap_frac": THIN if thin else NORMAL, "null_ncc": at, "null_frac": THIN if thin else NORMAL}
            rows.append(row)
    return rows


def probe(ncc: float, overlap: float) -> dict:
    """A join on the layout scoring ncc with the given overlap."""
    return {"A": 0, "B": 1, "best_ncc": ncc, "best_dy": 0.0, "best_dx": PITCH, "overlap_frac": overlap,
            "ncc_at_layout": ncc, "layout_dy": 0.0, "layout_dx": PITCH, "stdA": 10.0, "stdB": 10.0,
            "stage_dist": PITCH}


def write_tsv(path, rows: list[dict], columns: list[str] = COLUMNS) -> str:
    path.write_text("\n".join(["\t".join(columns)] + ["\t".join(str(r[c]) for c in columns) for r in rows]) + "\n",
                    encoding="ascii")
    return str(path)


@pytest.fixture(scope="module")
def noisy() -> list[dict]:
    return section_joins((0.2, 0.72))


@pytest.fixture(scope="module")
def clean() -> list[dict]:
    return section_joins((0.1, 0.42))


def test_noisy_section_distrusts_a_thin_strip_but_trusts_a_normal_overlap(noisy):
    cal = calibrate.from_joins(noisy)
    assert cal.calibrated
    assert all(b.null.size >= calibrate.MIN_NULL for b in cal.bins)
    assert cal.threshold(THIN) > 0.69
    assert cal.threshold(NORMAL) == breakdown.MIN_NCC  # its null p99 (~0.40) is below the floor
    assert breakdown.trusted(probe(0.6, THIN))  # the fixed rule trusts the random-looking strip ...
    assert not breakdown.trusted(probe(0.6, THIN), cal)  # ... the calibrated one does not
    assert breakdown.trusted(probe(0.6, NORMAL), cal)
    assert "calibrated" in cal.summary()


def test_clean_section_keeps_the_old_behaviour(clean):
    cal = calibrate.from_joins(clean)
    assert cal.calibrated
    assert {b.threshold for b in cal.bins} == {breakdown.MIN_NCC}
    joins = clean + [probe(s, o) for s in (0.45, 0.5, 0.6) for o in (THIN, NORMAL)]
    assert [breakdown.trusted(j, cal) for j in joins] == [breakdown.trusted(j) for j in joins]


def test_thin_bins_are_pooled_and_thinner_bins_are_never_less_strict(noisy):
    cal = calibrate.from_joins(noisy)
    # no far pair lands in 0.07-0.10 or >= 0.15: those are pooled into a neighbour, leaving two bins
    assert [b.label() for b in cal.bins] == ["<0.07", ">=0.07"]
    reversed_null = [dict(j, overlap_frac=NORMAL if j["overlap_frac"] == THIN else THIN,
                          null_frac=NORMAL if j["null_frac"] == THIN else THIN)
                     if j["stage_dist"] > PITCH + 1 else j for j in noisy]
    cal = calibrate.from_joins(reversed_null)  # the noisy null now sits at normal overlap
    assert cal.threshold(THIN) >= cal.threshold(NORMAL) > 0.69


def test_no_usable_null_falls_back_to_min_ncc(noisy):
    old = [{k: v for k, v in j.items() if k != "stage_dist"} for j in noisy]
    cal = calibrate.from_joins(old)
    assert not cal.calibrated and "stage_dist" in cal.reason
    near_only = [j for j in noisy if j["stage_dist"] <= PITCH + 1]
    cal = calibrate.from_joins(near_only)
    assert not cal.calibrated and cal.threshold(THIN) == breakdown.MIN_NCC
    assert "fixed MIN_NCC" in cal.summary()


def test_trust_uses_the_null_at_join_placements_not_the_best_over_every_placement():
    # RC3-v2 1506 (crushed, ds4 QuantMean, 2026-12-05): far pairs' best over the whole map reached p99 0.82, so only
    # 5 of James's 19 placements cleared it; scored at a join placement the same far pairs score far lower.
    rows = section_joins((0.3, 0.9), placed_null=((-0.2, 0.6), (-0.2, 0.45)), normal_null=(0.3, 0.85))
    cal = calibrate.from_joins(rows)
    assert cal.calibrated and not cal.peak_reason
    assert cal.peak_threshold(NORMAL) > 0.8 and cal.peak_threshold(THIN) > 0.85
    assert cal.threshold(NORMAL) == breakdown.MIN_NCC  # placement null p99 ~0.44, under the floor
    assert cal.threshold(THIN) == pytest.approx(0.592, abs=0.01)
    assert breakdown.trusted(probe(0.6, NORMAL), cal)
    assert not breakdown.trusted(probe(0.55, THIN), cal)
    assert breakdown.min_peak_ncc(probe(0.6, NORMAL), cal) > 0.8  # propose and pair_rounds' start stay strict
    assert "at join placements" in cal.summary() and "best over every placement" in cal.summary()


def test_a_tsv_without_null_ncc_trusts_at_min_ncc_and_keeps_the_peak_null(noisy):
    # RC3's crosscheck_peak2_local.py TSVs, and TSVs before 2026-12-05
    old = [{k: v for k, v in j.items() if k not in ("null_ncc", "null_frac")} for j in noisy]
    cal = calibrate.from_joins(old)
    assert not cal.calibrated and "null_ncc" in cal.reason and cal.threshold(THIN) == breakdown.MIN_NCC
    assert not cal.peak_reason and cal.peak_threshold(THIN) > 0.69
    assert cal.summary().startswith("trust: fixed MIN_NCC 0.5")


def test_breakdown_split_uses_the_calibration(tmp_path, noisy, capsys):
    rows = [dict(j) for j in noisy]
    for j in rows:  # tile 0's neighbours look like a 0.6 thin strip; tile 143's like a 0.6 normal overlap
        if j["stage_dist"] <= PITCH + 1 and 0 in (j["A"], j["B"]):
            j |= {"best_ncc": 0.6, "ncc_at_layout": 0.6, "overlap_frac": THIN}
        if j["stage_dist"] <= PITCH + 1 and SIDE * SIDE - 1 in (j["A"], j["B"]):
            j |= {"best_ncc": 0.6, "ncc_at_layout": 0.6}
    tsv = write_tsv(tmp_path / "x.tsv", rows)
    state = str(tmp_path / "fragments.json")
    breakdown.split(tsv, state, [])
    assert "trust: calibrated" in capsys.readouterr().out
    with open(state, encoding="utf-8") as f:
        frags = [v["tiles"] for v in json.load(f)["fragments"].values()]
    assert [0] in frags and SIDE * SIDE - 1 in frags[0] and len(frags) == 2


def test_breakdown_split_on_an_old_tsv_says_fixed(tmp_path, noisy, capsys):
    tsv = write_tsv(tmp_path / "x.tsv", noisy, NO_STAGE_DIST)
    breakdown.split(tsv, str(tmp_path / "fragments.json"), [])
    assert "trust: fixed MIN_NCC 0.5" in capsys.readouterr().out


def stage_boxes() -> dict[int, pr.Box]:
    return {t: (*corner(t), *(corner(t) + SIZE)) for t in range(SIDE * SIDE)}


def test_pair_rounds_fills_stage_dist_and_checks_james_answers(noisy, capsys, monkeypatch):
    monkeypatch.delenv("RESCUE_SECTION_DIR", raising=False)
    monkeypatch.delenv("RESCUE_FILTER", raising=False)
    stage = stage_boxes()
    joins = [{k: v for k, v in j.items() if k != "stage_dist"} for j in noisy]  # an older TSV
    pairs = {
        # on the layout: scored by ncc_at_layout (0.9), far above the null; the crosscheck peak agrees
        "0|1": {"a": 0, "b": 1, "status": "placed", "offset": [0.0, PITCH], "qid": "q1"},
        # 300 px off the layout and the peak, no tiles to score it: not scored, peak disagrees
        "1|2": {"a": 2, "b": 1, "status": "placed", "offset": [300.0, -PITCH], "qid": "q2"},
        # James saw no overlap on a join the rule trusts: the failure to watch
        "2|3": {"a": 2, "b": 3, "status": "no_overlap", "qid": "q3"},
        "3|4": {"a": 3, "b": 4, "status": "unsure", "qid": "q4"},
    }
    sec = pr.Section(stage, stage, joins, None, {"pairs": pairs})
    assert sec.cal.calibrated and sec.cal.threshold(THIN) > 0.69
    placed, refuted = calibrate.check_answers(sec.cal, sec.joins, sec.pairs)
    by = {(r["a"], r["b"]): r for r in placed}
    assert by[(0, 1)]["source"] == "layout" and by[(0, 1)]["pct"] == 100.0 and by[(0, 1)]["new"]
    assert by[(0, 1)]["peak_agrees"]
    assert by[(2, 1)]["score"] is None and by[(2, 1)]["peak_agrees"] is False
    assert [(r["a"], r["b"], r["new"]) for r in refuted] == [(2, 3, True)]
    pr.status_of(sec)
    out = capsys.readouterr().out
    assert "trust: calibrated" in out and "'no overlap' on joins the rule trusts: 1 2|3" in out
    assert "peak >150 px off his placement: 1" in out


def test_score_placement_matches_the_crosscheck_ncc(tmp_path, monkeypatch):
    from PIL import Image
    from scipy import fft
    level = tmp_path / "Leveled" / "TilePyramid" / "016"
    level.mkdir(parents=True)
    rng = np.random.default_rng(5)
    import scipy.ndimage
    tex = scipy.ndimage.gaussian_filter(rng.random((300, 460)), 1.5)
    tex = 1 + 254 * (tex - tex.min()) / (tex.max() - tex.min())
    Image.fromarray(tex[0:255, 0:255].astype(np.uint8)).save(level / "001.png")
    Image.fromarray(tex[20:275, 200:455].astype(np.uint8)).save(level / "002.png")
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(tmp_path))
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    monkeypatch.delenv("CROSSCHECK_EXTREMA", raising=False)
    import crosscheck_pairs as cp
    monkeypatch.setattr(cp, "IMG", str(level))
    monkeypatch.setattr(cp, "CRUSH", None)
    monkeypatch.setattr(cp, "DS", 16)
    n = fft.next_fast_len(2 * 255)
    monkeypatch.setattr(cp, "_ffts", np.zeros((2, 3, n, n // 2 + 1), np.complex64))
    monkeypatch.setattr(cp, "_slot", {1: 0, 2: 1})
    monkeypatch.setattr(cp, "N", n)
    cp.fill(1)
    cp.fill(2)
    ncc, _ = cp.masked_ncc(1, 2)
    true = np.array([20.0, 200.0]) * 16
    score, frac = calibrate.score_placement(1, 2, true)
    assert score > 0.99 and frac == pytest.approx(235 * 55 / calibrate.TILE_PX)
    for dy, dx in ((20, 200), (18, 205), (-3, 190), (40, 150)):
        s, _ = calibrate.score_placement(1, 2, np.array([dy, dx], dtype=float) * 16)
        expect = float(ncc[dy % n, dx % n])
        assert (s == expect == -math.inf) or s == pytest.approx(expect, abs=2e-3)
    assert calibrate.score_placement(1, 2, np.array([0.0, 4000.0]) * 16)[0] == -math.inf  # no overlap
    # work(): the null column scores a far pair at the near pair's layout shift it was given, a near pair gets nan
    ncc, n_px = cp.masked_ncc(1, 2)
    far, near = (cp.work((1, [2], {2: (20.0, 200.0)}, {2: d}, {1: 1.0, 2: 1.0}, nul))[0]
                 for d, nul in ((9999.0, {2: (18.0, 205.0)}), (100.0, {})))
    names = ["A", "B", "best_ncc", "best_dy", "best_dx", "overlap_frac", "ncc_at_layout", "layout_dy", "layout_dx",
             "stdA", "stdB", "stage_dist", "second_ncc", "null_ncc", "null_frac"]
    far, near = dict(zip(names, far)), dict(zip(names, near))
    assert far["ncc_at_layout"] > 0.99 and (far["best_dy"], far["best_dx"]) == (320, 3200)
    assert far["null_ncc"] == pytest.approx(float(ncc[18, 205])) and far["null_ncc"] < far["best_ncc"]
    assert far["null_frac"] == pytest.approx(float(n_px[18, 205]) / (255 * 255))
    assert far["second_ncc"] < far["best_ncc"]
    assert math.isnan(near["null_ncc"]) and math.isnan(near["null_frac"])
