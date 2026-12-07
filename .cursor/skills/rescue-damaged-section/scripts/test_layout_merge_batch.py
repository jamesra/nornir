"""layout_merge_batch.py: a layout_merge question is only for a few multi-tile pieces (James, 2026-12-03); apply
turns an answer into ManualOffsets rows (RC3-v2 1619 q000875 as the fixture)."""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from types import SimpleNamespace

import numpy as np
import pytest
from nornir_imageregistration.settings import LoadMosaicOffsets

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


# --- apply: RC3-v2 1619, region s1619_f004, James's q000875 (2026-12-06) ---------------------------------------------
# pieces.json and the answer as the build session recorded them (rc3-apply: pieces_1619_merge_r03.json,
# relay_answers_rc3v2-merge-1619-r03-20261205.json). Translated_r03.mosaic is not on this machine, so the tile boxes
# are synthetic: the fixed body's tiles on a 3604 px pitch, f028 where RC3's rows (csv_rows_written.txt) put it
# against the fixed tiles, f040 beside f028's new place (as on RC3, where f040 was in the derived `groups`).
REGION = "s1619_f004"
PIECES = {
    "s1619_orphan": {"layout": "Translated_r03.mosaic", "pieces": {
        "fixed": {"tiles": [0, 1], "layout_origin": [83876.9, 62199.8], "start": [83876.9, 62199.8], "fixed": True},
        "f007": {"tiles": [568, 569], "layout_origin": [107451.6, 84786.3], "start": [101246.1, 79776.6],
                 "fixed": False}}},
    REGION: {"layout": "Translated_r03.mosaic", "pieces": {
        "fixed": {"tiles": [0, 1, 2, 3, 4, 5, 6, 16, 17, 18, 32, 33, 34, 35, 36, 37, 48, 49, 50],
                  "layout_origin": [47209.3, 45378.0], "start": [47209.3, 45378.0], "fixed": True},
        "f028": {"tiles": [64, 65, 80], "layout_origin": [53424.0, 44288.6], "start": [54513.8, 52587.5], "fixed": False},
        "f029": {"tiles": [81, 112, 113], "layout_origin": [50177.0, 46962.1], "start": [50836.6, 52471.5],
                 "fixed": False},
        "f038": {"tiles": [19, 51], "layout_origin": [41879.4, 59846.4], "start": [41821.7, 59840.1], "fixed": False},
        "f040": {"tiles": [66, 67], "layout_origin": [66453.5, 47337.9], "start": [65241.3, 54400.6], "fixed": False},
        "f041": {"tiles": [68, 69], "layout_origin": [72466.8, 54457.7], "start": [72466.8, 54457.7], "fixed": False}}}}
ANSWER = {"answer": "placed", "at": "2026-12-06T05:53:36Z", "by": "james", "cursor": 563, "data": {
    "pieces": {"fixed": [47209, 45378], "f028": [58678, 53677], "f029": [50837, 52472], "f038": [41822, 59840],
               "f040": [65241, 54401], "f041": [72467, 54458]},
    "moved": ["f028"], "from": None, "precision": 10.08, "removed": [],
    "groups": [["f028", "fixed", "f040"]], "grouped": []}}
RC3_ROWS = [(32, 80, 630.0, -2525.4), (33, 64, 560.9, -2582.9), (34, 65, 531.5, -2543.4)]  # csv_rows_written.txt
TILE, PITCH = 4080.0, 3604.0


