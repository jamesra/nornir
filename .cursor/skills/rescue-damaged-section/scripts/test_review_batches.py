"""The review batch builders on a translated layout, whose mosaic file holds no tile size, and the signed-in read.

Run: pytest test_review_batches.py"""
import json
import os
import sys
import types

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("RESCUE_SECTION_DIR", os.path.dirname(os.path.abspath(__file__)))  # read at import
os.environ.setdefault("RESCUE_FILTER", "Quantized")
import layout_merge_batch
import pair_rounds
from review_kit import build_questions

DS = 4
TILE = 64            # px of a tile image: 256 full-res px
PITCH = 200.0        # full-res px between tiles, so neighbours overlap
COLS = 8


@pytest.fixture
def section(tmp_path):
    """One row of COLS tiles in a translated mosaic with its level-004 images; returns (mosaic path, image folder)."""
    import nornir_imageregistration as nir
    level = tmp_path / "Quantized" / "TilePyramid" / "004"
    level.mkdir(parents=True)
    mosaic = nir.Mosaic()
    for t in range(COLS):
        Image.fromarray(np.full((TILE, TILE), 100 + t, np.uint8)).save(level / f"{t:03d}.png")
        mosaic.ImageToTransform[f"{t:03d}.png"] = nir.transforms.factory.CreateRigidTransform(
            target_image_shape=(TILE * DS, TILE * DS), source_image_shape=(TILE * DS, TILE * DS), rangle=0,
            warped_offset=np.array([0.0, t * PITCH]))
    path = str(tmp_path / "Translated.mosaic")
    mosaic.SaveToMosaicFile(path)
    return path, str(level)


def test_frame_carries_the_tiles_of_a_translated_mosaic(section, tmp_path):
    mosaic, level = section
    frame = tmp_path / "frame.jpg"
    Image.fromarray(np.zeros((8, 8), np.uint8)).save(frame)
    spec = {"out": str(tmp_path / "batch"), "batch": "b", "volume": "V", "section": 1, "project": "p",
            "tile_image": level + "/{tile:03d}.png", "image_ds": DS, "mosaics": {"new": mosaic},
            "questions": [{"frames": [{"label": "new", "src": str(frame), "ds": 8, "mosaic": name}],
                           "description": "d"} for name in ("new", mosaic)]}
    build_questions.build(spec)
    with open(tmp_path / "batch" / "batch.json", encoding="utf-8") as f:
        for q in json.load(f)["questions"]:
            [fr] = q["payload"]["frames"]
            half = TILE * DS / 2
            assert set(fr["tile_centres"]) == {str(t) for t in range(COLS)}
            assert fr["tile_centres"]["3"] == pytest.approx([half, 3 * PITCH + half], abs=1.0)
            assert fr["tile_boxes"]["3"] == pytest.approx([0, 3 * PITCH, 2 * half, 3 * PITCH + 2 * half], abs=1.0)
    del spec["tile_image"]
    with pytest.raises(SystemExit, match="tile_image"):
        build_questions.build({**spec, "out": str(tmp_path / "other")})


def test_a_fixed_body_lists_a_centre_for_each_tile_it_shows(section, tmp_path, monkeypatch):
    mosaic, level = section
    import nornir_imageregistration.mosaic_tileset as mt
    ts = mt.CreateFromMosaic(mosaic, image_folder=level, image_to_source_space_scale=DS)
    pob = types.SimpleNamespace(render_subset=lambda layout, keep, centre, half, lev: (np.ones((4, 4), np.uint8), centre - half))
    placed = types.SimpleNamespace(tiles_of=lambda layout: ts)
    monkeypatch.setattr(layout_merge_batch, "pob", pob, raising=False)
    monkeypatch.setattr(layout_merge_batch, "pt", placed, raising=False)
    spec = {"out": str(tmp_path / "merge"), "batch": "b", "volume": "V", "section": 1, "project": "p", "layout": mosaic,
            "margin": 10, "regions": [{"name": "r", "description": "d", "pieces": [
                {"name": "body", "tiles": list(range(COLS - 2)), "fixed": True},
                {"name": "end", "tiles": [COLS - 2, COLS - 1]}]}]}
    with open(tmp_path / "spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f)
    layout_merge_batch.build(str(tmp_path / "spec.json"))
    with open(tmp_path / "merge" / "batch.json", encoding="utf-8") as f:
        body, end = json.load(f)["questions"][0]["payload"]["pieces"]
    assert body["tiles"] == [COLS - 3] and end["tiles"] == [COLS - 2, COLS - 1]
    assert all(len(p["tiles"]) == len(p["tile_centres"]) for p in (body, end))
    with open(tmp_path / "merge" / "pieces.json", encoding="utf-8") as f:
        assert json.load(f)["r"]["pieces"]["body"]["tiles"] == list(range(COLS - 2))  # apply still knows them all


def test_answer_history_is_read_through_the_signed_in_client(monkeypatch, tmp_path):
    seen = []
    client = types.ModuleType("review_client")
    client.call = lambda path: seen.append(path) or {"answers": []}
    monkeypatch.setitem(sys.modules, "review_client", client)
    assert pair_rounds.fetch_json("/api/answers?since=0") == {"answers": []} and seen == ["/api/answers?since=0"]
    monkeypatch.setitem(sys.modules, "review_client", None)  # not installed
    monkeypatch.setenv("REVIEW_CLIENT", str(tmp_path / os.sep.join(("no", "client"))))
    with pytest.raises(SystemExit, match="no review_client.py"):
        pair_rounds.fetch_json("/api/answers?since=0")
