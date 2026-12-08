"""pair_rounds.py: adjacent pairs, fragment boundaries, rounds, answers, ManualOffsets rows and their sign end to end."""
from __future__ import annotations

import json
import math
import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_rounds as pr  # the script folder is not a package

SIZE, PITCH, ROWS, COLS = 1000.0, 900.0, 4, 5  # 10% capture overlap
HISTORY_1506 = Path(__file__).with_name("test_pair_rounds_history_1506.json")


def fake_service(answers: list[dict], questions: dict[str, dict], page: int = 5, log: list | None = None,
                 open_questions: list[dict] = ()):
    """A stand-in for pair_rounds.fetch_json: /api/answers?since=N in pages of `page`, /api/questions?status=open
    (open_questions, filtered by volume), /api/questions/<id>."""
    def fetch(path: str) -> dict:
        if log is not None:
            log.append(path)
        if path.startswith("/api/answers?since="):
            since = int(path.split("=", 1)[1])
            rows = sorted((a for a in answers if a["cursor"] > since), key=lambda a: a["cursor"])[:page]
            return {"answers": rows, "cursor": rows[-1]["cursor"] if rows else since}
        if path.startswith("/api/questions?status=open&volume="):
            volume = path.rsplit("=", 1)[1]
            return {"questions": [q for q in open_questions if q["subject"]["volume"] == volume]}
        return questions[path.rsplit("/", 1)[1]]
    return fetch


@pytest.fixture(autouse=True)
def no_history(monkeypatch):
    """plan reads the review service's answer history; the tests get an empty one unless they set their own."""
    monkeypatch.setattr(pr, "fetch_json", fake_service([], {}))


def grid() -> dict[int, pr.Box]:
    """Stage boxes of a ROWS x COLS capture grid; tile id = row * COLS + column."""
    return {r * COLS + c: (r * PITCH, c * PITCH, r * PITCH + SIZE, c * PITCH + SIZE)
            for r in range(ROWS) for c in range(COLS)}


def join(a: int, b: int, boxes: dict[int, pr.Box]) -> dict:
    """A trusted crosscheck join of tiles a and b at their layout offset."""
    dy, dx = pr.offset(boxes, a, b)
    return {"A": a, "B": b, "best_ncc": 0.9, "best_dy": dy, "best_dx": dx, "overlap_frac": 0.1,
            "ncc_at_layout": 0.9, "layout_dy": dy, "layout_dx": dx, "stdA": 10.0, "stdB": 10.0}


BODY = {t for t in range(ROWS * COLS) if t % COLS <= 2}      # columns 0-2: 12 tiles
FRAG = {t for t in range(ROWS * COLS) if t % COLS >= 3} - {19}  # columns 3-4 without tile 19: 7 tiles


def joins_for(groups: list[set[int]], boxes: dict[int, pr.Box]) -> list[dict]:
    """Trusted joins between adjacent tiles inside each group."""
    return [join(a, b, boxes) for a, b in pr.adjacent_pairs(boxes, set(boxes))
            if any(a in g and b in g for g in groups)]


@pytest.fixture
def stage() -> dict[int, pr.Box]:
    return grid()


def section(stage, answers=None, fragments=None, groups=(BODY, FRAG)) -> pr.Section:
    return pr.Section(stage, stage, joins_for(list(groups), stage), fragments, answers if answers is not None else {})


def placed_line(a: int, b: int, translate, cursor: int, answer: str = "placed", data=None) -> dict:
    return {"id": f"q{cursor:06d}", "type": "image_overlap", "subject": {"items": [f"tile {a}", f"tile {b}"]},
            "answer": answer, "cursor": cursor,
            "data": data if data is not None else {"transform": {"translate": [float(v) for v in translate]}}}


def ask(sec: pr.Section, picked: list[dict], n: int = 1) -> None:
    """Record a round's pairs as asked, as plan does."""
    pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec, picked, n)


def answer(answers: dict, lines: list[dict]) -> None:
    for line in lines:
        pair = answers["pairs"][pr.key(*[int(i.split()[1]) for i in line["subject"]["items"]])]
        pr.apply_answer(pair, line, answers, reverse=int(line["subject"]["items"][0].split()[1]) != pair["a"])


def test_adjacent_pairs_are_grid_neighbours_without_diagonals(stage):
    pairs = pr.adjacent_pairs(stage, set(stage))
    assert len(pairs) == ROWS * (COLS - 1) + (ROWS - 1) * COLS
    assert (0, 6) not in pairs and (0, 1) in pairs and (0, 5) in pairs


def test_fragments_and_the_body(stage):
    sec = section(stage)
    assert [len(f) for f in sec.frags] == [12, 7, 1]
    assert sec.linked_tiles() == 12 and len(sec.unlinked()) == 2


def test_a_round_asks_two_independent_pairs_per_fragment_and_one_for_a_single_tile(stage):
    sec = section(stage)
    picked = pr.choose(sec, {})
    frag_pairs = [p for p in picked if p["b"] in FRAG]
    assert len(frag_pairs) == 2
    assert all(p["a"] in BODY for p in frag_pairs)  # A is the side being joined to
    assert len({t for p in frag_pairs for t in (p["a"], p["b"])}) == 4  # no shared tile
    single = [p for p in picked if 19 in (p["a"], p["b"])]
    assert len(single) == 1 and single[0]["b"] == 19 and single[0]["a"] in FRAG


def test_the_cap_limits_a_round(stage):
    assert len(pr.choose(section(stage), {}, max_pairs=1)) == 1


def test_agreeing_answers_link_the_fragment_and_a_group_with_open_questions_waits(stage):
    answers: dict = {}
    sec = section(stage, answers)
    picked = pr.choose(sec, {})
    ask(sec, picked)
    assert pr.choose(section(stage, answers), {}) == []  # everything asked is still open
    frag_pairs = [p for p in picked if p["b"] in FRAG]
    answer(answers, [placed_line(p["a"], p["b"], pr.offset(stage, p["a"], p["b"]) + (5, -3), 10 + i)
                     for i, p in enumerate(frag_pairs)])
    sec = section(stage, answers)
    assert sec.linked_tiles() == 19
    assert pr.choose(sec, {}) == []  # tile 19's question is still open


def test_one_answer_is_not_enough_for_a_fragment(stage):
    answers: dict = {}
    sec = section(stage, answers)
    picked = [p for p in pr.choose(sec, {}) if p["b"] in FRAG]
    ask(sec, picked)
    p = picked[0]
    answer(answers, [placed_line(p["a"], p["b"], pr.offset(stage, p["a"], p["b"]), 10),
                     {**placed_line(picked[1]["a"], picked[1]["b"], (0, 0), 11, answer="unsure", data={})}])
    sec = section(stage, answers)
    assert sec.linked_tiles() == 12
    again = [q for q in pr.choose(sec, {}) if q["b"] in FRAG]
    assert len(again) == 1 and p["a"] not in (again[0]["a"], again[0]["b"])  # independent of the placed one


def test_disagreeing_answers_ask_one_more_pair(stage):
    answers: dict = {}
    sec = section(stage, answers)
    picked = [p for p in pr.choose(sec, {}) if p["b"] in FRAG]
    ask(sec, picked)
    answer(answers, [placed_line(p["a"], p["b"], pr.offset(stage, p["a"], p["b"]) + (k * 600, 0), 10 + k)
                     for k, p in enumerate(picked)])
    sec = section(stage, answers)
    assert sec.linked_tiles() == 12
    assert not next(iter(sec.boundaries.values()))["agree"]
    assert len([q for q in pr.choose(sec, {}) if q["b"] in FRAG]) == 1


def test_unsure_is_asked_again_at_most_twice_after_the_fresh_pairs(stage):
    answers: dict = {}
    asked = []
    for n in range(1, 10):
        sec = section(stage, answers, groups=(BODY | FRAG,))  # only tile 19 is loose: neighbours 14 and 18
        picked = pr.choose(sec, {})
        if not picked:
            break
        assert len(picked) == 1
        ask(sec, picked, n)
        p = picked[0]
        asked.append(p["a"])
        answer(answers, [placed_line(p["a"], p["b"], (0, 0), n, answer="unsure", data={})])
    assert asked[:2] == [14, 18]  # the fresh pair before asking the unsure one again
    assert len(asked) == 6
    assert sorted(p["status"] for p in answers["pairs"].values()) == ["exhausted", "exhausted"]
    assert pr.status_of(section(stage, answers, groups=(BODY | FRAG,)))["next"].startswith("stuck")


def test_fragments_json_keeps_joins_james_cut(stage):
    frags = {"fragments": {"f001": {"tiles": sorted(BODY), "status": "open"},
                           "f002": {"tiles": sorted(FRAG | {19}), "status": "split (not aligned)"},
                           "f003": {"tiles": sorted(FRAG), "status": "open"}}}
    sec = section(stage, fragments=frags, groups=(BODY, FRAG | {19}))  # the TSV still trusts 19's joins
    assert [len(f) for f in sec.frags] == [12, 7, 1]


def test_no_overlap_and_removed_pairs_are_not_asked_again(stage):
    answers: dict = {}
    sec = section(stage, answers, groups=(BODY | FRAG,))
    first = pr.choose(sec, {})
    ask(sec, first)
    answer(answers, [placed_line(first[0]["a"], 19, (0, 0), 10, answer="no overlap", data={})])
    sec = section(stage, answers, groups=(BODY | FRAG,))
    second = pr.choose(sec, {})
    assert len(second) == 1 and second[0]["a"] != first[0]["a"]
    ask(sec, second, 2)
    answer(answers, [placed_line(second[0]["a"], 19, (0, 0), 11, answer="remove", data={})])
    sec = section(stage, answers, groups=(BODY | FRAG,))
    assert 19 not in sec.tiles and sec.unlinked() == [] and answers["removed"] == [19]


