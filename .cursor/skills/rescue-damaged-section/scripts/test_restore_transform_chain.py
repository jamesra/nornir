"""restore_transform_chain.py on a synthetic volume damaged the way RC3-v2 1506 was (2026-12-03)."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys

import pytest

from nornir_imageregistration.files import mosaicfile
from nornir_buildmanager import volumemanager as vm

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "restore_transform_chain.py")
SECTION = 1506
PATHS = {"Stage": "Stage.mosaic", "Prune": "Prune_Thr400.0.mosaic", "Translated_Prune": "Translated_Prune_Max0.5.mosaic",
         "Grid": "Grid_Cel128_Mes8_Mes8_Thr0.25_it10_sp4.mosaic"}
TYPES = {"Stage": "Stage", "Prune": "_Thr400.0", "Translated_Prune": "_Max0.5", "Grid": "_Cel128_Mes8_Mes8_Thr0.25_it10_sp4"}


def md5(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def write_mosaic(path: str, tiles: dict[str, tuple[float, float]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mosaicfile.MosaicFile.Write(path, Entries=tiles, ImageSize=(100, 100))


def channel_of(root: str):
    vol = vm.VolumeManager.Load(root)
    return vol.find(f"Block/Section[@Number='{SECTION}']/Channel[@Name='TEM']")


def build(root: str, tiles: dict[str, tuple[float, float]]) -> None:
    """A section whose four-transform chain is linked by checksum, as the pipeline leaves it."""
    volume = vm.VolumeManager.Load(root, Create=True)
    _, block = volume.UpdateOrAddChildByAttrib(vm.BlockNode.Create("TEM"), "Name")
    _, section = block.UpdateOrAddChildByAttrib(vm.SectionNode.Create(SECTION), "Number")
    _, channel = section.UpdateOrAddChildByAttrib(vm.ChannelNode.Create("TEM"), "Name")
    previous = None
    for i, name in enumerate(PATHS):
        _, node = channel.UpdateOrAddChildByAttrib(vm.TransformNode.Create(name, TYPES[name], Path=PATHS[name]), "Path")
        # Each stage moves the tiles a little, so every file and checksum differs.
        write_mosaic(node.FullPath, {t: (x + i, y + 2 * i) for t, (x, y) in tiles.items()})
        node.ResetChecksum()
        if previous is not None:
            node.SetTransform(previous)
        previous = node
    vm.VolumeManager.Save(volume)


def damage(root: str, tiles: dict[str, tuple[float, float]]) -> None:
    """What the 1.7.22 re-import did: Stage and Prune rewritten with new checksums, Grid node and file deleted."""
    channel = channel_of(root)
    stage = channel.GetChildByAttrib("Transform", "Name", "Stage")
    write_mosaic(stage.FullPath, {t: (x + 0.5, y) for t, (x, y) in tiles.items()})
    stage.ResetChecksum()
    prune = channel.GetChildByAttrib("Transform", "Name", "Prune")
    write_mosaic(prune.FullPath, {t: (x + 0.25, y) for t, (x, y) in tiles.items()})
    prune.SetTransform(stage)
    prune.ResetChecksum()
    channel.GetChildByAttrib("Transform", "Name", "Grid").Clean("test: Validate cleaned Grid")
    channel.Save()


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=300, check=False)


@pytest.fixture
def damaged(tmp_path):
    """(volume root, backup dir, tiles) after a build, a backup and the damage."""
    root = str(tmp_path / "vol")
    backup = str(tmp_path / "backup")
    tiles = {f"{i:03d}.png": (100.0 * (i % 3), 100.0 * (i // 3)) for i in range(6)}
    build(root, tiles)
    channel_dir = channel_of(root).FullPath
    os.makedirs(backup)
    for path in list(PATHS.values()) + ["VolumeData.xml"]:
        shutil.copyfile(os.path.join(channel_dir, path), os.path.join(backup, path))
    damage(root, tiles)
    return root, backup, tiles, channel_dir


def test_dry_run_writes_nothing(damaged) -> None:
    root, backup, _, channel_dir = damaged
    before = {p: md5(os.path.join(channel_dir, p)) for p in ("VolumeData.xml", PATHS["Stage"], PATHS["Prune"])}
    result = run(root, str(SECTION), backup, "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "dry run: nothing written" in result.stdout
    assert {p: md5(os.path.join(channel_dir, p)) for p in before} == before
    assert not os.path.exists(os.path.join(channel_dir, PATHS["Grid"]))


def test_restore_relinks_and_locks_the_chain(damaged) -> None:
    root, backup, _, channel_dir = damaged
    result = run(root, str(SECTION), backup)
    assert result.returncode == 0, result.stdout + result.stderr
    channel = channel_of(root)
    nodes = {name: channel.GetChildByAttrib("Transform", "Name", name) for name in PATHS}
    for name, node in nodes.items():
        assert md5(node.FullPath) == md5(os.path.join(backup, PATHS[name]))
        assert node.Locked
        valid, reason = node.IsValid()
        assert valid, reason
    for name, input_name in (("Prune", "Stage"), ("Translated_Prune", "Prune"), ("Grid", "Translated_Prune")):
        assert nodes[name].IsInputTransformMatched(nodes[input_name])
    # Unlocked, the chain is still valid on its own checksums: nothing was papered over by the lock.
    for node in nodes.values():
        node.Locked = False
        node._validity_checked = None
        valid, reason = node.IsValid()
        assert valid, f"{node.Name}: {reason}"


def test_refuses_when_grid_places_a_tile_the_import_dropped(damaged) -> None:
    root, backup, tiles, channel_dir = damaged
    stage_path = os.path.join(channel_dir, PATHS["Stage"])
    write_mosaic(stage_path, {t: p for t, p in tiles.items() if t != "005.png"})
    before = md5(os.path.join(channel_dir, "VolumeData.xml"))
    result = run(root, str(SECTION), backup)
    assert result.returncode == 2
    assert "005.png" in result.stdout
    assert md5(os.path.join(channel_dir, "VolumeData.xml")) == before


def test_refuses_a_copy_that_is_not_the_old_file(damaged) -> None:
    root, backup, tiles, _ = damaged
    write_mosaic(os.path.join(backup, PATHS["Prune"]), {t: (x + 9, y) for t, (x, y) in tiles.items()})
    result = run(root, str(SECTION), backup, "--dry-run")
    assert result.returncode == 2
    assert "Prune copy checksum" in result.stdout
