"""replace_tiles.py solve on a small section whose pitch is not RC2's: the hard check scores the images itself, and the
pitch comes from the crosscheck rows.

Run: pytest test_replace_tiles.py"""
import csv
import importlib
import sys

import numpy as np
import pytest
import scipy.ndimage
from PIL import Image

import breakdown
import calibrate
import rescue_images

DS = rescue_images.DEFAULT_DS
TILE = 64            # ds16 px of a synthetic tile: overlaps of 64 x 20 px pass min_overlap_px once it is scaled below
STEP = 44            # ds16 px between tiles: pitch 704 px, nothing like RC2's 3590
SIDE = 4
PITCH = float(STEP * DS)
MOVED = 5            # an interior tile the layout puts in the wrong place
WRONG = np.array([12.0, 0.0]) * DS  # full-res px: more than REFINE_RANGE, less than a third of a pitch


@pytest.fixture
def section(tmp_path, monkeypatch):
    """A 4 x 4 section cut from one texture, tile MOVED misplaced by WRONG; returns (true origins, layout origins)."""
    import nornir_imageregistration as nir
    level = tmp_path / "Leveled" / "TilePyramid" / "016"
    level.mkdir(parents=True)
    size = STEP * (SIDE - 1) + TILE
    tex = scipy.ndimage.gaussian_filter(np.random.default_rng(5).random((size, size)), 1.5)
    tex = 1 + 254 * (tex - tex.min()) / (tex.max() - tex.min())
    true = {r * SIDE + c: np.array([r, c]) * PITCH for r in range(SIDE) for c in range(SIDE)}
    layout = {t: p + (WRONG if t == MOVED else 0.0) for t, p in true.items()}
    mosaic = nir.Mosaic()
    for t, p in true.items():
        y, x = (p / DS).astype(int)
        Image.fromarray(tex[y:y + TILE, x:x + TILE].astype(np.uint8)).save(level / f"{t:03d}.png")
        mosaic.ImageToTransform[f"{t:03d}.png"] = nir.transforms.factory.CreateRigidTransform(
            target_image_shape=(TILE * DS, TILE * DS), source_image_shape=(TILE * DS, TILE * DS), rangle=0,
            warped_offset=layout[t])
    mosaic.SaveToMosaicFile(str(tmp_path / "in.mosaic"))
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(tmp_path))
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    monkeypatch.setenv("CROSSCHECK_EXTREMA", "0")
    monkeypatch.setattr(rescue_images, "min_overlap_px", lambda ds: 300.0)  # the tiles are 1/16 of a real one's area
    for name in ("crosscheck_pairs", "replace_tiles"):  # they read the section folder when imported
        monkeypatch.delitem(sys.modules, name, raising=False)
    return true, layout


def write_tsv(path, true: dict, layout: dict, peak_shift: np.ndarray) -> None:
    """Crosscheck rows: every tile's peak at its true place, moved by peak_shift for joins with MOVED."""
    with open(path, "w", newline="", encoding="ascii") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["A", "B", "best_ncc", "best_dy", "best_dx", "ncc_at_layout", "layout_dy", "layout_dx", "stage_dist"])
        for a in true:
            for b in true:
                if a < b and np.linalg.norm(true[b] - true[a]) <= 1.01 * PITCH:
                    shift = peak_shift * ((b == MOVED) - (a == MOVED))
                    w.writerow([a, b, 0.95, *(true[b] - true[a] + shift), 0.1 if MOVED in (a, b) else 0.95,
                                *(layout[b] - layout[a]), np.linalg.norm(true[b] - true[a])])


def solved(tmp_path, true, layout, peak_shift) -> dict[int, np.ndarray]:
    """Origins after solve."""
    rt = importlib.import_module("replace_tiles")
    write_tsv(tmp_path / "pairs.tsv", true, layout, peak_shift)
    rt.solve("in.mosaic", str(tmp_path / "pairs.tsv"), "out.mosaic", 0.6, 60.0, set())
    return rt.positions(rt.load("out.mosaic"))


def test_solve_keeps_a_right_move_on_a_small_pitch(section, tmp_path):
    true, layout = section
    rt = importlib.import_module("replace_tiles")
    rt.FAR_MOVE_PITCHES = 0.5  # the synthetic pitch is so small that REFINE_RANGE nearly fills a quarter of it
    after = solved(tmp_path, true, layout, np.zeros(2))
    for t in true:
        np.testing.assert_allclose(after[t], true[t], atol=1.0)