def test_a_version_answer_uses_that_version_and_a_reversed_question_is_negated(stage):
    answers: dict = {}
    sec = section(stage, answers, groups=(BODY | FRAG,))
    picked = pr.choose(sec, {})
    ask(sec, picked)
    a, b = picked[0]["a"], picked[0]["b"]
    answer(answers, [placed_line(a, b, (0, 0), 10, answer="version", data={"label": "stage"})])
    assert answers["pairs"][pr.key(a, b)]["offset"] == list(pr.offset(stage, a, b))
    answer(answers, [placed_line(b, a, (12, 900), 11)])  # an older question that showed them as (b, a)
    assert answers["pairs"][pr.key(a, b)]["offset"] == [-12.0, -900.0]


def test_collect_applies_each_answer_once_and_the_newest_wins(tmp_path, stage):
    answers: dict = {}
    sec = section(stage, answers, groups=(BODY | FRAG,))
    picked = pr.choose(sec, {})
    ask(sec, picked)
    a, b = picked[0]["a"], picked[0]["b"]
    cfg = {"answers": str(tmp_path / "answers.json")}
    pr.save_json(cfg["answers"], answers)
    lines = tmp_path / "answers.jsonl"
    lines.write_text("\n".join(json.dumps(x) for x in [
        placed_line(a, b, (0, 0), 20, answer="unsure", data={}), placed_line(a, b, (3, 4), 21),
        {"id": "q9", "type": "layout_merge", "subject": {"items": ["r1"]}, "answer": "placed", "cursor": 22}]) + "\n")
    pr.collect(cfg, str(lines))
    pr.collect(cfg, str(lines))  # again: nothing new
    pair = pr.load_json(cfg["answers"])["pairs"][pr.key(a, b)]
    assert pair["status"] == "placed" and pair["offset"] == [3.0, 4.0] and pair["tries"] == 1
    assert len(pair["history"]) == 2


def test_offsets_rows_replace_their_own_and_keep_hand_rows(tmp_path):
    from nornir_imageregistration.settings import (
        LoadMosaicOffsets,
        SaveMosaicOffsets,
        TileOffset,
    )
    csv = str(tmp_path / "Translated_Prune_ManualOffsets.csv")
    SaveMosaicOffsets([TileOffset(1, 2, 5.0, 6.0, "by hand"), TileOffset(3, 4, 1.0, 1.0, "pair_rounds q1"),
                       TileOffset(7, 9, 1.0, 1.0, "by hand")], csv)
    answers = {"pairs": {"7|9": {"a": 9, "b": 7, "status": "placed", "offset": [10.0, -900.0], "qid": "q2"},
                         "8|13": {"a": 13, "b": 8, "status": "no_overlap", "qid": "q3"},
                         "3|4": {"a": 3, "b": 4, "status": "unsure", "tries": 1}}}
    cfg = {"answers": str(tmp_path / "answers.json"), "offsets_csv": csv}
    pr.save_json(cfg["answers"], answers)
    pr.offsets(cfg)
    rows = {o.ID: o for o in LoadMosaicOffsets(csv)}
    assert sorted(rows) == [(1, 2), (7, 9), (8, 13)]
    assert rows[(7, 9)].Offset == (-10.0, 900.0)  # asked as 9 -> 7: B's origin in A's frame, negated for 7 -> 9
    assert rows[(8, 13)].IsNoOverlap and rows[(8, 13)].Comment == "no overlap pair_rounds q3"


def write_csv(path: str, rows: list[tuple]) -> None:
    """A ManualOffsets CSV of (A, B, Y, X, comment) rows; Y, X None for "nan nan"."""
    from nornir_imageregistration.settings import SaveMosaicOffsets, TileOffset
    SaveMosaicOffsets([TileOffset(a, b, y, x, c) for a, b, y, x, c in rows], path)


def test_csv_rows_count_as_answers_and_a_cut_pair_is_never_asked(tmp_path, stage):
    csv = str(tmp_path / "Translated_Prune_ManualOffsets.csv")
    off = lambda a, b: pr.offset(stage, a, b) + (5, -3)
    write_csv(csv, [(2, 3, *off(2, 3), "James q000636"), (17, 18, *off(17, 18), "James q000637"),
                    (14, 19, None, None, "cut by James q000700")])
    answers: dict = {"pairs": {}}
    assert pr.add_csv_pairs(answers, csv) == 3
    p = answers["pairs"]
    assert p["2|3"] == {"a": 2, "b": 3, "source": "csv", "comment": "James q000636", "status": "placed",
                        "offset": [float(v) for v in off(2, 3)], "qid": "q000636"}
    assert p["14|19"]["status"] == "cut" and p["14|19"]["comment"] == "cut by James q000700"
    sec = section(stage, answers)
    b = sec.boundaries[(0, 1)]
    assert b["settled"] and b["independent"] == 2  # the two placed rows link the fragment to the body
    assert sec.linked_tiles() == 19
    picked = pr.choose(sec, {})
    assert [(q["a"], q["b"]) for q in picked] == [(18, 19)]  # 14|19 is cut, 2|3 and 17|18 are answered


def test_answers_in_the_file_win_over_csv_rows_and_csv_rows_are_not_saved(tmp_path, stage):
    csv = str(tmp_path / "offsets.csv")
    write_csv(csv, [(2, 3, 0.0, 900.0, "pair_rounds q5"), (7, 8, None, None, "no overlap by hand")])
    answers = {"pairs": {"2|3": {"a": 2, "b": 3, "status": "asked"}}}
    assert pr.add_csv_pairs(answers, csv) == 1
    assert answers["pairs"]["2|3"] == {"a": 2, "b": 3, "status": "asked"}
    assert answers["pairs"]["7|8"]["status"] == "no_overlap"
    assert list(pr.without_csv(answers)["pairs"]) == ["2|3"]


def test_a_scattered_cut_leaves_the_fragment_whole(tmp_path, stage, capsys):
    # breakdown.py's rule: a cut that does not disconnect the fragment leaves it one fragment (its nan row drops the
    # offset in Translate); isolating a tile would only make the planner ask James about it
    csv = str(tmp_path / "offsets.csv")
    write_csv(csv, [(6, 7, None, None, "# cut by James q000701")])
    answers: dict = {"pairs": {}}
    pr.add_csv_pairs(answers, csv)
    assert answers["pairs"]["6|7"]["status"] == "cut"
    sec = section(stage, answers, groups=(BODY | FRAG,))
    assert [len(f) for f in sec.frags] == [19, 1] and sec.owner[6] == sec.owner[7]
    assert "stays one fragment" in capsys.readouterr().out
    assert [q["b"] for q in pr.choose(sec, {})] == [19]  # only the loose tile is asked about


def test_a_cut_line_across_a_fragment_splits_it_and_cut_pairs_are_never_asked(tmp_path, stage):
    csv = str(tmp_path / "offsets.csv")
    line = [(2, 3), (7, 8), (12, 13), (17, 18)]  # every link between columns 2 and 3
    write_csv(csv, [(a, b, None, None, f"cut by James q00070{i}") for i, (a, b) in enumerate(line)])
    answers: dict = {"pairs": {}}
    pr.add_csv_pairs(answers, csv)
    asked = set()
    for n in range(1, 20):
        sec = section(stage, answers, groups=(BODY | FRAG,))
        assert [len(f) for f in sec.frags] == [12, 7, 1]
        picked = pr.choose(sec, {})
        if not picked:
            break
        asked |= {pr.key(q["a"], q["b"]) for q in picked}
        ask(sec, picked, n)
        answer(answers, [placed_line(q["a"], q["b"], (0, 0), 100 * n + i, answer="unsure", data={})
                         for i, q in enumerate(picked)])
    assert asked and not asked & {pr.key(a, b) for a, b in line}
    assert sec.linked_tiles() == 12  # a cut pair never links


def test_offsets_twice_keeps_csv_rows_as_they_are_and_adds_answers_once(tmp_path, stage):
    from nornir_imageregistration.settings import LoadMosaicOffsets
    csv = str(tmp_path / "offsets.csv")
    write_csv(csv, [(2, 3, 5.0, 905.0, "James q000636"), (14, 19, None, None, "cut by James q000700")])
    answers: dict = {"pairs": {"7|8": {"a": 7, "b": 8, "status": "placed", "offset": [1.0, 899.0], "qid": "q10"}}}
    pr.add_csv_pairs(answers, csv)  # as plan loads them; even saved, csv pairs are not written again
    cfg = {"answers": str(tmp_path / "answers.json"), "offsets_csv": csv}
    pr.save_json(cfg["answers"], answers)
    pr.offsets(cfg)
    first = Path(csv).read_text(encoding="utf-8")
    pr.offsets(cfg)
    assert Path(csv).read_text(encoding="utf-8") == first
    rows = LoadMosaicOffsets(csv)
    assert [o.ID for o in rows] == [(2, 3), (7, 8), (14, 19)]
    by_id = {o.ID: o for o in rows}
    assert by_id[(2, 3)].Comment == "James q000636" and by_id[(2, 3)].Offset == (5.0, 905.0)
    assert by_id[(14, 19)].IsNoOverlap and by_id[(14, 19)].Comment == "cut by James q000700"
    assert by_id[(7, 8)].Comment == "pair_rounds q10"


