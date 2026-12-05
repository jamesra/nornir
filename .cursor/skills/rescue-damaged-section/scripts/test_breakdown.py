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


# ---- seams: James's "where to cut" answers (approve_images cut / needs work, 2026-12-03, q000702) ----------------
@pytest.fixture
def grid(tmp_path):
    """Tiles in a 2x3 grid, pitch 1000 (centres [y, x]): 1 2 3 over 4 5 6; joins along rows and columns plus the
    long 1-3 join; one fragment f001."""
    tsv = write_tsv(tmp_path / "g.tsv", [(1, 2, 0.8), (2, 3, 0.8), (4, 5, 0.8), (5, 6, 0.8),
                                         (1, 4, 0.8), (2, 5, 0.8), (3, 6, 0.8), (1, 3, 0.8)])
    state = str(tmp_path / "fragments.json")
    breakdown.split(tsv, state, [])
    centres = {"1": [500, 500], "2": [500, 1500], "3": [500, 2500], "4": [1500, 500], "5": [1500, 1500], "6": [1500, 2500]}
    return tmp_path, tsv, state, centres


def answer(tmp_path, centres, data) -> str:
    """A question as GET /api/questions/<id> returns it, with its latest answer."""
    doc = {"id": "q000999", "payload": {"frames": [{"label": "v9", "image": "f0", "ds": 8, "tile_centres": centres}]},
           "latest": {"answer": "cut", "data": data}}
    p = tmp_path / "answer.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return str(p)


def test_mark_cuts_the_join_of_its_two_nearest_tiles(grid):
    tmp_path, tsv, _, centres = grid
    with open(answer(tmp_path, centres, {"marks": [{"point": [1450, 1950], "frame": "v9"}]}), encoding="utf-8") as f:
        cuts, warn = breakdown.answer_cuts(json.load(f), breakdown.read_joins(tsv))
    assert list(cuts) == [(5, 6)] and not warn


def test_line_cuts_every_join_it_crosses(grid):
    tmp_path, tsv, state, centres = grid
    # a vertical line between columns 2 and 3 crosses 2-3, 5-6 and the long 1-3 join: tile 3 and 6 come off
    done = breakdown.seams(tsv, state, answer(tmp_path, centres, {
        "lines": [{"points": [[0, 2000], [1000, 2050], [2000, 2000]], "frame": "v9"}]}))
    assert sorted(done["f001"]) == ["1-3", "2-3", "5-6"]
    assert sorted(open_fragments(state).values()) == [[1, 2, 4, 5], [3, 6]]


def test_line_crossing_no_join_cuts_nothing(grid, capsys):
    tmp_path, tsv, state, centres = grid
    assert breakdown.seams(tsv, state, answer(tmp_path, centres, {
        "lines": [{"points": [[0, 3000], [2000, 3000]], "frame": "v9"}]})) == {}
    assert "crosses no join; nothing cut" in capsys.readouterr().out
    assert sorted(open_fragments(state).values()) == [[1, 2, 3, 4, 5, 6]]


def test_page_cuts_used_directly_and_join_targets(grid):
    tmp_path, tsv, state, _ = grid
    done = breakdown.seams(tsv, state, answer(tmp_path, {}, {
        "cuts": [{"tiles": [1, 4], "point": [1000, 500], "frame": "v9"}, {"tiles": [2, 5], "point": [1000, 1500], "frame": "v9"},
                 {"tiles": [3, 6], "point": [1000, 2500], "frame": "v9"}]}))
    assert sorted(done["f001"]) == ["1-4", "2-5", "3-6"]
    assert sorted(open_fragments(state).values()) == [[1, 2, 3], [4, 5, 6]]


def test_split_join_target_syntax(grid):
    _, tsv, state, _ = grid
    breakdown.split(tsv, state, ["f001:1-2,1-4"])   # 1 still joins 3 by the long join
    assert sorted(open_fragments(state).values(), key=len) == [[1, 2, 3, 4, 5, 6]]
    breakdown.split(tsv, state, ["f001:1-2,1-4,1-3"])
    assert sorted(open_fragments(state).values(), key=len) == [[1], [2, 3, 4, 5, 6]]


def test_mark_without_tile_centres_refused(grid):
    tmp_path, tsv, state, _ = grid
    with pytest.raises(SystemExit, match="no tile_centres"):
        breakdown.seams(tsv, state, answer(tmp_path, {}, {"marks": [{"point": [1, 1], "frame": "v9"}]}))


# ---- a fragment's links are its neighbours, not only its trusted joins (RC3 p001, 2026-12-03) ----------------------
PITCH = 3600.0  # capture pitch; tiles are breakdown.TILE_PX (4080) wide, so neighbours overlap by ~12%


