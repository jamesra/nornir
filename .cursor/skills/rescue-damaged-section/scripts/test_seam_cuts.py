"""seam_cuts.py on synthetic grids: no cuts on a clean grid, loop closure blames the bad edge, low scores are cut,
James's rows never are, splits are reported, and --write appends seam-cut rows to a copy."""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibrate
import pair_rounds
import seam_cuts  # the script folder is not a package

PITCH = 3600.0  # full-res px between grid neighbours (4080 px tiles, ~12% overlap)
CAL = calibrate.fixed("test: fixed MIN_NCC")  # trust threshold 0.5 at every overlap


def grid_joins(rows: int, cols: int, bad: dict | None = None, low: dict | None = None) -> list[dict]:
    """Crosscheck rows of a rows x cols grid (tile r*cols+c), right/down neighbours plus the diagonals; layout at the
    true grid, peaks within 2 px of it except *bad* {(a, b): extra [dy, dx]}; best_ncc 0.9 except *low* {(a, b): ncc}."""
    bad, low = bad or {}, low or {}
    rng = np.random.default_rng(1)
    out = []
    for r in range(rows):
        for c in range(cols):
            a = r * cols + c
            for dr, dc in ((0, 1), (1, 0), (1, 1)):
                if r + dr >= rows or c + dc >= cols:
                    continue
                b = (r + dr) * cols + c + dc
                layout = np.array([dr * PITCH, dc * PITCH])
                peak = layout + rng.uniform(-2, 2, 2) + np.asarray(bad.get((a, b), (0.0, 0.0)))
                out.append({"A": a, "B": b, "best_ncc": low.get((a, b), 0.9), "best_dy": peak[0], "best_dx": peak[1],
                            "overlap_frac": 0.1, "ncc_at_layout": 0.9, "layout_dy": layout[0], "layout_dx": layout[1]})
    return out


def csv_file(tmp_path, rows: list[str]) -> str:
    path = tmp_path / "Translated_Prune_ManualOffsets.csv"
    path.write_text("A    B    Y        X        Comment\n" + "".join(r + "\n" for r in rows), encoding="ascii")
    return str(path)


def cut_set(res: seam_cuts.Result) -> dict[tuple[int, int], str]:
    return {c.edge.key: c.rule for c in res.cuts}


def test_clean_grid_no_cuts(tmp_path):
    res = seam_cuts.run(grid_joins(4, 5), CAL, csv_file(tmp_path, []), {"pairs": {}})
    assert res.cuts == []
    assert res.closure["cycles"] == 12  # 3 x 4 squares; diagonals are not edges
    assert res.closure["x"] == seam_cuts.CLOSURE_FLOOR_PX
    assert [len(g) for g in res.before] == [len(g) for g in res.after] == [20]


def test_bad_edge_caught_by_closure_and_attributed(tmp_path):
    # 6-7 is an interior horizontal edge whose peak is 200 px off: both squares beside it fail
    res = seam_cuts.run(grid_joins(4, 5, bad={(6, 7): (200.0, 0.0)}), CAL, csv_file(tmp_path, []), {"pairs": {}})
    assert cut_set(res) == {(6, 7): "closure"}
    assert res.closure["failing"] == 2
    assert [len(g) for g in res.after] == [20]


def test_low_score_edge_cut_by_threshold(tmp_path, monkeypatch):
    monkeypatch.setenv("SEAM_CUT_SCORE_RULE", "all")
    res = seam_cuts.run(grid_joins(3, 3, low={(4, 5): 0.3}), CAL, csv_file(tmp_path, []), {"pairs": {}})
    assert cut_set(res) == {(4, 5): "score"}
    assert "0.30 < 0.50" in res.cuts[0].reason


def test_score_rule_switch(tmp_path, monkeypatch):
    """SEAM_CUT_SCORE_RULE: tension keeps a weak but consistent seam and cuts a weak, inconsistent one; off cuts no
    score edges."""
    joins = grid_joins(4, 5, low={(1, 2): 0.3, (6, 7): 0.3}, bad={(6, 7): (200.0, 0.0)})
    monkeypatch.delenv("SEAM_CUT_SCORE_RULE", raising=False)  # default is tension (James, q001259)
    assert cut_set(seam_cuts.run(joins, CAL, csv_file(tmp_path, []), {"pairs": {}})) == {(6, 7): "score"}
    monkeypatch.setenv("SEAM_CUT_SCORE_RULE", "off")
    assert "score" not in cut_set(seam_cuts.run(joins, CAL, csv_file(tmp_path, []), {"pairs": {}})).values()