class TestSignEndToEnd:
    """An answer (B's image origin in A's image frame) -> answers file -> ManualOffsets.csv -> translate places the
    two tiles' FixedBoundingBoxes exactly that far apart, from a layout where the column started 4,000 px away."""
    TILE, STEP, N, FAR = 128, 96, 3, 4000.0

    def true_origin(self, t: int) -> np.ndarray:
        return np.array(divmod(t, self.N), dtype=float) * self.STEP

    def tileset(self, tmp_path, moved: bool = True):
        import nornir_imageregistration
        import nornir_imageregistration.transforms.factory as tfactory
        import scipy.ndimage
        from PIL import Image
        size = self.STEP * (self.N - 1) + self.TILE
        tex = scipy.ndimage.gaussian_filter(np.random.default_rng(7).random((size, size)), 2.0)
        tex = (tex - tex.min()) / (tex.max() - tex.min())
        paths, transforms = [], []
        shape = np.array((self.TILE, self.TILE))
        for t in range(self.N * self.N):
            y, x = self.true_origin(t).astype(int)
            path = str(tmp_path / f"{t:03d}.png")
            Image.fromarray((tex[y:y + self.TILE, x:x + self.TILE] * 255).astype(np.uint8)).save(path)
            paths.append(path)
            start = self.true_origin(t) + ((self.FAR, 0) if moved and t % self.N == self.N - 1 else 0)  # right column
            transforms.append(tfactory.CreateRigidTransform(target_image_shape=shape, source_image_shape=shape,
                                                            rangle=0, warped_offset=start))
        return nornir_imageregistration.mosaic_tileset.Create(transforms=transforms, imagepaths=paths,
                                                              image_to_source_space_scale=1.0)

    @pytest.mark.parametrize("a,b", [(4, 5), (5, 4)])
    def test_an_answer_places_b_where_its_texture_continues(self, tmp_path, a, b):
        import nornir_imageregistration
        from nornir_imageregistration.settings import LoadMosaicOffsets
        ts = self.tileset(tmp_path)
        stage_path = str(tmp_path / "Stage.mosaic")
        ts.SaveMosaic(stage_path)
        boxes = pr.load_boxes(stage_path, (self.TILE, self.TILE))
        assert np.allclose(pr.offset(boxes, 4, 5), (self.FAR, self.STEP))  # the layout puts 5 far off
        # James drags B until its texture continues A's: B's cut position minus A's
        translate = self.true_origin(b) - self.true_origin(a)
        answers = {"pairs": {pr.key(a, b): {"a": a, "b": b, "status": "asked", "versions": {}}}}
        answer(answers, [placed_line(a, b, translate, 1)])
        cfg = {"answers": str(tmp_path / "answers.json"), "offsets_csv": str(tmp_path / "offsets.csv")}
        pr.save_json(cfg["answers"], answers)
        pr.offsets(cfg)
        settings = nornir_imageregistration.settings.TranslateSettings(
            min_overlap=0.05, max_relax_iterations=50, max_translate_iterations=2, feature_score_threshold=None,
            use_feature_score=False, known_offsets=LoadMosaicOffsets(cfg["offsets_csv"]))
        out = ts.ArrangeTilesWithTranslate(settings)
        origin = lambda t: np.array([out[t].FixedBoundingBox.MinY, out[t].FixedBoundingBox.MinX])
        np.testing.assert_allclose(origin(b) - origin(a), translate, atol=2.0)
        for t in range(9):  # the whole moved column comes back with it
            np.testing.assert_allclose(origin(t) - origin(0), self.true_origin(t), atol=2.0)

    def plan_config(self, tmp_path) -> dict:
        """A pair_rounds config over the moved-column tile set: layout, Stage, crosscheck TSV and question fields."""
        layout_path, stage_path = str(tmp_path / "Translated.mosaic"), str(tmp_path / "Stage.mosaic")
        self.tileset(tmp_path).SaveMosaic(layout_path)
        self.tileset(tmp_path, moved=False).SaveMosaic(stage_path)
        boxes = pr.load_boxes(layout_path, (self.TILE, self.TILE))
        body = {t for t in range(9) if t % self.N < 2}
        tsv = tmp_path / "crosscheck.tsv"
        cols = ["A", "B", "best_ncc", "best_dy", "best_dx", "overlap_frac", "ncc_at_layout", "layout_dy", "layout_dx",
                "stdA", "stdB"]
        rows = [join(a, b, boxes) for a, b in pr.adjacent_pairs(pr.load_boxes(stage_path, (self.TILE, self.TILE)),
                                                                 set(boxes))]
        for r in rows:
            if (r["A"] in body) != (r["B"] in body):  # across the moved column: the true peak, low at the layout
                r["ncc_at_layout"], r["best_dy"], r["best_dx"] = 0.0, r["best_dy"] - self.FAR, r["best_dx"]
        tsv.write_text("\n".join(["\t".join(cols)] + ["\t".join(str(r[c]) for c in cols) for r in rows]) + "\n",
                       encoding="ascii")
        return {"layout": layout_path, "stage": stage_path, "crosscheck": str(tsv), "answers": str(tmp_path / "ans.json"),
                "offsets_csv": str(tmp_path / "offsets.csv"), "out": str(tmp_path / "rounds"), "batch": "t-pairs",
                "questions": {"volume": "T", "section": 1, "project": {"name": "t", "title": "t", "goal": "test"},
                              "tile_image": str(tmp_path / "{tile:03d}.png"), "image_ds": 1}}

    def test_plan_reads_the_offsets_csv(self, tmp_path):
        cfg = self.plan_config(tmp_path)
        step = float(self.STEP)
        write_csv(cfg["offsets_csv"], [(1, 2, 0.0, step, "James q000636"), (4, 5, None, None, "cut by James q000700")])
        spec = pr.load_json(pr.plan(cfg))
        # 1|2 placed (one of the two pairs the boundary needs), 4|5 cut: only 7|8 is left to ask
        assert [(q["a"], q["b"]) for q in spec["questions"]] == [(7, 8)]
        assert sorted(pr.load_json(cfg["answers"])["pairs"]) == ["7|8"]  # csv rows stay in the CSV only
        sec = pr.section_of(cfg)[0]
        assert sec.pairs["1|2"]["source"] == "csv" and sec.pairs["4|5"]["status"] == "cut"
        pr.offsets(cfg)  # 7|8 is only asked: the CSV keeps its two rows, nothing added
        from nornir_imageregistration.settings import LoadMosaicOffsets
        assert [(o.ID, o.Comment) for o in LoadMosaicOffsets(cfg["offsets_csv"])] == \
            [((1, 2), "James q000636"), ((4, 5), "cut by James q000700")]

    def test_plan_writes_a_build_questions_spec(self, tmp_path):
        import review_kit.build_questions as bq
        cfg = self.plan_config(tmp_path)
        spec = pr.load_json(pr.plan(cfg))
        # the moved column {2, 5, 8} is one fragment (its own joins are trusted): two independent pairs to the body,
        # at the two ends of the boundary
        assert sorted((q["a"], q["b"]) for q in spec["questions"]) == [(1, 2), (7, 8)]
        q = next(q for q in spec["questions"] if q["a"] == 1)
        # the layout puts 2 4,000 px from 1 (no overlap), so it is not shown; no TilePyramid, so no phase correlation
        assert [v["label"] for v in q["versions"]] == ["stage"]
        assert q["start"] == {"label": "stage", "offset": [0.0, float(self.STEP)]}
        assert "phase correlation not run" in q["description"]
        assert pr.load_json(cfg["answers"])["rounds"][0]["batch"] == "t-pairs-r01"
        out = bq.build(spec)
        assert len(pr.load_json(os.path.join(out, "batch.json"))["questions"]) == 2


def tall_grid(rows: int, cols: int = 4) -> dict[int, pr.Box]:
    """Stage boxes of a rows x cols capture grid; tile id = row * cols + column."""
    return {r * cols + c: (r * PITCH, c * PITCH, r * PITCH + SIZE, c * PITCH + SIZE)
            for r in range(rows) for c in range(cols)}