@pytest.fixture(autouse=True)
def no_section_dir(monkeypatch):
    """No Stage mosaic from the environment: the tests' links come from the TSV's layout alone."""
    monkeypatch.delenv("RESCUE_SECTION_DIR", raising=False)


@pytest.fixture
def seeded(tmp_path):
    """A 10x10 grid (tile r*10+c at [r, c] * PITCH) whose crosscheck joins are all weak (none trusted), with every
    pair within two pitches (diagonals and non-overlapping pairs included), and a fragments.json written by another
    script: one fragment p001 of all 100 tiles, no "next", no "status"."""
    rows = ["\t".join(COLUMNS)]
    for a in range(100):
        for b in range(a + 1, 100):
            dr, dc = b // 10 - a // 10, b % 10 - a % 10
            if abs(dr) <= 2 and abs(dc) <= 2:
                rows.append(f"{a}\t{b}\t0.2\t0\t0\t0.1\t0.2\t{dr * PITCH}\t{dc * PITCH}\t10\t10")
    tsv = tmp_path / "seed.tsv"
    tsv.write_text("\n".join(rows) + "\n", encoding="ascii")
    state = tmp_path / "pairs" / "fragments_seed.json"
    state.parent.mkdir()
    state.write_text(json.dumps({"fragments": {"p001": {"tiles": list(range(100))}}, "marks": []}), encoding="utf-8")
    return str(tsv), str(state)


def test_seeded_fragment_stays_one_after_scattered_joins(seeded, capsys):
    tsv, state = seeded
    breakdown.split(tsv, state, ["p001:0-1,44-54,88-89"])
    out = capsys.readouterr().out
    assert "stays one fragment" in out and "ManualOffsets" in out
    assert open_fragments(state) == {"p001": list(range(100))}


def test_seeded_fragment_splits_along_a_full_line_of_joins(seeded):
    tsv, state = seeded
    line = ",".join(f"{r * 10 + 4}-{r * 10 + 5}" for r in range(10))  # every join across columns 4 | 5
    breakdown.split(tsv, state, [f"p001:{line}"])
    parts = sorted(open_fragments(state).values())
    assert parts == [[r * 10 + c for r in range(10) for c in range(5)], [r * 10 + c for r in range(10) for c in range(5, 10)]]


def test_fragments_json_without_next(seeded):
    tsv, state = seeded
    breakdown.split(tsv, state, ["p001:0"])  # a marked tile comes off alone; its neighbours keep the rest whole
    frags = open_fragments(state)
    assert sorted(frags.values(), key=len) == [[0], list(range(1, 100))]
    with open(state, encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["next"] == 4 and set(frags) == {"f002", "f003"} and saved["fragments"]["p001"]["status"] != "open"


def test_placed_joins_the_layout_honours_link_tiles(tmp_path, monkeypatch, capsys):
    """RC3-v2 1619 (2026-12-05): 72 of James's 161 placed joins inside the seed's body failed the NCC rule, and the
    first split scattered the body over 18 fragments. A placed ManualOffsets row the layout honours (within 150 px) is
    a link; one it doesn't, or whose pair the TSV lacks, is listed and stays untrusted; nan rows are never links."""
    rows = ["\t".join(COLUMNS)] + [f"{a}\t{a + 1}\t0.2\t0\t3000\t0.1\t0.2\t0\t3000\t10\t10" for a in range(1, 5)]
    tsv = tmp_path / "x.tsv"
    tsv.write_text("\n".join(rows) + "\n", encoding="ascii")
    section = tmp_path / "TEM"
    section.mkdir()
    (section / breakdown.OFFSETS_CSV).write_text(
        "A B Y X Comment\n"
        "1 2 0 3000 James q000001\n"
        "3 2 0 -3100 James q000002\n"   # reversed pair: B's origin in A's frame, 100 px off the layout
        "3 4 0 3400 James q000003\n"    # 400 px off: the layout does not honour it
        "4 5 nan nan cut by James q000004\n"
        "6 7 0 3000 James q000005\n", encoding="ascii")
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(section))
    state = str(tmp_path / "fragments.json")
    breakdown.split(str(tsv), state, [])
    out = capsys.readouterr().out
    assert sorted(open_fragments(state).values()) == [[1, 2, 3], [4], [5]]
    assert "2 placed joins the layout honours are links, 2 it does not honour" in out
    assert "3-4: layout 400 px from the row (James q000003)" in out and "6-7: not in the crosscheck TSV" in out
