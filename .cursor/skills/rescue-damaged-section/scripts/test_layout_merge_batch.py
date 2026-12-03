"""layout_merge_batch.py: a layout_merge question is only for a few multi-tile pieces (James, 2026-12-03)."""
from __future__ import annotations

import os
import sys
import tempfile
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# the script reads these at import; nothing here touches a section folder
os.environ.setdefault("RESCUE_SECTION_DIR", tempfile.gettempdir())
os.environ.setdefault("RESCUE_FILTER", "Leveled")
import layout_merge_batch as lmb


def tiles_in_rows(rows: int, cols: int, size: float = 1000.0, pitch: float = 900.0) -> dict:
    """Fake tiles of a rows x cols layout with 10% overlap; tile id = row * cols + column."""
    box = lambda r, c: SimpleNamespace(MinY=r * pitch, MinX=c * pitch, MaxY=r * pitch + size, MaxX=c * pitch + size)
    return {r * cols + c: SimpleNamespace(TargetSpaceBoundingBox=box(r, c)) for r in range(rows) for c in range(cols)}


def region(pieces: list[dict]) -> dict:
    return {"name": "r1", "pieces": pieces}


def test_a_few_multi_tile_pieces_are_allowed():
    ts = tiles_in_rows(2, 6)
    reg = region([{"name": "body", "tiles": [0, 1, 6, 7], "fixed": True},
                  {"name": "p1", "tiles": [2, 3, 8, 9]}, {"name": "p2", "tiles": [4, 5, 10, 11]}])
    pieces = lmb.split_parts(ts, reg, 3000)
    lmb.check_small("r1", pieces)
    assert len(pieces) == 3


def test_more_than_eight_movable_pieces_go_to_pair_rounds():
    pieces = [{"name": "body", "tiles": [0, 20], "fixed": True}] + \
             [{"name": f"p{c}", "tiles": [c * 2, c * 2 + 1]} for c in range(1, 10)]  # 9 two-tile pieces
    with pytest.raises(SystemExit, match="9 movable pieces.*pair_rounds.py"):
        lmb.check_small("r1", pieces)
    lmb.check_small("r1", pieces[:lmb.MAX_MOVABLE_PIECES + 1])  # body + 8 is fine


def test_a_single_tile_movable_piece_is_refused():
    ts = tiles_in_rows(2, 6)
    reg = region([{"name": "body", "tiles": [0, 1, 6, 7], "fixed": True}, {"name": "p1", "tiles": [3]}])
    with pytest.raises(SystemExit, match=r"single-tile movable pieces \['p1'\].*pair_rounds.py"):
        lmb.check_small("r1", lmb.split_parts(ts, reg, 3000))


def test_a_disconnected_single_tile_part_is_refused_too():
    # p1's tile 5 does not overlap 2/3 in the layout, so it becomes its own movable piece p1_2
    ts = tiles_in_rows(1, 6)
    reg = region([{"name": "body", "tiles": [0], "fixed": True}, {"name": "p1", "tiles": [2, 3, 5]}])
    pieces = lmb.split_parts(ts, reg, 3000)
    assert [p["name"] for p in pieces] == ["body", "p1", "p1_2"]
    with pytest.raises(SystemExit, match=r"\['p1_2'\]"):
        lmb.check_small("r1", pieces)


def test_the_schema_limit_is_unchanged():
    assert lmb.MAX_PIECES == 400