def halves(boxes: dict[int, pr.Box], cols: int = 4) -> tuple[set[int], set[int]]:
    """Left and right halves of a tall grid: the body and one fragment, the boundary down the middle."""
    left = {t for t in boxes if t % cols < cols // 2}
    return left, set(boxes) - left


def test_a_long_boundary_gets_evenly_spaced_pairs():
    boxes = tall_grid(20)
    body, frag = halves(boxes)
    sec = section(boxes, groups=(body, frag))
    picked = pr.choose(sec, {})
    assert len(picked) == 5  # one per 4 of the 20 tiles along the boundary
    assert len({t for p in picked for t in (p["a"], p["b"])}) == 10  # no shared tile
    rows = sorted(p["a"] // 4 for p in picked)
    assert rows[0] <= 1 and rows[-1] >= 18  # both ends
    assert min(np.diff(rows)) >= 3  # spread out, not clustered


def test_after_a_placed_pair_moves_a_fragment_the_candidates_overlap_in_the_joined_layout():
    """RC3-v2 1506: a placed pair moved p001 about a tile pitch from Stage; its Stage neighbours along the edge no
    longer overlap, so the next round asks the pairs that overlap with the placed pair applied."""
    boxes = tall_grid(20)
    body, frag = halves(boxes)
    answers: dict = {}
    sec = section(boxes, answers, groups=(body, frag))
    first = pr.choose(sec, {})
    ask(sec, first)
    p = first[0]
    shift = np.array([PITCH, 0.0])  # the fragment sits one row lower than Stage says
    answer(answers, [placed_line(p["a"], p["b"], pr.offset(boxes, p["a"], p["b"]) + shift, 10)] +
           [placed_line(q["a"], q["b"], (0, 0), 11 + i, answer="no overlap", data={}) for i, q in enumerate(first[1:])])
    sec = section(boxes, answers, groups=(body, frag))
    assert sec.boundaries[(0, 1)]["move"].tolist() == shift.tolist()
    again = pr.choose(sec, {})
    assert again and all(q["a"] in body and q["b"] in frag for q in again)
    # body tile a (row r, column 1) now meets fragment tile b one row up (row r - 1, column 2)
    assert all(q["a"] // 4 == q["b"] // 4 + 1 and q["a"] % 4 == 1 and q["b"] % 4 == 2 for q in again)
    spec = pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec, again, 2)
    q = spec["questions"][0]
    assert [v["label"] for v in q["versions"]] == ["stage", "joined", "layout"]  # corners overlap at Stage
    assert q["start"] == {"label": "joined", "offset": [round(float(v), 1) for v in
                                                         pr.offset(boxes, q["a"], q["b"]) + shift]}
    assert "once the placed pairs on this boundary are applied" in q["description"]


def test_a_placed_pair_at_stage_keeps_the_stage_neighbours(stage):
    answers: dict = {}
    sec = section(stage, answers)
    picked = [p for p in pr.choose(sec, {}) if p["b"] in FRAG]
    ask(sec, picked)
    p = picked[0]
    answer(answers, [placed_line(p["a"], p["b"], pr.offset(stage, p["a"], p["b"]), 10)])
    sec = section(stage, answers)
    assert sec.joined and all(np.allclose(sec.joined_offset(a, b), pr.offset(stage, a, b)) for a, b in sec.joined)
    spec = pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec, [{**picked[1], "group": 1}], 2)
    assert spec["questions"][0]["start"]["label"] == "stage"


def test_needed_scales_with_the_boundary_within_limits():
    for n_rows, need in ((3, 2), (9, 2), (16, 4), (40, 6)):
        boxes = tall_grid(n_rows)
        sec = section(boxes, groups=halves(boxes))
        assert sec.needed(0, 1) == need, n_rows


def answer_drift(boxes: dict[int, pr.Box], picked: list[dict], answers: dict, outlier: int | None = None) -> None:
    """Answer every picked pair with a 300 px drift along X from the top row to the bottom (row 15), plus 200 px
    along Y on the pair of picked index outlier."""
    lines = []
    for i, p in enumerate(picked):
        row = p["a"] // 4
        move = np.array([200.0 if i == outlier else 0.0, 300.0 * row / 15])
        lines.append(placed_line(p["a"], p["b"], pr.offset(boxes, p["a"], p["b"]) + move, 100 + i))
    answer(answers, lines)


def test_a_smooth_drift_along_the_boundary_is_settled():
    boxes = tall_grid(16)
    groups = halves(boxes)
    answers: dict = {}
    sec = section(boxes, answers, groups=groups)
    picked = pr.choose(sec, {})
    assert len(picked) == 4
    ask(sec, picked)
    answer_drift(boxes, picked, answers)
    sec = section(boxes, answers, groups=groups)
    b = next(iter(sec.boundaries.values()))
    assert b["agree"] and b["settled"] and b["spread"] < 1.0
    assert sec.linked_tiles() == 64
    assert np.ptp([p["a"] // 4 for p in picked]) == 15  # the pairs span the boundary: 300 px of drift


def test_an_outlier_off_the_trend_is_not_settled_and_gets_one_pair_beside_it():
    boxes = tall_grid(16)
    groups = halves(boxes)
    answers: dict = {}
    sec = section(boxes, answers, groups=groups)
    picked = pr.choose(sec, {})
    order = sorted(range(len(picked)), key=lambda i: picked[i]["a"])
    bad = order[1]  # an interior answer: a plain least-squares residual would be only 140 px
    ask(sec, picked)
    answer_drift(boxes, picked, answers, outlier=bad)
    sec = section(boxes, answers, groups=groups)
    b = next(iter(sec.boundaries.values()))
    assert not b["agree"] and b["spread"] >= 200.0 - 1e-6  # its own leave-one-out residual is the full 200 px
    np.testing.assert_allclose(b["outlier"], sec.centre(picked[bad]["a"], picked[bad]["b"]))
    assert sec.linked_tiles() == 32
    again = pr.choose(sec, {})
    assert len(again) == 1
    used = {t for p in picked for t in (p["a"], p["b"])}
    assert again[0]["a"] not in used and again[0]["b"] not in used
    assert abs(again[0]["a"] // 4 - picked[bad]["a"] // 4) == 1  # beside the outlier


def calibration(thin: tuple[float, float], normal: tuple[float, float]) -> pr.calibrate.Calibration:
    """A calibrated section: uniform peak nulls in a thin (<0.07) and a normal (>=0.07) overlap bin (the trust null
    is the same; the start decision reads only the peak one)."""
    cal = pr.calibrate
    bins = []
    for lo, hi, (a, b) in ((0.0, 0.07, thin), (0.07, math.inf, normal)):
        null = np.linspace(a, b, 400)
        q = float(np.percentile(null, cal.QUANTILE))
        bins.append(cal.Bin(lo, hi, null, np.array([]), q, max(pr.breakdown.MIN_NCC, q)))
    bins[0].threshold = max(bins[0].threshold, bins[1].threshold)
    return cal.Calibration(bins, 800, PITCH, "", bins, "")


NOISY = ((0.2, 0.72), (0.1, 0.4))  # RC3-like: thin strips match at random up to ~0.72


def test_a_strong_peak_far_above_stage_is_the_start():
    s = pr.decide_start(calibration(*NOISY), np.array([10.0, 900.0]), 0.85, 0.11, 0.2)
    assert s.at_peak and s.label == "phase correlation 0.85"
    assert s.threshold == pytest.approx(0.5) and s.margin == pytest.approx(0.397 - 0.25, abs=0.01)


def test_a_weak_peak_starts_at_stage():
    # q000652 (RC3 1506, 654/655): crosscheck peak 0.39; stage (-3604, 0) was the sensible start
    s = pr.decide_start(calibration(*NOISY), np.array([-6998.0, -6252.0]), 0.39, 0.11, 0.35)
    assert not s.at_peak and "below this section's peak threshold 0.50" in s.reason


def test_a_thin_peak_that_beats_stage_only_by_noise_starts_at_stage():
    cal = calibration(*NOISY)
    s = pr.decide_start(cal, np.array([3800.0, 0.0]), 0.80, 0.05, 0.62)
    assert s.peak_ncc >= cal.peak_threshold(0.05)  # it clears the thin bin's threshold...
    assert not s.at_peak and "by less than the section's margin" in s.reason  # ...but leads stage by < p99 - median
    assert s.margin == pytest.approx(0.715 - 0.46, abs=0.01)


def test_the_margin_never_drops_below_the_floor():
    narrow = calibration((0.3, 0.35), (0.3, 0.35))
    assert pr.margin(narrow, 0.11) == pr.MARGIN_FLOOR
    assert pr.margin(pr.calibrate.fixed("no null"), 0.11) == pr.MARGIN_FLOOR
    assert not pr.decide_start(narrow, np.zeros(2), 0.62, 0.11, 0.55).at_peak
    assert pr.decide_start(narrow, np.zeros(2), 0.70, 0.11, 0.55).at_peak


def test_phase_correlation_on_ds16_tiles_finds_the_peak_and_scores_it(tmp_path, monkeypatch):
    import scipy.ndimage
    from PIL import Image
    monkeypatch.delenv("RESCUE_SECTION_DIR", raising=False)
    monkeypatch.delenv("CROSSCHECK_EXTREMA", raising=False)
    level = tmp_path / "Leveled" / "TilePyramid" / "016"
    level.mkdir(parents=True)
    tex = scipy.ndimage.gaussian_filter(np.random.default_rng(5).random((700, 700)), 1.5)
    tex = 1 + 254 * (tex - tex.min()) / (tex.max() - tex.min())
    true = (12, 228)  # ds16 px: B's origin in A's frame, a ~10% overlap as in the capture
    for t, (y, x) in ((0, (200, 200)), (1, (200 + true[0], 200 + true[1]))):
        Image.fromarray(tex[y:y + 255, x:x + 255].astype(np.uint8)).save(level / f"{t:03d}.png")
    images = pr.PairImages({"tile_image": str(tmp_path / "Leveled" / "TilePyramid" / "004" / "{tile:03d}.png")})
    assert images.pattern == str(level / "{tile:03d}.png")
    peak = images.phase_peak(0, 1)
    np.testing.assert_allclose(peak, np.array(true) * 16, atol=16)
    ncc, frac = images.score(0, 1, peak)
    assert ncc > 0.9 and 0.07 < frac < 0.15
    stage = {0: (0.0, 0.0, 4080.0, 4080.0), 1: (0.0, 3200.0, 4080.0, 7280.0)}  # Stage 12 ds16 px off in Y, 28 in X
    s = images.start(calibration(*NOISY), stage, 0, 1)
    assert s.at_peak and s.stage_ncc < s.peak_ncc - s.margin


def test_a_quantmean_crosscheck_runs_phase_correlation_on_its_ds4_tiles(tmp_path, monkeypatch):
    """The TSV's ds column (4 for QuantMean) picks the level pair_rounds reads; overlap_frac keeps its unit."""
    import scipy.ndimage
    from PIL import Image

    import prepass_quantmean as pq
    import rescue_images
    tex = scipy.ndimage.gaussian_filter(np.random.default_rng(6).random((1800, 2400)), 6.0)
    codes = np.rint(200 * (tex - tex.min()) / (tex.max() - tex.min())).astype(np.uint8)
    level = tmp_path / "QuantMean" / "TilePyramid" / "004"
    level.mkdir(parents=True)
    true = (48, 640)  # full-res: B's origin in A's frame
    for t, (y, x) in ((0, (0, 0)), (1, true)):
        out, info = pq.encode(codes[y:y + 1600, x:x + 1600], 4, 256, 255)
        Image.fromarray(out).save(level / f"{t:03d}.png", pnginfo=info)
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(tmp_path))
    monkeypatch.setenv("RESCUE_FILTER", "QuantMean")
    monkeypatch.delenv("CROSSCHECK_EXTREMA", raising=False)
    rescue_images.score_ds.cache_clear()
    assert rescue_images.score_ds(str(tmp_path)) == 4
    rescue_images.score_ds.cache_clear()
    assert pr.crosscheck_ds([{"A": 0, "B": 1, "ds": 4.0}]) == 4 and pr.crosscheck_ds([{"A": 0, "B": 1}]) == 16
    images = pr.PairImages({"tile_image": ""}, 4)
    assert images.pattern == str(level / "{tile:03d}.png")
    a = images.tile(0)[0]
    assert a.max() > 255 and len(np.unique(a)) > 255  # stored means, not clipped to 255
    peak = images.phase_peak(0, 1)
    np.testing.assert_allclose(peak, true, atol=4)
    ncc, frac = images.score(0, 1, peak)
    assert ncc > 0.99 and frac == pytest.approx((1600 - 48) * (1600 - 640) / 4080 ** 2, rel=0.02)


# --- answer history (James, 2026-12-08; RC3-v2 1506: q000590, q000591, q000467 never became rows) ---------------

def history_1506(log: list | None = None, with_open: bool = False) -> pr.History:
    """The sample history: the two 1506 piece batches and later answers, served in pages of 5; with_open, also the
    questions open on 2026-12-08 (RC3's re-asks of q000467's pairs among them)."""
    doc = json.loads(HISTORY_1506.read_text(encoding="utf-8"))
    return pr.History("RC3", 1506, fake_service(doc["answers"], doc["questions"], log=log,
                                                open_questions=doc["open"] if with_open else ()))


def boxes_at(cells: dict[int, tuple[float, float]], shift: dict[int, tuple[float, float]] | None = None) -> dict:
    """Tile boxes at grid cells (row, col), each tile moved by shift[t] full-res px when given."""
    out = {}
    for t, (r, c) in cells.items():
        dy, dx = (shift or {}).get(t, (0.0, 0.0))
        out[t] = (r * PITCH + dy, c * PITCH + dx, r * PITCH + SIZE + dy, c * PITCH + SIZE + dx)
    return out


# where the tiles of the 1506 sample truly sit (made up; only their neighbours matter)
P09 = {464, 465, 466, 467, 468, 498, 499, 500, 501}  # q000467's piece: placed, moved (-4150, 293)
MOVE_467 = (-4150.0, 293.0)
MOVE_590 = (2.0, -48.0)                                # q000590's piece02 (621, 652 here) placed, moved (2, -48)
TRUE_1506 = {497: (1, 0), 464: (1, 1), 465: (1, 2), 466: (1, 3), 467: (1, 4), 468: (1, 5), 30: (0, 3),
             498: (2, 1), 499: (2, 2), 500: (2, 3), 501: (2, 4), 533: (3, 3),
             651: (5, 0), 652: (5, 1), 621: (6, 1), 622: (6, 2)}


def layouts_1506() -> tuple[dict, Callable]:
    """The current layout (q000467's piece where he put it, piece02 2,000 px off) and the questions' layouts."""
    current = boxes_at(TRUE_1506, {652: (2000.0, 0.0), 621: (2000.0, 0.0)})
    grid = boxes_at(TRUE_1506, {t: (-MOVE_467[0], -MOVE_467[1]) for t in P09})   # before his move
    pieces = boxes_at(TRUE_1506, {t: (-MOVE_590[0], -MOVE_590[1]) for t in (652, 621)})
    named = {"Grid_Cel128_Mes8_Mes8_Thr0.25_it10_sp4.mosaic": grid, "Translated_Pieces.mosaic": pieces}
    return current, named.get


def guard_1506(tmp_path, answers: dict, log: list | None = None) -> pr.HistoryGuard:
    current, boxes_of = layouts_1506()
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "answers.json"), "layout": str(tmp_path / "T.mosaic")}
    return pr.guard_history(cfg, answers, current, [], history_1506(log), boxes_of)


def test_history_pages_and_keeps_the_sections_latest_answers():
    log: list = []
    h = history_1506(log)
    assert [p for p in log if p.startswith("/api/answers")] == [f"/api/answers?since={c}" for c in
                                                                 (0, 184, 287, 516, 703)]
    assert len(h.latest) == 19 and h.latest[0]["id"] == "q000462"
    assert [p for p in log if p.startswith("/api/questions?")] == ["/api/questions?status=open&volume=RC3"]
    assert pr.History("RC2", 1506, fake_service(json.loads(HISTORY_1506.read_text())["answers"], {})).latest == []


def test_pairs_rc3_withdrew_across_his_piece_edges_are_answered(tmp_path):
    answers: dict = {"pairs": {}}
    guard = guard_1506(tmp_path, answers)
    doc = json.loads(HISTORY_1506.read_text(encoding="utf-8"))
    for a, b in doc["withdrawn_r06"]:
        assert guard.covers(a, b), (a, b)
    assert "q000467" in guard.covers(533, 500) and "q000590" in guard.covers(652, 651)
    assert "q000468" in guard.covers(668, 667)  # piece10, placed at its start
    assert guard.covers(386, 407) == []        # crosses no piece he placed, never answered
    assert guard.covers(464, 465) == []        # inside a piece
    assert guard.covers(436, 437) == ["q000591"] and guard.covers(504, 505) == []  # q000465 was unsure


def test_history_answers_missing_from_the_csv_are_carried_and_a_conflict_is_held(tmp_path, capsys):
    answers: dict = {"pairs": {}}
    log: list = []
    guard = guard_1506(tmp_path, answers, log)
    p = answers["pairs"]
    # q000467: his piece placement becomes the rows across its edge on its own layout, here 497|464, 30|466, 500|533
    rows = {k: v["offset"] for k, v in p.items() if v["qid"] == "q000467"}
    assert sorted(rows) == ["30|466", "464|497", "500|533"]
    assert rows["464|497"] == [0.0, -PITCH] and p["464|497"]["a"] == 464 and p["464|497"]["source"] == "history"
    # direct pair answers: placed, version (offset from the question's payload) and no overlap
    assert p["621|622"]["offset"] == [-4031.0, -737.0] and p["621|622"]["qid"] == "q000771"
    assert p["487|488"]["offset"] == [-1048.4, 1415.9] and p["654|655"]["status"] == "no_overlap"
    assert guard.carried == {"placed": 7, "no_overlap": 2}  # q000844 (736|705) is the second no overlap
    # q000590 puts piece02 2,000 px from the current layout, and later answers sit on its tiles
    assert [(h["qid"], h["newer"]) for h in guard.held] == [("q000590", ["q000652", "q000771", "q000844",
                                                                         "q000951"])]
    assert h_rows(p, "q000590") == [] and guard.covers(652, 651)
    assert not any("q000771" in path or "q000652" in path for path in log)  # placed / no overlap: no payload fetch
    # offsets writes the carried pairs as rows
    from nornir_imageregistration.settings import LoadMosaicOffsets
    cfg = {"answers": str(tmp_path / "answers.json"), "offsets_csv": str(tmp_path / "offsets.csv")}
    pr.save_json(cfg["answers"], answers)
    pr.offsets(cfg)
    by_id = {o.ID: o for o in LoadMosaicOffsets(cfg["offsets_csv"])}
    assert by_id[(464, 497)].Comment == "pair_rounds history q000467" and by_id[(654, 655)].IsNoOverlap
    # a second run carries nothing new
    again = guard_1506(tmp_path, answers)
    assert sum(again.carried.values()) == 0
    assert "q000591 (s1506_piece06d): none of its tiles is in its layout" in capsys.readouterr().out


def h_rows(pairs: dict, qid: str) -> list[str]:
    return sorted(k for k, v in pairs.items() if v.get("qid") == qid)


def test_rows_already_in_the_csv_are_not_carried_and_his_pairs_are_never_asked(tmp_path):
    answers: dict = {"pairs": {}}
    csv = str(tmp_path / "offsets.csv")
    write_csv(csv, [(497, 464, 0.0, 905.0, "James q000467 by hand"), (621, 622, -4000.0, -700.0, "James q000771")])
    pr.add_csv_pairs(answers, csv)
    guard = guard_1506(tmp_path, answers)
    # applied in part: its rows missing from the CSV are checked one by one, and carried when nothing newer contradicts
    assert h_rows(answers["pairs"], "q000467") == ["30|466", "464|497", "500|533"]
    assert answers["pairs"]["464|497"]["source"] == "csv"
    assert answers["pairs"]["621|622"]["source"] == "csv"
    current, _ = layouts_1506()
    stage = boxes_at(TRUE_1506)
    joins = [join(a, b, stage) for a, b in pr.adjacent_pairs(stage, set(stage)) if (a in P09) == (b in P09)]
    sec = pr.Section(current, stage, joins, None, answers, guard)
    for a, b in ((497, 464), (466, 30), (500, 533), (652, 651)):
        assert sec.askable(a, b) is None
    assert sec.askable(651, 622) == 0  # neither tile is in a piece he placed, and the pair was never answered


def test_a_piece_without_a_tile_list_warns_and_blocks_pairs_touching_its_items(tmp_path, capsys):
    items = ["s1_piece"] + [f"tile {t}" for t in range(100, 130)]  # 31 items: cut at the old cap
    q = {"id": "q9", "type": "image_overlap", "subject": {"volume": "V", "sections": [1], "items": items,
                                                         "transform": {"name": "L.mosaic"}},
         "payload": {"a": {"image": "a", "ds": 8}, "b": {"image": "b", "ds": 8}, "start": {"translate": [0, 0]}}}
    ans = {**q, "answer": "placed", "cursor": 3, "data": {"transform": {"translate": [5, 5]}}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    guard = pr.guard_history(cfg, {"pairs": {}}, {}, [], pr.History("V", 1, fake_service([ans], {"q9": q})),
                             lambda name: None)
    assert "q9 (s1_piece): no tile list" in capsys.readouterr().out
    assert guard.covers(100, 5) == ["q9"] and guard.covers(1, 2) == []
    # an apply record (RC3's piece_moves.json) gives the full list
    pr.save_json(str(tmp_path / "piece_moves.json"), {"moves": [{"from": "q9", "tiles": list(range(100, 140))}]})
    guard = pr.guard_history(cfg, {"pairs": {}}, {}, [], pr.History("V", 1, fake_service([ans], {"q9": q})),
                             lambda name: None)
    assert guard.covers(139, 140) == ["q9"] and guard.covers(100, 101) == []
    assert not any("no tile list" in w for w in guard.warnings)
    # a section-pair (.stos) question about the section is not about its mosaic's tiles (q000636, 1506-1504)
    stos = {**ans, "id": "q10", "subject": {**q["subject"], "transform": {"kind": "stos", "name": "1-0.stos"}}}
    guard = pr.guard_history(cfg, {"pairs": {}}, {}, [], pr.History("V", 1, fake_service([stos], {})),
                             lambda name: None)
    assert guard.placements == [] and guard.covers(100, 5) == []


def test_a_layout_merge_answer_answers_pairs_across_its_pieces_and_carries_its_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_SECTION_DIR", str(tmp_path))
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    stage = grid()
    body, piece = sorted(BODY), sorted(FRAG)
    layout = {t: (y0, x0 + 3000, y1, x1 + 3000) if t in FRAG else (y0, x0, y1, x1)
              for t, (y0, x0, y1, x1) in stage.items()}
    origin = lambda tiles, boxes: [min(boxes[t][0] for t in tiles), min(boxes[t][1] for t in tiles)]
    q = {"id": "q50", "type": "layout_merge",
         "subject": {"volume": "V", "sections": [1], "items": ["r1", "body", "p1"], "transform": {"name": "L.mosaic"}},
         "payload": {"pieces": [{"label": "body", "tiles": body, "fixed": True, "start": origin(body, layout),
                                 "layout_origin": origin(body, layout)},
                                {"label": "p1", "tiles": piece, "start": origin(piece, layout),
                                 "layout_origin": origin(piece, layout)}]}}
    ans = {**q, "answer": "placed", "cursor": 7,
           "data": {"pieces": {"body": origin(body, layout), "p1": origin(piece, stage)}, "moved": ["p1"]}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    answers: dict = {"pairs": {}}
    guard = pr.guard_history(cfg, answers, stage, [], pr.History("V", 1, fake_service([ans], {"q50": q})),
                             {"L.mosaic": layout}.get)
    assert guard.covers(2, 3) == ["q50"] and guard.covers(3, 19) == [] and guard.covers(0, 1) == []
    rows = {k: v["offset"] for k, v in answers["pairs"].items()}
    assert sorted(rows) == ["12|13", "17|18", "2|3", "7|8"]
    assert all(np.allclose(v, pr.offset(stage, *map(int, k.split("|")))) for k, v in rows.items())
    assert guard.held == []  # the current layout (here Stage) agrees with his placement


def test_a_pair_whose_tiles_were_reimported_is_asked_again_from_his_offset(stage):
    joins = joins_for([BODY | FRAG], stage)
    earlier = pr.offset(stage, 14, 19) + (7, -4)
    answers: dict = {"pairs": {
        "14|19": {"a": 14, "b": 19, "status": "placed", "offset": [float(v) for v in earlier], "qid": "q5",
                  "images": pr.image_sig({14: 10.0, 19: 10.0}, 16, 14, 19)},
        "18|19": {"a": 18, "b": 19, "status": "no_overlap", "qid": "q6"}}}
    # the crosscheck after the reimport: tile 19's std changed (an untrusted row, so 19 stays loose)
    joins += [join(14, 19, stage) | {"best_ncc": 0.1, "ncc_at_layout": 0.1, "stdA": 10.0, "stdB": 12.5}]
    guard = pr.HistoryGuard("test")
    pr.check_reimport(answers, pr.tile_stds(joins), 16, guard)
    assert guard.reimport == ["14|19"] and answers["pairs"]["14|19"]["status"] == "reimport"
    assert "images" in answers["pairs"]["18|19"]  # a baseline for next time
    sec = pr.Section(stage, stage, joins, None, answers, guard)
    picked = pr.choose(sec, {})
    assert [(q["a"], q["b"]) for q in picked] == [(14, 19)]
    rows_before = [(o.ID, o.Offset) for o in pr.offset_rows(answers)]
    spec = pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec, picked, 1)
    q = spec["questions"][0]
    assert q["start"] == {"label": pr.EARLIER, "offset": [round(float(v), 1) for v in earlier]}
    assert "Re-asked after reimport, starting from your earlier offset" in q["description"]
    assert [(o.ID, o.Offset) for o in pr.offset_rows(answers)] == rows_before  # his row stays until he answers
    assert (14, 19) in [o.ID for o in pr.offset_rows(answers)]


def test_the_same_std_under_another_filter_is_not_a_reimport(monkeypatch):
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    old = pr.image_sig({1: 10.0, 2: 10.0}, 16, 1, 2)
    monkeypatch.setenv("RESCUE_FILTER", "QuantMean")
    assert not pr.reimported(old, pr.image_sig({1: 30.0, 2: 10.0}, 16, 1, 2))
    monkeypatch.setenv("RESCUE_FILTER", "Leveled")
    assert pr.reimported(old, pr.image_sig({1: 10.5, 2: 10.0}, 16, 1, 2))
    assert not pr.reimported(old, pr.image_sig({1: 10.1, 2: 10.0}, 16, 1, 2))


def test_piece_edge_rows_far_from_the_layout_under_newer_answers_are_held_pair_by_pair(tmp_path):
    """RC3-v2 1506 q000590: piece02 agrees with the current layout as a whole, but 7 of its edge pairs are 0.6-5.4 kpx
    off, with newer answers (q000844, q000951, q001131) on their tiles: those pairs are held, the rest carried."""
    edge = json.loads(HISTORY_1506.read_text(encoding="utf-8"))["q590_edge"]
    cells = {int(t): tuple(c) for t, c in edge["cells"].items()}
    shift = {int(t): tuple(s) for t, s in edge["current_shift"].items()}
    piece02 = {652, 621, 703, 734, 735, 736, 766}
    current = boxes_at(cells, shift)
    pieces = boxes_at(cells, {t: (-MOVE_590[0], -MOVE_590[1]) for t in piece02})  # before his move
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "answers.json"), "layout": str(tmp_path / "T.mosaic")}
    answers: dict = {"pairs": {}}
    guard = pr.guard_history(cfg, answers, current, [], history_1506(), {"Translated_Pieces.mosaic": pieces}.get)
    assert guard.held == []  # as a whole the piece agrees (the per-pair moves cancel in the median)
    held = {h["pair"]: h for h in guard.held_pairs if h["qid"] == "q000590"}
    assert {pr.key(a, b) for a, b in edge["held_pairs"]} <= set(held)
    assert 600 <= min(h["off_layout_px"] for h in held.values()) and max(h["off_layout_px"] for h in held.values()) <= 5400
    # q001131 removed 641 (frames ["a"] of 641|642), not 642: 642|703 is held under its newer answer
    assert "q000951" in held["703|704"]["newer"] and "q001131" in held["642|703"]["newer"]
    assert "q000844" in held["736|737"]["newer"]
    from_590 = h_rows(answers["pairs"], "q000590")
    assert from_590 == ["651|652"] and not set(held) & set(answers["pairs"])  # 621|622 is q000771's, newer
    assert guard.covers(703, 704) == ["q000590"]  # held: not carried, and still not asked
    sec = SimpleNamespace(candidates=[], pairs={}, adjacent=[], tiles=set(cells))  # the Section fields it reads
    lines = "\n".join(pr.history_lines(guard, sec))
    assert "held for James: 703|704 from q000590" in lines
    assert "edge 641|642 of q000590" not in lines  # not across piece02's edge
    assert "edge 703|704 of q000590 s1506_piece02: held: " in lines
    assert ("edge 651|652 of q000590 s1506_piece02: carried (0 px off the current layout); not a candidate: not "
            "Stage neighbours") in lines