def rc3_boxes() -> dict[int, tuple]:
    """Synthetic Translated_r03 boxes (see above). RC3's one-off moved the fixed body by its rounded answer origin
    minus layout_origin, (-0.3, 0); apply keeps it at start, so its rows differ from RC3's by up to 0.3 px."""
    pos: dict[int, np.ndarray] = {}
    column_x = {32: 0.0, 48: PITCH, 16: 2 * PITCH, 0: 3 * PITCH}  # the fixed body's columns, 32-37 on f028's side
    for t in PIECES[REGION]["pieces"]["fixed"]["tiles"]:
        pos[t] = np.array([50000.0 + (t % 16) * PITCH, 46000.0 + column_x[t - t % 16]])
    p = PIECES[REGION]["pieces"]
    move = lambda name: np.array(ANSWER["data"]["pieces"][name], dtype=float) - p[name]["layout_origin"]
    for a, b, y, x in RC3_ROWS:
        pos[b] = pos[a] + move("fixed") + np.array([y, x]) - move("f028")
    f028_65 = pos[65] + move("f028")
    pos[66] = f028_65 + np.array([0.0, 3000.0]) - move("f040")  # right of f028's 65 once f040 moves with it
    pos[67] = pos[66] + np.array([PITCH, 0.0])
    for i, t in enumerate([19, 51, 68, 69, 81, 112, 113]):  # f038, f041, f029: kept, far from everything
        pos[t] = np.array([200000.0 + i * 2 * TILE, 200000.0])
    return {t: (v[0], v[1], v[0] + TILE, v[1] + TILE) for t, v in pos.items()}


def write_fixture(folder, answer: dict | None = None, pieces: dict | None = None, qid: str = "q000875"
                  ) -> tuple[str, str]:
    """pieces.json and a relay answers file holding the region's question (and q000874's unsure orphan answer)."""
    pieces_path, answers_path = os.path.join(folder, "pieces.json"), os.path.join(folder, "answers.json")
    with open(pieces_path, "w", encoding="utf-8") as f:
        json.dump(pieces or PIECES, f)
    relay = {"batch": "rc3v2-merge-1619-r03-20261205", "questions": {
        "q000874": {"status": "answered", "prompt": "Line up the pieces of s1619_orphan", "latest": {
            "answer": "unsure", "cursor": 562, "note": "They do not overlap.  There should be an option to indicate this.",
            "data": {"pieces": {"fixed": [83877, 62200], "f007": [101186, 82176]}, "moved": ["f007"], "from": None,
                     "precision": 28.28, "removed": [], "groups": [], "grouped": []}}},
        qid: {"status": "answered", "prompt": f"Line up the pieces of {REGION}", "latest": answer or ANSWER}}}
    with open(answers_path, "w", encoding="utf-8") as f:
        json.dump(relay, f)
    return pieces_path, answers_path


def run(tmp_path, answer: dict | None = None, regions: list[str] | None = None, csv_text: str | None = None,
        pieces: dict | None = None, **kw) -> tuple[dict, list]:
    """apply on the fixture; returns its result and the CSV's rows (none when it was not written)."""
    pieces_path, answers_path = write_fixture(tmp_path, answer, pieces)
    csv_path = os.path.join(tmp_path, "Translated_Prune_ManualOffsets.csv")
    if csv_text is not None:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            f.write(csv_text)
    out = lmb.apply(pieces_path, answers_path, csv_path, regions if regions is not None else [REGION],
                    boxes_of=lambda layout: rc3_boxes(), **kw)
    return out, LoadMosaicOffsets(csv_path) if os.path.exists(csv_path) else []


def test_q000875_gives_the_three_fixed_f028_rows(tmp_path):
    out, rows = run(tmp_path)
    assert sorted(o.ID for o in rows) == [(32, 80), (33, 64), (34, 65)]
    got = {o.ID: o for o in rows}
    for a, b, y, x in RC3_ROWS:
        assert abs(got[(a, b)].Y - y) <= 0.5 and abs(got[(a, b)].X - x) <= 0.5
        assert got[(a, b)].Comment == "James q000875 (layout_merge fixed-f028)"
    assert out[REGION]["qid"] == "q000875" and len(out[REGION]["written"]) == 3


def test_f040_only_in_the_derived_groups_gets_no_rows(tmp_path):
    _, rows = run(tmp_path)
    assert not [o for o in rows if {66, 67} & {o.A, o.B}]


def test_grouped_moves_a_piece_with_the_moved_one(tmp_path):
    answer = copy.deepcopy(ANSWER)
    answer["data"]["grouped"] = [["f028", "f040"]]
    _, rows = run(tmp_path, answer)
    f040 = {o.ID for o in rows if {66, 67} & {o.A, o.B}}
    assert (65, 66) in f040 and (34, 66) in f040
    assert {(32, 80), (33, 64), (34, 65)} <= {o.ID for o in rows}