def test_james_rows_never_cut(tmp_path):
    joins = grid_joins(4, 5, bad={(6, 7): (200.0, 0.0)}, low={(0, 1): 0.2, (1, 2): 0.2})
    # 0-1 placed in the CSV, 1-2 placed in the answers, 6-7 placed by James at the "bad" offset, 13-14 no overlap
    csv = csv_file(tmp_path, ["   0    1      0.0   3600.0 James q000100",
                              "   6    7    200.0   3600.0 James q000101",
                              "  13   14      nan      nan no overlap James q000102"])
    answers = {"pairs": {"1|2": {"a": 2, "b": 1, "status": "placed", "offset": [0.0, -3600.0], "qid": "q000103"}}}
    res = seam_cuts.run(joins, CAL, csv, answers)
    cut = cut_set(res)
    assert not {(0, 1), (1, 2), (6, 7)} & set(cut)
    assert (13, 14) not in {e.key for e in res.edges}  # his no overlap is no edge
    assert res.dropped == 1
    edge = {e.key: e for e in res.edges}
    assert edge[(1, 2)].james and np.allclose(edge[(1, 2)].offset, [0.0, 3600.0])
    assert edge[(6, 7)].james and np.allclose(edge[(6, 7)].offset, [200.0, 3600.0])
    # his 200 px placement makes the squares beside 6-7 fail; free edges take the blame, never his
    assert cut and set(cut.values()) == {"closure"}


def test_a_pair_he_placed_stays_an_edge_beside_a_no_overlap(tmp_path):
    """James, Dispatcher #252: a placement wins over a "no overlap" in either source and either order."""
    csv = csv_file(tmp_path, ["   0    1      0.0   3600.0 James q000100",
                              "   1    2      nan      nan no overlap James q000101",
                              "   2    3      nan      nan seam cut closure"])
    answers = {"pairs": {"0|1": {"a": 0, "b": 1, "status": "no_overlap", "qid": "q000105"},
                         "1|2": {"a": 1, "b": 2, "status": "placed", "offset": [0.0, 3600.0], "qid": "q000099"},
                         "2|3": {"a": 2, "b": 3, "status": "placed", "offset": [0.0, 3600.0], "qid": "q000098"}}}
    placed, dropped, _ = seam_cuts.james_pairs(csv, answers)
    assert {(0, 1), (1, 2), (2, 3)} <= set(placed) and not {(0, 1), (1, 2)} & set(dropped)


def test_held_pair_left_alone(tmp_path):
    answers = {"pairs": {"4|5": {"a": 4, "b": 5, "status": "asked", "held": "James decides on q000590"}}}
    res = seam_cuts.run(grid_joins(3, 3, low={(4, 5): 0.1}), CAL, csv_file(tmp_path, []), answers)
    assert (4, 5) not in cut_set(res)