def test_an_open_reask_supersedes_the_history_and_open_pairs_wait(tmp_path):
    answers: dict = {"pairs": {}}
    guard_1506(tmp_path, answers)  # an earlier run, before RC3 re-asked q000467's pairs, carried its rows
    assert h_rows(answers["pairs"], "q000467") == ["30|466", "464|497", "500|533"]
    current, boxes_of = layouts_1506()
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "answers.json"), "layout": str(tmp_path / "T.mosaic")}
    guard = pr.guard_history(cfg, answers, current, [], history_1506(with_open=True), boxes_of)
    # q001230-q001232 (batch rc3v2-pairs-1506-r06-q467) re-ask q000467's pairs one by one: those pairs wait (here
    # they are all of its rows), and the rows the earlier run carried come back out; q001156 names no pair, so it
    # supersedes the layout_merge q000951 as a whole
    assert guard.superseded == {"q000951": ["q001156"]}
    assert {e["pair"]: e["decision"] for e in guard.edges if e["qid"] == "q000467"}["500|533"].startswith(
        "waiting on q001230")
    assert h_rows(answers["pairs"], "q000467") == [] and sorted(guard.uncarried) == ["30|466", "464|497", "500|533"]
    assert sum(guard.carried.values()) == 0
    # a pair an open question asks waits on it: neither carried nor asked
    assert guard.waiting == {"500|533": "q001230", "464|497": "q001231", "30|466": "q001232", "672|702": "q001183"}
    assert guard.covers(702, 672)[0] == "waiting on q001183"
    stage = boxes_at(TRUE_1506)
    sec = pr.Section(current, stage, [join(a, b, stage) for a, b in pr.adjacent_pairs(stage, set(stage))],
                     None, answers, guard)
    assert sec.askable(533, 500) is None and sec.askable(702, 672) is None
    assert pr.refers_to({"batch": "rc3v2-pairs-1506-r06-q467"}, "q000467")
    assert not pr.refers_to({"batch": "rc3v2-pairs-1506-r06-q4670"}, "q000467")
    assert not pr.refers_to({"description": "Replaces q001189."}, "q000467")


