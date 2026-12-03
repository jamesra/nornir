"""breakdown.py split: halving a "not aligned" fragment, and cutting only at the tiles James marked."""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown  # the script folder is not a package

COLUMNS = ["A", "B", "best_ncc", "best_dy", "best_dx", "overlap_frac", "ncc_at_layout", "layout_dy", "layout_dx",
           "stdA", "stdB"]


def write_tsv(path, pairs: list[tuple[int, int, float]]) -> str:
    """A crosscheck TSV whose joins are all trusted, scored *ncc* at the layout."""
    rows = ["\t".join(COLUMNS)] + [f"{a}\t{b}\t0.9\t0\t3000\t0.1\t{ncc}\t0\t3000\t10\t10" for a, b, ncc in pairs]
    path.write_text("\n".join(rows) + "\n", encoding="ascii")
    return str(path)


@pytest.fixture
def chain(tmp_path):
    """Tiles 1-2-3-4-5-6 in a row, plus 3-7: one fragment f001 after the first split."""
    tsv = write_tsv(tmp_path / "x.tsv", [(1, 2, 0.8), (2, 3, 0.7), (3, 4, 0.9), (4, 5, 0.6), (5, 6, 0.8), (3, 7, 0.9)])
    state = str(tmp_path / "fragments.json")
    breakdown.split(tsv, state, [])
    return tsv, state


def open_fragments(state: str) -> dict[str, list[int]]:
    with open(state, encoding="utf-8") as f:
        frags = json.load(f)["fragments"]
    return {k: v["tiles"] for k, v in frags.items() if v["status"] == "open"}


def test_marked_tiles_cut_only_their_joins(chain):
    tsv, state = chain
    breakdown.split(tsv, state, ["f001:5"])
    assert sorted(open_fragments(state).values()) == [[1, 2, 3, 4, 7], [5], [6]]


def test_marked_seam_pair_leaves_the_rest_whole(chain):
    tsv, state = chain
    breakdown.split(tsv, state, ["f001:1,2"])
    assert sorted(open_fragments(state).values(), key=len) == [[1], [2], [3, 4, 5, 6, 7]]


def test_tiles_outside_the_fragment_refused(chain):
    tsv, state = chain
    with pytest.raises(SystemExit, match="does not hold tiles"):
        breakdown.split(tsv, state, ["f001:99"])


def test_without_tiles_it_still_halves(chain):
    tsv, state = chain
    breakdown.split(tsv, state, ["f001"])
    assert max(len(t) for t in open_fragments(state).values()) <= 3
