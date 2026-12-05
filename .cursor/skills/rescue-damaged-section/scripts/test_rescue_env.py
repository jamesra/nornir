"""Rescue scripts stop loudly, naming the variable, when RESCUE_FILTER or RESCUE_SECTION_DIR is unset; the QuantMean
filter (prepass_quantmean.py) and the downsample the correlation scripts read it at."""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rescue_images


def run_script(name: str, args: list[str], tmp_path, unset: tuple[str, ...]) -> subprocess.CompletedProcess:
    """Run a script from this folder with the given variables removed, stdout and stderr captured."""
    env = {k: v for k, v in os.environ.items() if k not in unset}
    return subprocess.run([sys.executable, os.path.join(HERE, name), *args], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=300, check=False)


def test_install_rescue_without_filter_fails_before_loading_the_volume(tmp_path) -> None:
    """RC2 850 (2026-12-03): without RESCUE_FILTER the first install 'stopped quietly'. It now exits 2 with the
    variable named on both streams (stdout is captured here, as in a log) before it reads the volume."""
    result = run_script("install_rescue.py", [str(tmp_path / "no_volume"), "850", "t.mosaic", "g.mosaic",
                                              "--dry-run"], tmp_path, ("RESCUE_FILTER",))
    assert result.returncode == 2
    assert "RESCUE_FILTER is not set" in result.stdout
    assert "RESCUE_FILTER is not set" in result.stderr
    assert "VolumeData" not in result.stdout + result.stderr  # stopped before VolumeManager.Load


def test_section_dir_script_names_the_variable(tmp_path) -> None:
    """A script that reads RESCUE_SECTION_DIR at import says which variable is missing instead of a KeyError."""
    result = run_script("tile_overlap_stats.py", [], tmp_path, ("RESCUE_SECTION_DIR",))
    assert result.returncode == 2
    assert "RESCUE_SECTION_DIR is not set" in result.stderr
    assert "KeyError" not in result.stderr