HELD_252 = "offsets don't fit each other; James decides (Dispatcher #252, 2026-12-08). Do not carry or re-ask."


def test_a_pair_held_in_the_answers_file_is_neither_carried_nor_asked(tmp_path):
    """RC3's mark (1506, 703|704 and 737|766): status "asked" with a "held" reason; tries 0, round null, no history."""
    edge = json.loads(HISTORY_1506.read_text(encoding="utf-8"))["q590_edge"]
    cells = {int(t): tuple(c) for t, c in edge["cells"].items()}
    piece02 = {652, 621, 703, 734, 735, 736, 766}
    pieces = boxes_at(cells, {t: (-MOVE_590[0], -MOVE_590[1]) for t in piece02})
    held = {"a": 703, "b": 704, "status": "asked", "tries": 0, "round": None, "history": [], "held": HELD_252}
    answers: dict = {"pairs": {"703|704": dict(held)}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "answers.json"), "layout": str(tmp_path / "T.mosaic")}
    guard = pr.guard_history(cfg, answers, boxes_at(cells), [], history_1506(),
                             {"Translated_Pieces.mosaic": pieces}.get)
    assert answers["pairs"]["703|704"] == held and guard.held_file == ["703|704"]
    assert "703|704" not in {h["pair"] for h in guard.held_pairs}
    assert pr.Section.askable(SimpleNamespace(pairs=answers["pairs"], guard=None), 703, 704) is None
    sec = SimpleNamespace(candidates=[(703, 704)], pairs=answers["pairs"], adjacent=[(703, 704)], tiles=set(cells))
    lines = "\n".join(pr.history_lines(guard, sec))
    assert f"edge 703|704 of q000590 s1506_piece02: held (answers file): {HELD_252}" in lines
    assert "1 pairs held in the answers file" in lines