def test_a_version_answer_moves_the_pieces_it_moves(tmp_path):
    pieces = copy.deepcopy(PIECES)
    pieces[REGION]["versions"] = [{"label": "his", "offsets": {"f028": ANSWER["data"]["pieces"]["f028"]}}]
    _, rows = run(tmp_path, {"answer": "version", "cursor": 563, "data": {"label": "his"}}, pieces=pieces)
    assert sorted(o.ID for o in rows) == [(32, 80), (33, 64), (34, 65)]


@pytest.mark.parametrize("answer", [
    {"answer": "no overlap", "cursor": 563, "note": "nothing shared", "data": {"removed": []}},
    {"answer": "unsure", "cursor": 563, "note": "can't tell", "data": ANSWER["data"]}])
def test_no_overlap_and_unsure_write_nothing(tmp_path, answer, capsys):
    out, rows = run(tmp_path, answer, regions=[])  # every region: q000874's unsure orphan too
    assert rows == [] and not os.path.exists(os.path.join(tmp_path, "Translated_Prune_ManualOffsets.csv"))
    assert out["s1619_orphan"]["answer"] == "unsure" and out[REGION]["written"] == []
    assert answer["note"] in capsys.readouterr().out


def test_a_re_answer_replaces_its_own_rows_and_keeps_the_others(tmp_path):
    csv_text = ("A    B    Y        X        Comment\n"
                "# hand notes stay\n"
                "  10   11      1.0      2.0 James q000636\n"
                "  32   80    999.0    999.0 James q000875 (layout_merge fixed-f028)\n"
                "  33   37    999.0    999.0 James q000875 (layout_merge fixed-f028)\n"
                "  33   64    555.0  -2580.0 pair_rounds q000700\n")
    out, rows = run(tmp_path, csv_text=csv_text)
    got = {o.ID: o for o in rows}
    assert sorted(got) == [(10, 11), (32, 80), (33, 64), (34, 65)]  # 33-37, its stale row, is gone
    assert abs(got[(32, 80)].Y - 630.0) <= 0.5
    assert (got[(33, 64)].Y, got[(33, 64)].Comment) == (555.0, "pair_rounds q000700")  # left alone
    assert [o.ID for o in out[REGION]["left_alone"]] == [(33, 64)] and out[REGION]["replaced"] == 2
    with open(os.path.join(tmp_path, "Translated_Prune_ManualOffsets.csv"), encoding="utf-8") as f:
        assert "# hand notes stay\n" in f.read()