@pytest.mark.parametrize("value", [None, ""])
def test_require_env_exits_on_unset_or_empty(monkeypatch, capsys, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("RESCUE_FILTER", raising=False)
    else:
        monkeypatch.setenv("RESCUE_FILTER", value)
    with pytest.raises(SystemExit) as stop:
        rescue_images.filter_name()
    assert stop.value.code == 2
    assert "RESCUE_FILTER is not set" in capsys.readouterr().err


def test_require_env_returns_the_value(monkeypatch) -> None:
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    monkeypatch.setenv("RESCUE_SECTION_DIR", "X:/copy/TEM/0850/TEM")
    assert rescue_images.filter_name() == "Leveled"
    assert rescue_images.section_dir() == "X:/copy/TEM/0850/TEM"


def test_pair_rounds_needs_the_filter_when_the_section_is_set(monkeypatch) -> None:
    """RESCUE_SECTION_DIR without RESCUE_FILTER used to fall back to the questions' tiles without a word."""
    import pair_rounds
    monkeypatch.setenv("RESCUE_SECTION_DIR", "X:/copy/TEM/0850/TEM")
    monkeypatch.delenv("RESCUE_FILTER", raising=False)
    with pytest.raises(SystemExit):
        pair_rounds.PairImages.find_pattern({"tile_image": ""})


def crushed_section(tmp_path, codes: np.ndarray, bits: int = 8) -> str:
    """A channel folder whose Quantized level 001 holds one crushed tile (000.png) of codes."""
    from nornir_imageregistration import noise_crush
    level = tmp_path / "Quantized" / "TilePyramid" / "001"
    level.mkdir(parents=True)
    params = noise_crush.CrushParams(k=2.5, step=514, sigma=205.5, offset=0, bits=bits, source_dtype="uint16")
    noise_crush.save_crushed_png(str(level / "000.png"), codes, params)
    return str(tmp_path)


def test_prepass_quantmean_writes_block_means_that_read_back_unclipped(tmp_path, monkeypatch) -> None:
    """RC3-v2's QuantMean (2026-12-02): uint16 1 + 256 * the mean of 4x4 (16x16) blocks of level-001 codes, 0 for
    padding. The repo prepass is bit-identical to RC3's on 1506 tiles 013 and 450 (2026-12-05); its tiles read back as
    stored (PIL's convert('L') clipped them to 255) and make the correlation scripts score at ds4."""
    from PIL import Image

    import prepass_quantmean as pq
    codes = np.random.default_rng(2).integers(0, 200, (64, 80)).astype(np.uint8)
    section = crushed_section(tmp_path, codes)
    monkeypatch.setenv("RESCUE_SECTION_DIR", section)
    monkeypatch.setenv("RESCUE_FILTER", "Quantized")
    monkeypatch.setattr(sys, "argv", ["prepass_quantmean.py"])
    rescue_images.crush.cache_clear()
    pq.main()
    for f in (4, 16):
        path = os.path.join(section, "QuantMean", "TilePyramid", f"{f:03d}", "000.png")
        with Image.open(path) as im:
            stored = np.asarray(im)
            assert im.mode.startswith("I") and rescue_images.quantmean_params(im) == {"scale": 256, "max_code": 255,
                                                                                    "downsample": f}
        means = codes.reshape(64 // f, f, 80 // f, f).mean(axis=(1, 3))
        np.testing.assert_array_equal(stored, np.rint(1 + 256 * means).astype(np.uint16))
        grey = rescue_images.read_tile(path, None)
        np.testing.assert_array_equal(grey, stored.astype(np.float32))
        assert grey.max() > 255 and rescue_images.valid_mask(grey, None).all()
        shown = rescue_images.display_u8(grey, None, None)
        assert shown.min() == 0 and shown.max() == 255  # stretched for people, not saturated
    monkeypatch.setenv("RESCUE_FILTER", "QuantMean")
    rescue_images.score_ds.cache_clear()
    rescue_images.crush.cache_clear()  # both are cached per folder; a process reads one filter
    assert rescue_images.score_ds(section) == 4 and rescue_images.crush(section) is None
    monkeypatch.setenv("RESCUE_FILTER", "Quantized")
    rescue_images.score_ds.cache_clear()
    assert rescue_images.score_ds(section) == 16  # no ds4 QuantMean tiles under Quantized
    rescue_images.score_ds.cache_clear()
    rescue_images.crush.cache_clear()


def test_quantmean_scale_keeps_the_largest_code_in_uint16() -> None:
    import prepass_quantmean as pq
    assert pq.quantmean_scale(255) == 256 and pq.quantmean_scale(1023) == 64  # RC3: 64 by hand for 10-bit sections
    assert all(1 + pq.quantmean_scale(m) * m <= 65535 < 1 + 2 * pq.quantmean_scale(m) * m for m in (255, 511, 1023))


def test_legacy_quantmean_tiles_without_the_chunk_read_as_stored(tmp_path) -> None:
    """RC3's QuantMean tiles from before the chunk: 16-bit, no nornir_crush chunk; 0 is padding."""
    from PIL import Image
    raw = np.array([[0, 1, 1 + 256 * 100, 1 + 256 * 255]], dtype=np.uint16)
    path = str(tmp_path / "000.png")
    Image.fromarray(raw).save(path)
    grey = rescue_images.read_tile(path, None)
    np.testing.assert_array_equal(grey, raw.astype(np.float32))
    assert rescue_images.valid_mask(grey, None).tolist() == [[False, True, True, True]]
    with Image.open(path) as im:
        assert rescue_images.quantmean_params(im) == rescue_images.LEGACY_QUANTMEAN


def test_crosscheck_scores_the_layout_tiles_and_names_james_removals(tmp_path, monkeypatch) -> None:
    """RC3-v2 1506 Translated_r03 (2026-12-05) lacks 35 Stage tiles, 13 of them removed by James. The crosscheck scores
    the tiles the layout holds and splits the rest into removed (a pair_rounds answers file whose config names this
    Stage mosaic) and other; a config for another section's Stage is ignored."""
    import json
    section = tmp_path / "TEM" / "1506" / "TEM"
    section.mkdir(parents=True)
    (section / "Stage.mosaic").write_text("", encoding="ascii")
    (tmp_path / "Other.mosaic").write_text("", encoding="ascii")
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(section))
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    import crosscheck_pairs as cp
    pairs = tmp_path / "pairs"
    pairs.mkdir()
    (pairs / "answers.json").write_text(json.dumps({"pairs": {}, "removed": [3, 7]}), encoding="utf-8")
    (pairs / "answers_other.json").write_text(json.dumps({"removed": [5]}), encoding="utf-8")
    (tmp_path / "cfg_r03.json").write_text(json.dumps({"stage": str(section / "Stage.mosaic"),
                                                       "answers": str(pairs / "answers.json")}), encoding="utf-8")
    (pairs / "cfg_other.json").write_text(json.dumps({"stage": str(tmp_path / "Other.mosaic"),
                                                      "answers": str(pairs / "answers_other.json")}), encoding="utf-8")
    removed = cp.removed_in_answers(str(tmp_path), str(section / "Stage.mosaic"))
    assert removed == {3, 7}
    assert cp.restrict_to_layout(set(range(10)), {0, 1, 2, 4, 6, 8, 9, 11}, removed) == ([0, 1, 2, 4, 6, 8, 9], [3, 7],
                                                                                         [5])
    assert cp.removed_in_answers(str(tmp_path / "pairs" / "none"), str(section / "Stage.mosaic")) == set()
