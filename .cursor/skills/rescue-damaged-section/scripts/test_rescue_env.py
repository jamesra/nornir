"""Rescue scripts stop loudly, naming the variable, when RESCUE_FILTER or RESCUE_SECTION_DIR is unset."""
from __future__ import annotations

import os
import subprocess
import sys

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