AT_6 = "2026-12-01T12:00:00Z"   # his "no overlap" on 18|19 (q6)
BEFORE = pr.datetime(2026, 11, 30, tzinfo=pr.UTC).timestamp()
AFTER = pr.datetime(2026, 12, 8, tzinfo=pr.UTC).timestamp()


def no_overlap_section(stage, layout, ncc: float) -> pr.Section:
    """Tile 19 (loose) with James's "no overlap" to 18 in q6, and a crosscheck row for 18|19 at the layout."""
    answers: dict = {"pairs": {"18|19": {"a": 18, "b": 19, "status": "no_overlap", "qid": "q6", "source": "csv"}}}
    joins = joins_for([BODY | FRAG], layout) + [join(18, 19, layout) | {"ncc_at_layout": ncc, "best_ncc": ncc}]
    guard = pr.HistoryGuard("test", at_of={6: AT_6})
    return pr.Section(layout, stage, joins, None, answers, guard)


def test_a_no_overlap_stays_without_a_newer_layout_overlap(stage):
    sec = no_overlap_section(stage, stage, 0.9)
    pr.check_no_overlap(sec, sec.guard, BEFORE)  # the layout is older than his answer
    assert sec.pairs["18|19"]["status"] == "no_overlap" and sec.guard.contradicted == []
    apart = {**stage, 19: tuple(v + 5000.0 for v in stage[19])}
    sec = no_overlap_section(stage, apart, 0.9)
    pr.check_no_overlap(sec, sec.guard, AFTER)  # newer, but the layout keeps them apart
    assert sec.pairs["18|19"]["status"] == "no_overlap" and sec.guard.contradicted == []
    assert [o.ID for o in pr.offset_rows({"pairs": {k: {**p, "source": "x"} for k, p in sec.pairs.items()}})] == \
        [(18, 19)]


def test_a_no_overlap_whose_newer_layout_overlap_fails_the_ncc_is_kept(stage):
    sec = no_overlap_section(stage, stage, 0.1)
    pr.check_no_overlap(sec, sec.guard, AFTER)
    assert sec.pairs["18|19"]["status"] == "no_overlap" and sec.guard.contradicted == []
    assert sec.askable(18, 19) is None


def test_a_no_overlap_a_newer_layout_overlaps_with_matching_texture_is_reasked(stage):
    sec = no_overlap_section(stage, stage, 0.9)
    pr.check_no_overlap(sec, sec.guard, AFTER)
    assert sec.guard.contradicted == ["18|19"] and sec.askable(18, 19) == 0
    picked = pr.choose(sec, {})
    assert (18, 19) in [(p["a"], p["b"]) for p in picked]
    spec = pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec, [p for p in picked if p["b"] == 19], 1)
    q = next(q for q in spec["questions"] if (q["a"], q["b"]) == (18, 19))
    assert q["start"]["label"] == "layout"
    assert ("You answered no overlap in q6; the relaxed layout overlaps them by 1000 x 100 px and the texture "
            "matches (NCC 0.90)") in q["description"]
    # his "no overlap" row stays until he answers again
    rows = pr.offset_rows({"pairs": sec.pairs})
    assert [(o.ID, math.isnan(o.Y)) for o in rows if o.ID == (18, 19)] == [((18, 19), True)]


def test_a_piece_no_overlap_covers_its_stage_edge_pairs_except_one_answered_later(tmp_path, stage):
    piece = sorted(FRAG)
    q = {"id": "q000020", "type": "image_overlap",
         "subject": {"volume": "V", "sections": [1], "items": ["s1_piece"] + [f"tile {t}" for t in piece]},
         "payload": {"b": {"tiles": piece}}}
    ans = {**q, "answer": "no overlap", "cursor": 5, "at": AT_6, "data": {}}
    later = {**placed_line(2, 3, pr.offset(stage, 2, 3), 6), "subject": {"volume": "V", "sections": [1],
                                                                         "items": ["tile 2", "tile 3"]}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    answers: dict = {"pairs": {}}
    guard = pr.guard_history(cfg, answers, stage, [], pr.History("V", 1, fake_service([ans, later], {"q000020": q})),
                             lambda name: None, stage)
    edge = sorted(pr.key(a, b) for a, b in pr.adjacent_pairs(stage, set(stage)) if (a in FRAG) != (b in FRAG))
    nan_rows = sorted(k for k, p in answers["pairs"].items() if p["qid"] == "q000020")
    assert "2|3" in edge and nan_rows == [k for k in edge if k != "2|3"]
    assert all(answers["pairs"][k]["status"] == "no_overlap" for k in nan_rows)
    assert answers["pairs"]["2|3"]["status"] == "placed" and answers["pairs"]["2|3"]["qid"] == "q000006"
    assert guard.carried["no_overlap"] == len(nan_rows)
    decided = {e["pair"]: e["decision"] for e in guard.edges}
    assert decided["2|3"] == "not carried: James placed it (q000006); a placement wins over no overlap"
    assert decided[nan_rows[0]] == "carried, no overlap"
    rows = {o.ID: o for o in pr.offset_rows(answers)}
    first = tuple(int(t) for t in nan_rows[0].split("|"))
    assert math.isnan(rows[first].Y) and "no overlap pair_rounds history q000020" in rows[first].Comment


def test_a_no_overlap_reask_of_some_pairs_keeps_the_rest_of_the_piece(tmp_path, stage):
    """RC3-v2 1506: q001238-q001240 re-ask 3 pairs of q000462's piece "no overlap" (payload a/b, two tile items, the
    qid in the description); only those wait, the rest of q000462 is carried."""
    piece = sorted(FRAG)
    q = {"id": "q000462", "type": "image_overlap",
         "subject": {"volume": "V", "sections": [1], "items": ["s1_piece"] + [f"tile {t}" for t in piece]},
         "payload": {"b": {"tiles": piece}}}
    ans = {**q, "answer": "no overlap", "cursor": 5, "at": AT_6, "data": {}}
    reask = {"id": "q001238", "type": "image_overlap", "status": "open", "batch": "rc3v2-noov-reask-1-20261208",
             "subject": {"volume": "V", "sections": [1], "items": ["tile 2", "tile 3"],
                         "transform": {"kind": "mosaic", "name": "T.mosaic"}},
             "payload": {"a": {"label": "tile 2"}, "b": {"label": "tile 3"}},
             "description": 'Asked again: you answered "no overlap" for the piece holding tile 3 in q000462.'}
    by_payload = {**reask, "id": "q001239", "subject": {**reask["subject"], "items": ["s1 pair"]},
                  "payload": {"a": {"label": "tile 7"}, "b": {"label": "tile 8"}}}
    assert pr.pair_of(reask) == "2|3" and pr.pair_of(by_payload) == "7|8"
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    answers: dict = {"pairs": {}}
    service = fake_service([ans], {"q000462": q}, open_questions=[reask, by_payload])
    guard = pr.guard_history(cfg, answers, stage, [], pr.History("V", 1, service), lambda name: None, stage)
    assert guard.superseded == {}
    decided = {e["pair"]: e["decision"] for e in guard.edges}
    assert decided["2|3"] == "waiting on q001238" and decided["7|8"] == "waiting on q001239"
    edge = {pr.key(a, b) for a, b in pr.adjacent_pairs(stage, set(stage)) if (a in FRAG) != (b in FRAG)}
    assert sorted(k for k, p in answers["pairs"].items() if p["qid"] == "q000462") == sorted(edge - {"2|3", "7|8"})


def test_an_edge_pair_with_a_tile_out_of_the_layout_is_never_carried(tmp_path):
    """RC3-v2 1506 q000463: 238|240 and 238|241 printed "carried; not a candidate: tile removed"."""
    edge = json.loads(HISTORY_1506.read_text(encoding="utf-8"))["q590_edge"]
    cells = {int(t): tuple(c) for t, c in edge["cells"].items()}
    piece02 = {652, 621, 703, 734, 735, 736, 766}
    pieces = boxes_at(cells, {t: (-MOVE_590[0], -MOVE_590[1]) for t in piece02})
    current = {t: b for t, b in boxes_at(cells).items() if t != 651}  # 651 is gone from the current layout
    answers: dict = {"pairs": {}, "removed": ["622"]}                  # and 622 is removed in the answers file
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "answers.json"), "layout": str(tmp_path / "T.mosaic")}
    guard = pr.guard_history(cfg, answers, current, [], history_1506(), {"Translated_Pieces.mosaic": pieces}.get)
    decided = {e["pair"]: e["decision"] for e in guard.edges if e["qid"] == "q000590"}
    assert decided["651|652"] == "not carried: tile 651 removed (not in the current layout)"
    assert decided["621|622"] == "not carried: tile 622 removed (answers file)"
    assert not {"651|652", "621|622"} & {k for k, p in answers["pairs"].items() if p.get("qid") == "q000590"}