def test_rows_that_score_under_the_threshold_warn_but_are_written(tmp_path, capsys):
    calls = []

    def scorer(a: int, b: int, off: np.ndarray) -> tuple[float, float]:
        calls.append((a, b))
        return 0.2, 0.3

    _, rows = run(tmp_path, scorer=scorer, threshold=lambda frac: 0.5)
    text = capsys.readouterr().out
    assert "WARNING: all 3 rows between f028 and fixed score under the threshold" in text
    kept = [c for c in calls if {66, 67} & set(c)]  # f040's kept rows: scored once, not written
    assert kept and "not written" in text
    assert len(rows) == 3 and len(calls) - len(kept) == 3 * (1 + (2 * lmb.BEST_PX // lmb.BEST_STEP + 1) ** 2)


def test_a_kept_piece_gets_the_rows_that_score(tmp_path):
    """q000951 (RC3-v2 1506): a piece he left where the question put it is confirmed where its overlaps score."""
    def scorer(a: int, b: int, off: np.ndarray) -> tuple[float, float]:
        return (0.8 if (a, b) == (65, 66) else 0.2), 0.3

    _, rows = run(tmp_path, scorer=scorer, threshold=lambda frac: 0.5)
    got = {o.ID: o for o in rows}
    assert sorted(got) == [(32, 80), (33, 64), (34, 65), (65, 66)]
    assert got[(65, 66)].Comment == "James q000875 (layout_merge kept f028-f040)"
    boxes = rc3_boxes()
    move_f028 = np.array(ANSWER["data"]["pieces"]["f028"]) - PIECES[REGION]["pieces"]["f028"]["layout_origin"]
    move_f040 = (np.array(PIECES[REGION]["pieces"]["f040"]["start"])
                 - PIECES[REGION]["pieces"]["f040"]["layout_origin"])  # kept: stays at its start
    want = np.array(boxes[66][:2]) + move_f040 - np.array(boxes[65][:2]) - move_f028
    assert abs(got[(65, 66)].Y - want[0]) < 1e-6 and abs(got[(65, 66)].X - want[1]) < 1e-6


def test_kept_rows_need_scoring(tmp_path, capsys):
    _, rows = run(tmp_path)
    assert sorted(o.ID for o in rows) == [(32, 80), (33, 64), (34, 65)]
    assert "kept-piece rows not written: they need scoring" in capsys.readouterr().out


def test_review_client_answer_lines_match_by_subject(tmp_path):
    line = {"id": "q000875", "type": "layout_merge", "prompt": "a custom prompt", "cursor": 563,
            "subject": {"items": [REGION, "fixed", "f028", "tile 64"]}, **ANSWER}
    older = dict(line, cursor=500, answer="unsure")
    path = os.path.join(tmp_path, "lines.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(older) + "\n" + json.dumps(line) + "\n")
    answers = lmb.read_answers(path)
    assert lmb.answer_for(answers, REGION)["answer"] == "placed"


# --- unlocked fixed pieces (agent-hub dd4c87e, James 2026-12-06, q000955: he moved body_2, a fixed half) ----------
SPLIT = {"pieces": {
    "body": {"tiles": [0, 1], "layout_origin": [1000.0, 1000.0], "start": [1000.0, 1000.0], "fixed": True},
    "body_2": {"tiles": [2, 3], "layout_origin": [1000.0, 9000.0], "start": [1000.0, 9000.0], "fixed": True},
    "p001": {"tiles": [4], "layout_origin": [5000.0, 5000.0], "start": [5000.0, 5000.0], "fixed": False}}}


def unlocked_answer(pieces: dict, moved: list[str], unlocked: list[str]) -> dict:
    return {"id": "q000955", "answer": "placed",
            "data": {"pieces": pieces, "moved": moved, "unlocked": unlocked, "removed": [], "grouped": []}}


def test_a_moved_unlocked_fixed_piece_moves_and_the_other_anchors():
    ans = unlocked_answer({"body": [1000, 1000], "body_2": [1100, 8950], "p001": [5000, 5000]}, ["body_2"], ["body_2"])
    moves, moving, kept = lmb.placement(SPLIT, ans)
    assert moving == {"body_2"} and kept == {"p001"}
    assert np.allclose(moves["body_2"], [100, -50]) and np.allclose(moves["body"], [0, 0])
    assert np.allclose(moves["p001"], [0, 0])


def test_a_drifted_frame_is_re_anchored_on_the_unmoved_fixed_piece():
    # his whole frame drifted by (+20, +30) with the anchor unlocked: only offsets to body count
    ans = unlocked_answer({"body": [1020, 1030], "body_2": [1120, 8980], "p001": [5020, 5030]}, ["body_2"], ["body_2"])
    moves, _, _ = lmb.placement(SPLIT, ans)
    assert np.allclose(moves["body_2"], [100, -50]) and np.allclose(moves["body"], [0, 0])


def test_unlocked_but_not_moved_stays_fixed():
    ans = unlocked_answer({"body": [1000, 1000], "body_2": [1000, 9000], "p001": [5300, 5000]}, ["p001"], ["body_2"])
    moves, moving, _ = lmb.placement(SPLIT, ans)
    assert moving == {"p001"} and np.allclose(moves["body_2"], [0, 0]) and np.allclose(moves["p001"], [300, 0])


def test_every_piece_moved_is_refused():
    ans = unlocked_answer({"body": [1100, 1000], "body_2": [1100, 9000], "p001": [5100, 5000]},
                          ["body", "body_2", "p001"], ["body", "body_2"])
    with pytest.raises(SystemExit, match="no piece is left to anchor"):
        lmb.placement(SPLIT, ans)