def test_solve_undoes_a_move_the_images_refute(section, tmp_path, capsys):
    true, layout = section
    rt = importlib.import_module("replace_tiles")
    rt.FAR_MOVE_PITCHES = 0.5
    after = solved(tmp_path, true, layout, np.array([-10.0, 0.0]) * DS)
    np.testing.assert_allclose(after[MOVED], layout[MOVED], atol=1.0)
    assert f"tile {MOVED}: move undone" in capsys.readouterr().out


def test_section_pitch_is_measured(section, tmp_path):
    true, layout = section
    write_tsv(tmp_path / "pairs.tsv", true, layout, np.zeros(2))
    rows = breakdown.read_joins(str(tmp_path / "pairs.tsv"))
    assert calibrate.section_pitch(rows) == pytest.approx(PITCH)
    for r in rows:  # a TSV older than the column: the layout's own pitch
        del r["stage_dist"]
    assert calibrate.section_pitch(rows) == pytest.approx(PITCH, rel=0.05)
    assert rescue_images.position_pitch(true) == pytest.approx(PITCH)


def test_masked_ncc_images_peaks_at_the_true_offset(section):
    cc = importlib.import_module("crosscheck_pairs")
    a, ma, _ = cc.masked_tile(0)
    b, mb, _ = cc.masked_tile(1)
    ncc, _ = cc.masked_ncc_images(a, ma, b, mb)
    assert np.unravel_index(int(np.argmax(ncc)), ncc.shape) == (0, STEP) and ncc.max() > 0.98


def test_rotation_study_scores_an_unrotated_tile(section, monkeypatch):
    monkeypatch.delitem(sys.modules, "rotation_study", raising=False)
    rs = importlib.import_module("rotation_study")
    assert rs.rotated_best_ncc(1, 0, 0.0) > 0.98


def test_plus_adds_missing_prune_tiles_and_drops_tiles_prune_lacks(section, tmp_path, capsys):
    """'plus' moves each added tile by the nearby tiles' (layout - stage) offset and drops what the Prune mosaic lacks."""
    import nornir_imageregistration as nir
    true, _ = section
    stage_shift = np.array([300.0, -200.0])  # Stage sits away from the layout by a constant, as after a Translate
    missing = {6, 9}                           # interior tiles the base layout lacks
    extra = 99                                 # a base tile the new Prune mosaic dropped

    def rigid(offset: np.ndarray):
        return nir.transforms.factory.CreateRigidTransform(
            target_image_shape=(TILE * DS, TILE * DS), source_image_shape=(TILE * DS, TILE * DS), rangle=0,
            warped_offset=offset)

    base, prune = nir.Mosaic(), nir.Mosaic()
    for t, p in true.items():
        prune.ImageToTransform[f"{t:03d}.png"] = rigid(p + stage_shift)
        if t not in missing:
            base.ImageToTransform[f"{t:03d}.png"] = rigid(p)
    base.ImageToTransform[f"{extra:03d}.png"] = rigid(np.array([0.0, 5 * PITCH]))
    base.SaveToMosaicFile(str(tmp_path / "base.mosaic"))
    prune.SaveToMosaicFile(str(tmp_path / "prune.mosaic"))

    rt = importlib.import_module("replace_tiles")
    rt.plus("base.mosaic", "prune.mosaic", "plus.mosaic")

    after = rt.positions(rt.load("plus.mosaic"))
    assert set(after) == set(true)
    for t in true:
        np.testing.assert_allclose(after[t], true[t], atol=1e-6)
    assert (tmp_path / "added_tiles.txt").read_text() == " ".join(str(t) for t in sorted(missing))
    assert f"removed tile {extra} (not in the Prune mosaic)" in capsys.readouterr().out


def test_summary_uses_the_measured_pitch(section, tmp_path, capsys):
    true, layout = section
    write_tsv(tmp_path / "pairs.tsv", true, layout, np.zeros(2))
    importlib.import_module("crosscheck_summary").summarise(str(tmp_path / "pairs.tsv"))
    assert f"{2 * SIDE * (SIDE - 1)} neighbour pairs" in capsys.readouterr().out