def test_component_split_reported(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SEAM_CUT_SCORE_RULE", "all")
    # a 1 x 6 strip: 2-3 scores low, so the strip splits in two; 5 hangs on one low edge and ends alone
    joins = grid_joins(1, 6, low={(2, 3): 0.2, (4, 5): 0.1})
    res = seam_cuts.run(joins, CAL, csv_file(tmp_path, []), {"pairs": {}})
    assert [len(g) for g in res.before] == [6]
    assert res.after == [[0, 1, 2], [3, 4], [5]]
    seam_cuts.print_report(res, None)
    out = capsys.readouterr().out
    assert "before: 1 components [6]; 0 single tiles" in out
    assert "after:  2 components [3, 2]; 1 single tiles" in out
    assert "tiles in no component after the cuts (1): [5]" in out


def test_graph_sidecar(tmp_path):
    from nornir_imageregistration.translate_report import GraphEdge, TranslateReport
    # a 3 x 4 grid of measured edges; 5-9 asks for 150 px more than the layout (residual 120 px)
    rows, cols = 3, 4
    joins = grid_joins(rows, cols)
    rep = TranslateReport(groups=[list(range(rows * cols)), [12]])
    for r in range(rows):
        for c in range(cols):
            a = r * cols + c
            if c + 1 < cols:
                rep.graph.append(GraphEdge(a, a + 1, 0, 0, 0.0, PITCH, 1.0, 0.9, "measured", 1.0))
            if r + 1 < rows:
                bad = a == 5
                rep.graph.append(GraphEdge(a, a + cols, 0, 0, PITCH + (150.0 if bad else 0.0), 0.0, 1.0, 0.9,
                                           "measured", 120.0 if bad else 1.0))
    rep.graph.append(GraphEdge(11, 12, 0, 1, 0.0, PITCH, float("nan"), float("nan"), "stage-merge", 0.0))
    path = str(tmp_path / "Translated_Prune_Graph.tsv")
    rep.save_graph(path)
    rep.save(str(tmp_path / "Translated_Prune_TranslateReport.json"))
    res = seam_cuts.run(joins, CAL, csv_file(tmp_path, []), {"pairs": {}}, path)
    assert len(res.edges) == 17  # the stage-merge join is no edge
    assert 12 in res.tiles and [12] in res.after  # from the report's groups: a tile in no component
    edge = {e.key: e for e in res.edges}
    assert edge[(0, 1)].scored_by == "layout" and edge[(5, 9)].scored_by == ""  # 150 px off layout and peak
    assert cut_set(res) == {(5, 9): "closure"}


def test_write_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("SEAM_CUT_SCORE_RULE", "all")
    csv = csv_file(tmp_path, ["   0    1      0.0   3600.0 James q000100"])
    res = seam_cuts.run(grid_joins(3, 3, low={(4, 5): 0.3}), CAL, csv, {"pairs": {}})
    with pytest.raises(SystemExit):
        seam_cuts.write_copy(csv, csv, res.cuts)  # never the live CSV
    out = str(tmp_path / "copy.csv")
    seam_cuts.write_copy(csv, out, res.cuts)
    pairs = pair_rounds.csv_pairs(out)
    assert pairs["0|1"]["status"] == "placed"
    assert pairs["4|5"]["status"] == "cut" and pairs["4|5"]["comment"].startswith("seam cut score 0.30")
    with pytest.raises(SystemExit):
        seam_cuts.write_copy(csv, out, res.cuts)  # never over an existing file


SCHEMA = r"D:\src\git\agent-hub\review-kit\schema\types\seam_cut.json"


def grid_boxes(rows: int, cols: int) -> dict[int, tuple[float, float, float, float]]:
    """Layout boxes of grid_joins' tiles at the true grid."""
    return {r * cols + c: (r * PITCH, c * PITCH, r * PITCH + seam_cuts.TILE_PX, c * PITCH + seam_cuts.TILE_PX)
            for r in range(rows) for c in range(cols)}


def test_question_payload_valid(tmp_path):
    res = seam_cuts.run(grid_joins(4, 5, bad={(6, 7): (200.0, 0.0)}, low={(0, 1): 0.3}), CAL,
                        csv_file(tmp_path, []), {"pairs": {}})
    cfg = {"layout": "Translated_r07.mosaic",
           "questions": {"volume": "RC3-v2", "section": 1506, "batch": "test-seamcut",
                         "project": {"name": "rc3-1506", "title": "t", "goal": "g"}}}
    q = seam_cuts.write_question(str(tmp_path / "q"), res, CAL, cfg, grid_boxes(4, 5), with_images=False)
    p = q["payload"]
    assert q["type"] == "seam_cut" and q["schema"] == "review.question/1"
    assert len(p["tiles"]) == 20 and len(p["pairs"]) == 31  # 4x4 + 3x5 neighbours, no diagonals
    assert p["premarks"] == [{"a": "6", "b": "7", "reason": res.cuts[-1].reason}]
    assert p["threshold"] == 0.5 and p["score_label"] == "masked NCC" and p["tile_ds"] == 16
    pair = next(x for x in p["pairs"] if (x["a"], x["b"]) == ("6", "7"))
    assert pair["relaxed"] == [0.0, PITCH] and abs(pair["measured"][0] - 200.0) < 3
    assert p["metrics"]["components_before"] == [20]
    assert os.path.exists(tmp_path / "q" / "batch.json")
    if os.path.exists(SCHEMA):  # the review-kit schema, when agent-hub is checked out beside nornir
        with open(SCHEMA, encoding="utf-8") as f:
            schema = json.load(f)["payload"]
        try:
            import jsonschema
            jsonschema.validate(p, schema)
        except ImportError:  # the venv has no jsonschema: check keys, required fields and limits by hand
            props = schema["properties"]
            assert set(schema["required"]) <= set(p) <= set(props)
            for name in ("tiles", "pairs", "premarks"):
                item = props[name]["items"]
                assert len(p[name]) <= props[name]["maxItems"]
                for rec in p[name]:
                    assert set(item["required"]) <= set(rec) <= set(item["properties"])
                    assert all(isinstance(rec[k], str) for k in ("id", "a", "b") if k in rec)


def test_check_payload_rejects(tmp_path):
    base = {"tiles": [{"id": "1", "x": 0, "y": 0, "w": 1, "h": 1}, {"id": "2", "x": 0, "y": 0, "w": 1, "h": 1}],
            "pairs": [{"a": "1", "b": "2"}], "premarks": [{"a": "2", "b": "1"}]}
    seam_cuts.check_payload(base)
    for bad in ({"pairs": [{"a": "1", "b": "3"}]}, {"pairs": [{"a": "1", "b": "2"}, {"a": "2", "b": "1"}]},
                {"premarks": [{"a": "1", "b": "1"}]}):
        with pytest.raises(SystemExit):
            seam_cuts.check_payload(base | bad)


def test_apply_cuts_kept_pending(tmp_path):
    csv = csv_file(tmp_path, ["   0    1      0.0   3600.0 James q000100"])
    answers_path = str(tmp_path / "answers.json")
    pair_rounds.save_json(answers_path, {"pairs": {}, "removed": []})
    answer = {"id": "q001300", "latest": {"answer": "cuts", "data": {
        "cuts": [{"a": "6", "b": "7", "source": "agent"}, {"a": "12", "b": "11", "source": "line"},
                 {"a": "0", "b": "1", "source": "click"}],
        "kept": [{"a": "4", "b": "5", "source": "erase"}],
        "pending": [{"a": "8", "b": "9"}], "threshold": 0.5}}}
    path = tmp_path / "answer.json"
    path.write_text(json.dumps(answer), encoding="utf-8")
    out = str(tmp_path / "copy.csv")
    seam_cuts.apply(str(path), csv, answers_path, out)
    rows = pair_rounds.csv_pairs(out)
    assert rows["0|1"]["status"] == "placed"  # his row stays, not cut
    assert rows["6|7"]["status"] == "cut" and rows["6|7"]["comment"] == "seam cut q001300 agent"
    assert rows["11|12"]["comment"] == "seam cut q001300 line"
    assert "8|9" not in rows  # pending: undecided
    answers = pair_rounds.load_json(answers_path)
    assert answers["seam_kept"]["4|5"] == {"a": 4, "b": 5, "qid": "q001300", "source": "erase"}
    # a kept pair is never auto-cut afterwards
    res = seam_cuts.run(grid_joins(3, 3, low={(4, 5): 0.1}), CAL, csv_file(tmp_path, []), answers)
    assert (4, 5) not in cut_set(res)


def test_apply_removed_tiles(tmp_path):
    """data.removed_tiles (Remove tile tool) joins the answers file's removed list; the next run leaves them out."""
    csv = csv_file(tmp_path, [])
    answers_path = str(tmp_path / "answers.json")
    pair_rounds.save_json(answers_path, {"pairs": {}, "removed": [2]})
    answer = {"id": "q001301", "latest": {"answer": "cuts", "data": {
        "cuts": [], "kept": [], "pending": [], "removed_tiles": ["4", "2"]}}}
    path = tmp_path / "answer.json"
    path.write_text(json.dumps(answer), encoding="utf-8")
    seam_cuts.apply(str(path), csv, answers_path, str(tmp_path / "copy.csv"))
    answers = pair_rounds.load_json(answers_path)
    assert answers["removed"] == [2, 4]
    res = seam_cuts.run(grid_joins(3, 3), CAL, csv_file(tmp_path, []), answers)
    assert 4 not in res.tiles and 2 not in res.tiles


def test_apply_none_writes_nothing(tmp_path):
    csv = csv_file(tmp_path, [])
    path = tmp_path / "answer.json"
    path.write_text(json.dumps({"id": "q1", "answer": "none"}), encoding="utf-8")
    out = tmp_path / "copy.csv"
    seam_cuts.apply(str(path), csv, str(tmp_path / "answers.json"), str(out))
    assert not out.exists() and not (tmp_path / "answers.json").exists()