def test_a_reask_whose_tiles_overlap_almost_completely_is_flagged_as_a_possible_duplicate(stage):
    """RC3-v2 1506 610|643: the layout overlaps the two tiles by 3806 x 3759 px (about 93%)."""
    dup = {**stage, 19: tuple(v - 850.0 if i % 2 else v for i, v in enumerate(stage[19]))}  # 19 nearly on 18
    sec = no_overlap_section(stage, dup, 0.9)
    pr.check_no_overlap(sec, sec.guard, AFTER)
    assert sec.pairs["18|19"]["contradicted"]["duplicate"] is True
    spec = pr.round_spec({"questions": {}, "out": "x", "batch": "t"}, sec,
                         [{"a": 18, "b": 19, "boundary": [0, 1], "group": sec.group[sec.owner[19]]}], 1)
    assert "possibly the same area captured twice" in spec["questions"][0]["description"]
    assert "possible duplicate" in "\n".join(pr.history_lines(sec.guard, sec))
    sec = no_overlap_section(stage, stage, 0.9)  # 10% overlap: no flag
    pr.check_no_overlap(sec, sec.guard, AFTER)
    assert sec.pairs["18|19"]["contradicted"]["duplicate"] is False


def pair_answer(a: int, b: int, cursor: int, translate=None) -> dict:
    """A history answer to pair (a, b) on section V 1: placed at translate, else "no overlap"."""
    line = placed_line(a, b, translate if translate is not None else (0, 0), cursor,
                       "placed" if translate is not None else "no overlap")
    return {**line, "subject": {"volume": "V", "sections": [1], "items": [f"tile {a}", f"tile {b}"]},
            "at": f"2026-12-0{cursor}T00:00:00Z"}


def guard_of(tmp_path, stage, history: list[dict], answers: dict | None = None,
             questions: dict | None = None) -> tuple[pr.HistoryGuard, dict]:
    answers = answers if answers is not None else {"pairs": {}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    guard = pr.guard_history(cfg, answers, stage, [], pr.History("V", 1, fake_service(history, questions or {})),
                             lambda name: None, stage)
    return guard, answers


@pytest.mark.parametrize("order", ["placed first", "no overlap first"])
def test_a_placement_wins_over_a_no_overlap_in_either_order(tmp_path, stage, order):
    """James, Dispatcher #252: "If I gave a placement once, and no overlap another time, use the placement"."""
    at = pr.offset(stage, 3, 4) + (5, -7)
    placed, none = (pair_answer(3, 4, 2, at), pair_answer(3, 4, 3)) if order == "placed first" else \
        (pair_answer(3, 4, 3, at), pair_answer(3, 4, 2))
    guard, answers = guard_of(tmp_path, stage, [placed, none])
    p = answers["pairs"]["3|4"]
    assert p["status"] == "placed" and p["offset"] == [round(float(v), 1) for v in at] and p["qid"] == placed["id"]
    assert [o.ID for o in pr.offset_rows(answers) if math.isnan(o.Y)] == []
    # never re-asked as a contradicted "no overlap", even from a CSV "no overlap" row
    csv_row = {"pairs": {"3|4": {"a": 3, "b": 4, "status": "no_overlap", "qid": none["id"], "source": "csv"}}}
    guard, answers = guard_of(tmp_path, stage, [placed, none], csv_row)
    assert answers["pairs"]["3|4"]["status"] == "placed" and "3|4" in guard.placed_pairs
    # collect: a "no overlap" after his placement keeps the placement
    pair = {"a": 3, "b": 4, "status": "placed", "offset": [1.0, 2.0], "qid": "q1",
            "history": [{"id": "q1", "answer": "placed"}]}
    pr.apply_answer(pair, {"id": "q2", "answer": "no overlap", "cursor": 9}, {"pairs": {}})
    assert pair["status"] == "placed" and pair["offset"] == [1.0, 2.0] and pair["qid"] == "q1"


def test_of_two_placements_the_newer_wins(tmp_path, stage):
    old, new = pr.offset(stage, 3, 4) + (5, 0), pr.offset(stage, 3, 4) + (-9, 4)
    _, answers = guard_of(tmp_path, stage, [pair_answer(3, 4, 2, old), pair_answer(3, 4, 4, new)])
    assert answers["pairs"]["3|4"]["offset"] == [round(float(v), 1) for v in new]
    # also over a CSV row from the older answer
    csv_row = {"pairs": {"3|4": {"a": 3, "b": 4, "status": "placed", "offset": [float(v) for v in old],
                                 "qid": "q000002", "source": "csv"}}}
    _, answers = guard_of(tmp_path, stage, [pair_answer(3, 4, 2, old), pair_answer(3, 4, 4, new)], csv_row)
    assert answers["pairs"]["3|4"]["source"] == "history" and answers["pairs"]["3|4"]["qid"] == "q000004"
    # two "no overlap" answers: nothing changes (one drop row)
    _, answers = guard_of(tmp_path, stage, [pair_answer(3, 4, 2), pair_answer(3, 4, 4)])
    assert answers["pairs"]["3|4"]["status"] == "no_overlap"


def test_a_piece_edge_placement_wins_over_a_no_overlap_either_way(tmp_path, stage):
    """A piece "no overlap" does not drop an edge pair he placed (earlier or later); a piece placement's edge row is
    not dropped by a later pair "no overlap"."""
    piece = sorted(FRAG)
    q = {"id": "q000005", "type": "image_overlap",
         "subject": {"volume": "V", "sections": [1], "items": ["s1_piece"] + [f"tile {t}" for t in piece]},
         "payload": {"b": {"tiles": piece}}}
    noov = {**q, "answer": "no overlap", "cursor": 5, "at": AT_6, "data": {}}
    at = pr.offset(stage, 2, 3) + (4, 4)
    for placed in (pair_answer(2, 3, 3, at), pair_answer(2, 3, 7, at)):  # before and after the piece's answer
        guard, answers = guard_of(tmp_path, stage, [noov, placed], questions={"q000005": q})
        assert answers["pairs"]["2|3"]["status"] == "placed" and answers["pairs"]["7|8"]["status"] == "no_overlap"
        decided = {e["pair"]: e["decision"] for e in guard.edges}
        assert decided["2|3"].startswith("not carried: James placed it (")
    # a placed piece (start 0, moved 0 on stage) and a later pair "no overlap" across its edge: the placement stays
    placed_piece = {**q, "answer": "placed", "cursor": 5, "at": AT_6, "data": {"transform": {"translate": [0, 0]}},
                    "subject": {**q["subject"], "transform": {"name": "L.mosaic"}}}
    cfg = {"out": str(tmp_path), "answers": str(tmp_path / "a.json"), "layout": str(tmp_path / "T.mosaic")}
    answers: dict = {"pairs": {}}
    pr.guard_history(cfg, answers, stage, [], pr.History("V", 1, fake_service(
        [placed_piece, pair_answer(2, 3, 8)], {"q000005": placed_piece})), {"L.mosaic": stage}.get, stage)
    assert answers["pairs"]["2|3"]["status"] == "placed" and answers["pairs"]["2|3"]["qid"] == "q000005"


class TestPlanReadsTheHistory:
    """plan checks the review history first: a pair James answered elsewhere is carried, not asked."""
    STEP = TestSignEndToEnd.STEP

    def plan_config(self, tmp_path) -> dict:
        return TestSignEndToEnd().plan_config(tmp_path)

    def test_plan_skips_and_carries_a_pair_answered_in_the_history(self, tmp_path, monkeypatch, capsys):
        cfg = self.plan_config(tmp_path)
        step = float(self.STEP)
        line = {"id": "q77", "type": "image_overlap", "subject": {"volume": "T", "sections": [1],
                                                                  "items": ["tile 1", "tile 2"]},
                "answer": "placed", "cursor": 4, "data": {"transform": {"translate": [3.0, step]}}}
        other = {**line, "id": "q78", "subject": {"volume": "T", "sections": [2], "items": ["tile 7", "tile 8"]}}
        monkeypatch.setattr(pr, "fetch_json", fake_service([line, other], {}))
        spec = pr.load_json(pr.plan(cfg))
        assert [(q["a"], q["b"]) for q in spec["questions"]] == [(7, 8)]  # q78 is another section
        saved = pr.load_json(cfg["answers"])["pairs"]
        assert saved["1|2"]["source"] == "history" and saved["1|2"]["offset"] == [3.0, step]
        out = capsys.readouterr().out
        assert "carried rows: 1 (1 placed, 0 no overlap)" in out and "held for James: 0" in out
        assert "answered in history: 1 candidate pairs not asked" in out

    def test_plan_stops_when_the_history_cannot_be_read(self, tmp_path, monkeypatch):
        cfg = self.plan_config(tmp_path)

        def down(path: str) -> dict:
            raise OSError("unreachable")
        monkeypatch.setattr(pr, "fetch_json", down)
        with pytest.raises(SystemExit, match="answer history unreadable"):
            pr.plan(cfg)
        assert not os.path.exists(cfg["out"])
