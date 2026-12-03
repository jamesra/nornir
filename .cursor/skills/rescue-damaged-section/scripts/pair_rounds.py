"""Link a misjoined or fragmented section to its main body one ADJACENT tile pair at a time, for translate.

James (2026-12-03, on q000645): "I'd like this sort of problem to be broken down into adjacent pairs. Keep collecting
offsets (or no overlaps) until you can build a relaxation grid that is run as part of the translation step of
mosaic'ing." Each round asks him a few two-tile image_overlap questions; the answers become rows of the section's
<OutputTransform>_ManualOffsets.csv, which Translate reads as known offsets (10x weight in the relaxation) or, for
"no overlap", as pairs whose measured offset it drops.

usage:
  pair_rounds.py plan    <config.json>                 choose the next round; write a build_questions.py spec
  pair_rounds.py collect <config.json> <answers.jsonl> merge `review_client.py answers --batch <batch>` lines
  pair_rounds.py offsets <config.json>                 write the ManualOffsets.csv rows from every answer
  pair_rounds.py status  <config.json>                 tiles linked to the body, open boundaries, what to do next

config.json:
  {"layout": "<the section's current Translated mosaic>", "stage": "<Stage.mosaic>",
   "crosscheck": "<crosscheck_pairs.py TSV scored on that layout>", "fragments": "<breakdown.py fragments.json>"?,
   "answers": "<this section's pair answers JSON, created by plan>", "offsets_csv": "<channel>/Translated_Prune_ManualOffsets.csv",
   "out": "<scratch folder: round_NN.spec.json and round_NN/ go here>", "batch": "<batch name prefix>",
   "questions": {build_questions.py spec fields: "volume", "section", "project", "owner"?, "dispatcher_item"?,
                 "tile_image", "image_ds", "max_px"?, "transform"?}}

The loop: crosscheck the layout -> (breakdown.py split) -> plan -> build_questions.py + review_client.py submit ->
collect -> offsets -> Translate (the pipeline, which reads the CSV) -> crosscheck the new layout -> plan ... until
status says every tile is linked.

Rules:
- Fragments: the open fragments of fragments.json when given (so joins James cut stay cut), else groups of trusted
  joins (breakdown.trusted, at the section's calibrated threshold when its TSV has a usable null: calibrate.py; the
  Stage mosaic fills stage_dist into older TSVs) in the crosscheck TSV. Tiles in no fragment are single tiles. The main body is the
  largest fragment.
- Candidate pairs are Stage neighbours that overlap in the capture grid and are not diagonal (each tile's centre lies
  within the other's span along Y or X), with the two tiles in different fragments, not yet answered. A pair answered
  unsure (or anything that is not a placement or "no overlap") is asked again in a later round, at most MAX_REASKS
  more times, after the fresh pairs.
- A boundary between two fragments is settled when it has NEEDED independent placed pairs (no tile shared), 1 when
  either side is a single tile (or the boundary allows only one), and their implied moves of one fragment against the
  other (answer minus layout offset) agree within AGREE_PX. Fragments joined by settled boundaries are linked; a
  disagreeing boundary gets one more pair.
- Each round: for every fragment group not linked to the body (those bordering the body first, then the largest),
  pick one boundary (to the body if it borders it, else to its largest neighbour) and ask the pairs it still needs,
  independent of each other. At most MAX_PAIRS pairs per round. A group with a question still open waits.
- Each question shows tiles A (the side being joined to) and B (the unlinked side) alone, with versions "layout"
  (current mosaic), "stage" (capture offset) and "peak" (the crosscheck NCC peak, when best_ncc >= PEAK_NCC). It
  starts at the peak when that is strong (at or above the trust threshold for its overlap), else at the layout.
- plan and status print which trust rule applies (calibrated null p99 per overlap bin, or the fixed MIN_NCC), and
  status checks James's answers against it: his placements as null percentiles, crosscheck peaks more than
  calibrate.AGREE_PX off them, and any "no overlap" on a join the rule trusts. calibrate.py <config> prints it in full.

Offsets: an image_overlap answer is B's image origin in A's image frame, full-res [dy, dx]; for same-size tiles that
is B's position minus A's, which is what a ManualOffsets row A B Y X holds (TileOffset). "no overlap" is the row
A B nan nan. A version answer uses that version's offset. Placements are used as James left them: in translate the
pair is a 10x spring, and the grid refine afterwards takes out the last pixels.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown
import calibrate

MAX_PAIRS = 24        # questions per round (James answers a round in one sitting)
MAX_REASKS = 2        # an unsure pair is asked again at most this many times
NEEDED = 2            # independent placed pairs per fragment boundary (1 for a single tile)
AGREE_PX = 150.0      # full-res px: two placements on one boundary agree when their implied moves are this close
PEAK_NCC = 0.3        # show the crosscheck peak as a version from this best_ncc

Box = tuple[float, float, float, float]  # minY, minX, maxY, maxX (full-res mosaic px)


def load_boxes(mosaic_path: str, tile_shape: tuple[float, float]) -> dict[int, Box]:
    """Tile id -> target-space box of every tile in a mosaic file.

    tile_shape is a tile's full-res (height, width): a rigid transform in a .mosaic file does not record its image's
    size, so its box is the four corners of that image mapped through it. Transforms that know their box use it."""
    from nornir_imageregistration import Mosaic
    from nornir_imageregistration.mosaic_tileset import tile_id_from_filename
    h, w = tile_shape
    corners = np.array([[0.0, 0.0], [0.0, w], [h, 0.0], [h, w]])
    out: dict[int, Box] = {}
    for i, (name, transform) in enumerate(Mosaic.LoadFromMosaicFile(mosaic_path).ImageToTransform.items()):
        try:
            b = transform.FixedBoundingBox
            box = (float(b.MinY), float(b.MinX), float(b.MaxY), float(b.MaxX))
        except AttributeError:
            p = np.asarray(transform.Transform(corners), dtype=float)
            box = (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))
        out[tile_id_from_filename(name, i)] = box
    return out


def tile_shape(questions: dict, tiles: list[int]) -> tuple[float, float]:
    """Full-res (height, width) of the section's tiles, from the first tile image that exists (tile_image, image_ds)."""
    from PIL import Image
    ds = float(questions.get("image_ds", 1))
    for t in tiles:
        path = questions["tile_image"].format(tile=t)
        if os.path.exists(path):
            with Image.open(path) as im:
                return im.size[1] * ds, im.size[0] * ds
    raise SystemExit(f"no tile image {questions['tile_image']} for any tile of the mosaic")


def key(a: int, b: int) -> str:
    """The answers-file key of a pair, lower id first."""
    return f"{min(a, b)}|{max(a, b)}"


def adjacent_pairs(stage: dict[int, Box], tiles: set[int]) -> list[tuple[int, int]]:
    """Stage neighbours that overlap in the capture grid, diagonals left out; (a, b) with a < b."""
    ids = sorted(t for t in stage if t in tiles)
    if len(ids) < 2:
        return []
    b = np.array([stage[t] for t in ids], dtype=float)
    cy, cx = (b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2
    out = []
    for i in range(len(ids) - 1):
        r = b[i + 1:]
        overlap = (np.minimum(b[i, 2], r[:, 2]) > np.maximum(b[i, 0], r[:, 0])) & \
                  (np.minimum(b[i, 3], r[:, 3]) > np.maximum(b[i, 1], r[:, 1]))
        # not diagonal: one tile's centre within the other's span along Y, or along X (as translate's
        # exclude_diagonal_overlaps)
        in_y = ((cy[i + 1:] >= b[i, 0]) & (cy[i + 1:] <= b[i, 2])) | ((cy[i] >= r[:, 0]) & (cy[i] <= r[:, 2]))
        in_x = ((cx[i + 1:] >= b[i, 1]) & (cx[i + 1:] <= b[i, 3])) | ((cx[i] >= r[:, 1]) & (cx[i] <= r[:, 3]))
        for j in np.nonzero(overlap & (in_y | in_x))[0]:
            out.append((ids[i], ids[i + 1 + int(j)]))
    return out


def base_fragments(tiles: set[int], joins: list[dict], fragments: dict | None,
                   cal: calibrate.Calibration | None = None) -> list[list[int]]:
    """Fragments, largest first: fragments.json's open ones (when given), else groups of trusted joins."""
    if fragments is not None:
        groups = [[t for t in f["tiles"] if t in tiles] for f in fragments["fragments"].values() if f["status"] == "open"]
        groups = [g for g in groups if g]
        seen = {t for g in groups for t in g}
        groups += [[t] for t in sorted(tiles - seen)]
        return sorted((sorted(g) for g in groups), key=lambda g: (-len(g), g[0]))
    return breakdown.components(tiles, [(j["A"], j["B"]) for j in joins if breakdown.trusted(j, cal)])


def offset(boxes: dict[int, Box], a: int, b: int) -> np.ndarray:
    """B's origin minus A's origin in a mosaic: B's image origin in A's frame for rigid tiles [dy, dx]."""
    return np.array([boxes[b][0] - boxes[a][0], boxes[b][1] - boxes[a][1]])


class Section:
    """The linkage state of one section: fragments, answers, settled boundaries and linked groups."""
    layout: dict[int, Box]
    stage: dict[int, Box]
    tiles: set[int]
    frags: list[list[int]]
    owner: dict[int, int]
    adjacent: list[tuple[int, int]]
    pairs: dict[str, dict]
    boundaries: dict[tuple[int, int], dict]
    group: dict[int, int]
    body: int
    joins: list[dict]
    cal: calibrate.Calibration

    def __init__(self, layout: dict[int, Box], stage: dict[int, Box], joins: list[dict], fragments: dict | None,
                 answers: dict) -> None:
        self.pairs = answers.setdefault("pairs", {})
        removed = set(answers.get("removed", []))
        self.layout, self.stage = layout, stage
        self.tiles = set(layout) - removed
        calibrate.add_stage_dist(joins, {t: (box[0], box[1]) for t, box in stage.items()})
        self.joins, self.cal = joins, calibrate.from_joins(joins)
        self.frags = base_fragments(self.tiles, joins, fragments, self.cal)
        self.owner = {t: i for i, g in enumerate(self.frags) for t in g}
        self.adjacent = adjacent_pairs(stage, self.tiles)
        self._boundaries()
        self._groups()

    def needed(self, fa: int, fb: int) -> int:
        """Independent placed pairs a boundary needs: 1 for a single tile or a one-pair boundary, else NEEDED."""
        if min(len(self.frags[fa]), len(self.frags[fb])) == 1:
            return 1
        lo, hi = set(), set()
        for a, b in self.adjacent:
            if {self.owner[a], self.owner[b]} == {fa, fb}:
                (lo if self.owner[a] == min(fa, fb) else hi).add(a)
                (lo if self.owner[b] == min(fa, fb) else hi).add(b)
        return max(1, min(NEEDED, len(lo), len(hi)))

    def _boundaries(self) -> None:
        """Placed answers grouped by the fragment pair they join, with independence and agreement."""
        found: dict[tuple[int, int], list] = defaultdict(list)
        for p in self.pairs.values():
            a, b = p["a"], p["b"]
            if p["status"] != "placed" or a not in self.owner or b not in self.owner:
                continue
            fa, fb = self.owner[a], self.owner[b]
            if fa == fb:
                continue
            move = np.asarray(p["offset"], dtype=float) - offset(self.layout, a, b)  # moves b's fragment
            if fa < fb:
                found[(fa, fb)].append((move, a, b))
            else:
                found[(fb, fa)].append((-move, b, a))
        self.boundaries = {}
        for (fa, fb), rows in found.items():
            moves = np.array([m for m, _, _ in rows])
            spread = float(np.max(np.linalg.norm(moves - np.median(moves, axis=0), axis=1)))
            independent = min(len({a for _, a, _ in rows}), len({b for _, _, b in rows}))
            need = self.needed(fa, fb)
            self.boundaries[(fa, fb)] = {"pairs": len(rows), "independent": independent, "needed": need,
                                         "spread": spread, "agree": spread <= AGREE_PX,
                                         "settled": independent >= need and spread <= AGREE_PX,
                                         "tiles": {t for _, a, b in rows for t in (a, b)}}

    def _groups(self) -> None:
        """Fragments joined by settled boundaries; the body is the group of the largest fragment."""
        comps = breakdown.components(set(range(len(self.frags))),
                                     [k for k, v in self.boundaries.items() if v["settled"]])
        self.group = {f: i for i, c in enumerate(comps) for f in c}
        self.body = self.group[0] if self.frags else 0

    def group_tiles(self, g: int) -> list[int]:
        """Tiles of a linked group."""
        return sorted(t for f, gg in self.group.items() if gg == g for t in self.frags[f])

    def unlinked(self) -> list[int]:
        """Groups not linked to the body."""
        return sorted({g for g in self.group.values() if g != self.body})

    def linked_tiles(self) -> int:
        """Tiles in the body's group."""
        return len(self.group_tiles(self.body))

    def askable(self, a: int, b: int) -> int | None:
        """0 for a fresh pair, 1 for a pair to ask again, None when it is answered, open or used up."""
        p = self.pairs.get(key(a, b))
        if p is None:
            return 0
        if p["status"] == "unsure" and p.get("tries", 0) <= MAX_REASKS:
            return 1
        return None


def tsv_rows(joins: list[dict]) -> dict[tuple[int, int], dict]:
    """Crosscheck rows by (A, B), A < B."""
    return {(min(j["A"], j["B"]), max(j["A"], j["B"])): j for j in joins}


def peak(rows: dict, a: int, b: int) -> tuple[np.ndarray, float] | None:
    """The crosscheck NCC peak as B's origin in A's frame, and its NCC."""
    j = rows.get((min(a, b), max(a, b)))
    if j is None:
        return None
    v = np.array([j["best_dy"], j["best_dx"]], dtype=float)
    return (v if j["A"] == a else -v), float(j["best_ncc"])


def choose(sec: Section, rows: dict, max_pairs: int = MAX_PAIRS) -> list[dict]:
    """The next round's pairs: [{a, b, boundary, group}], a on the side being joined to, b on the unlinked side."""
    waiting = set()
    for p in sec.pairs.values():
        if p["status"] == "asked" and p["a"] in sec.owner and p["b"] in sec.owner:
            ga, gb = sec.group[sec.owner[p["a"]]], sec.group[sec.owner[p["b"]]]
            if ga != gb:
                waiting |= {ga, gb} - {sec.body}
    by_group: dict[int, dict[tuple[int, int], list]] = defaultdict(lambda: defaultdict(list))
    for a, b in sec.adjacent:
        fa, fb = sec.owner[a], sec.owner[b]
        ga, gb = sec.group[fa], sec.group[fb]
        if ga == gb:
            continue
        rank = sec.askable(a, b)
        if rank is None:
            continue
        pk = peak(rows, a, b)
        score = (rank, -(pk[1] if pk else -1.0))
        for g, inside, outside, f_in, f_out in ((ga, a, b, fa, fb), (gb, b, a, fb, fa)):
            if g != sec.body:
                by_group[g][(f_in, f_out)].append((score, outside, inside))
    borders_body = lambda g: any(sec.group[fo] == sec.body for _, fo in by_group[g])
    order = sorted(by_group, key=lambda g: (not borders_body(g), -len(sec.group_tiles(g)), g))
    out: list[dict] = []
    used: set[frozenset] = set()
    for g in order:
        if g in waiting or len(out) >= max_pairs:
            continue
        options = by_group[g]

        def boundary_rank(fk: tuple[int, int], options: dict = options) -> tuple:
            f_in, f_out = fk
            go = sec.group[f_out]
            return (go != sec.body, -len(sec.group_tiles(go)), -len(options[fk]), -len(sec.frags[f_in]), fk)

        for f_in, f_out in sorted(options, key=boundary_rank):
            if frozenset((f_in, f_out)) in used:
                continue
            bk = (min(f_in, f_out), max(f_in, f_out))
            have = sec.boundaries.get(bk)
            need = sec.needed(f_in, f_out)
            if have is None:
                k, busy = need, set()
            else:
                k, busy = (need - have["independent"] if have["agree"] else 1), set(have["tiles"])
            k = max(1, k)
            picked = []
            for _, a, b in sorted(options[(f_in, f_out)]):
                if len(picked) >= k or len(out) + len(picked) >= max_pairs:
                    break
                if a in busy or b in busy:
                    continue
                picked.append({"a": a, "b": b, "boundary": [f_out, f_in], "group": g})
                busy |= {a, b}
            if picked:
                used.add(frozenset((f_in, f_out)))
                out += picked
                break
    return out


def load_json(path: str | None, default: object = None) -> object:
    """A JSON file, or the default when there is none."""
    if not path or not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, data: object) -> None:
    """Write JSON (indented)."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def section_of(cfg: dict) -> tuple[Section, dict, dict]:
    """Load the section's state from the config: (section, answers, crosscheck rows)."""
    answers = load_json(cfg["answers"], {"rounds": [], "pairs": {}, "removed": []})
    joins = breakdown.read_joins(cfg["crosscheck"])
    shape = tile_shape(cfg["questions"], sorted({j["A"] for j in joins} | {j["B"] for j in joins}))
    sec = Section(load_boxes(cfg["layout"], shape), load_boxes(cfg["stage"], shape), joins,
                  load_json(cfg.get("fragments")), answers)
    return sec, answers, tsv_rows(joins)


def round_spec(cfg: dict, sec: Section, rows: dict, stage: dict[int, Box], picked: list[dict], n: int) -> dict:
    """A build_questions.py spec for the round; records each pair's versions in the answers file."""
    q = cfg["questions"]
    spec = {k: v for k, v in q.items()}
    spec |= {"out": os.path.join(cfg["out"], f"round_{n:02d}"), "batch": f"{cfg['batch']}-r{n:02d}", "questions": []}
    for p in picked:
        a, b = p["a"], p["b"]
        versions = {"layout": offset(sec.layout, a, b), "stage": offset(stage, a, b)}
        pk = peak(rows, a, b)
        if pk is not None and pk[1] >= PEAK_NCC:
            versions["peak"] = pk[0]
        row = rows.get((min(a, b), max(a, b)))
        start = "peak" if row is not None and row["best_ncc"] >= breakdown.min_ncc(row, sec.cal) else "layout"
        versions = {k: [round(float(v[0]), 1), round(float(v[1]), 1)] for k, v in versions.items()}
        size = len(sec.group_tiles(p["group"]))
        side = "the main body" if sec.group[sec.owner[a]] == sec.body else \
            f"a group of {len(sec.group_tiles(sec.group[sec.owner[a]]))} tiles"
        spec["questions"].append({
            "a": a, "b": b, "start": {"label": start, "offset": versions[start]},
            "versions": [{"label": k, "offset": v} for k, v in versions.items()],
            "description": (f"Pair round {n}: tile {b} belongs to a group of {size} tile(s) not yet linked to the main "
                            f"body; tile {a} is its Stage neighbour in {side}. Place B where its texture continues A's, "
                            f"or answer 'no overlap'. Versions: layout = current mosaic, stage = capture position"
                            + (f", peak = NCC peak {pk[1]:.2f}" if "peak" in versions else "") + ".")})
        prev = sec.pairs.get(key(a, b), {})
        sec.pairs[key(a, b)] = {"a": a, "b": b, "status": "asked", "tries": prev.get("tries", 0), "round": n,
                                "versions": versions, "history": prev.get("history", []),
                                **({"cursor": prev["cursor"]} if "cursor" in prev else {})}
    return spec


def plan(cfg: dict) -> str | None:
    """Choose the next round and write its spec; returns the spec path (None when nothing is left to ask)."""
    sec, answers, rows = section_of(cfg)
    print(sec.cal.summary())
    picked = choose(sec, rows)
    if not picked:
        print("nothing to ask this round")
        status_of(sec)
        return None
    n = len(answers.setdefault("rounds", [])) + 1
    spec = round_spec(cfg, sec, rows, sec.stage, picked, n)
    answers["rounds"].append({"round": n, "batch": spec["batch"], "pairs": [key(p["a"], p["b"]) for p in picked]})
    os.makedirs(cfg["out"], exist_ok=True)
    path = os.path.join(cfg["out"], f"round_{n:02d}.spec.json")
    save_json(path, spec)
    save_json(cfg["answers"], answers)
    groups = len({p["group"] for p in picked})
    print(f"round {n}: {len(picked)} pairs for {groups} unlinked groups -> {path}")
    print(f"next: build_questions.py {path}; review_client.py submit {spec['out']}")
    return path


def apply_answer(pair: dict, line: dict, answers: dict, reverse: bool = False) -> str:
    """Merge one fetched answer into its pair; returns what it did.

    reverse: the question showed the pair the other way round (B, A) from how the pair is recorded now, so its
    placement is negated."""
    pair.setdefault("history", []).append({k: line.get(k) for k in ("id", "answer", "data", "note", "at")})
    pair["qid"], pair["cursor"] = line.get("id"), line.get("cursor")
    if line.get("note"):
        pair["note"] = line["note"]
    answer, data = line.get("answer"), line.get("data") or {}
    if answer == "placed":
        t = data.get("transform") or {}
        if float(t.get("rotate", 0) or 0):
            print(f"  {pair['a']}|{pair['b']}: rotation {t['rotate']} ignored (translate is translation only)")
        sign = -1.0 if reverse else 1.0
        pair["status"], pair["offset"] = "placed", [sign * float(v) for v in t["translate"]]
    elif answer == "version" and data.get("label") in pair.get("versions", {}) and not reverse:
        pair["status"], pair["offset"] = "placed", pair["versions"][data["label"]]
    elif answer == "no overlap":
        pair["status"] = "no_overlap"
        pair.pop("offset", None)
    elif answer == "remove":
        pair["status"] = "removed"
        if pair["b"] not in answers.setdefault("removed", []):
            answers["removed"].append(pair["b"])
    else:  # unsure, all wrong, not aligned, anything else: ask again later
        pair["tries"] = pair.get("tries", 0) + 1
        pair["status"] = "unsure" if pair["tries"] <= MAX_REASKS else "exhausted"
    return pair["status"]


def collect(cfg: dict, lines_path: str) -> None:
    """Merge fetched answers (JSON lines) into the answers file; newer answers win, each is applied once."""
    answers = load_json(cfg["answers"], {"rounds": [], "pairs": {}, "removed": []})
    counts: dict[str, int] = defaultdict(int)
    with open(lines_path, encoding="utf-8") as f:
        lines = [json.loads(s) for s in f if s.strip() and not s.startswith("#")]
    for line in sorted(lines, key=lambda x: x.get("cursor", 0)):
        if line.get("type", "image_overlap") != "image_overlap":
            continue
        tiles = [int(i.split()[1]) for i in (line.get("subject") or {}).get("items", []) if i.startswith("tile ")]
        if len(tiles) < 2:
            continue
        pair = answers["pairs"].get(key(tiles[0], tiles[1]))
        if pair is None or (pair.get("cursor") is not None and line.get("cursor", 0) <= pair["cursor"]):
            continue
        counts[apply_answer(pair, line, answers, reverse=tiles[0] != pair["a"])] += 1
        if line.get("note"):
            print(f"  {line.get('id')} {pair['a']}|{pair['b']} {line.get('answer')}: note (verbatim): {line['note']}")
    save_json(cfg["answers"], answers)
    print("collected:", dict(counts) or "nothing new")


def offset_rows(answers: dict) -> list:
    """TileOffset rows for every placed or no-overlap pair."""
    from nornir_imageregistration.settings import TileOffset
    out = []
    for p in sorted(answers.get("pairs", {}).values(), key=lambda p: (min(p["a"], p["b"]), max(p["a"], p["b"]))):
        tag = f"pair_rounds {p.get('qid', '')}".strip()
        if p["status"] == "placed":
            out.append(TileOffset(A=p["a"], B=p["b"], Y=float(p["offset"][0]), X=float(p["offset"][1]), Comment=tag))
        elif p["status"] == "no_overlap":
            out.append(TileOffset.CreateNoOverlap(p["a"], p["b"], Comment=f"no overlap {tag}"))
    return out


def offsets(cfg: dict) -> None:
    """Write the ManualOffsets.csv: rows from the answers replace rows for the same pairs; other rows stay."""
    from nornir_imageregistration.settings import (
        LoadMosaicOffsets,
        MosaicOffsetsChecksum,
        SaveMosaicOffsets,
    )
    answers = load_json(cfg["answers"], {"pairs": {}})
    path = cfg["offsets_csv"]
    mine = offset_rows(answers)
    ids = {o.ID for o in mine}
    # rows this script wrote before are rewritten from the answers (a pair re-answered unsure loses its row);
    # rows written by hand stay unless an answer now covers the same pair
    kept = [o for o in (LoadMosaicOffsets(path) if os.path.exists(path) else [])
            if o.ID not in ids and "pair_rounds" not in (o.Comment or "")]
    SaveMosaicOffsets(kept + mine, path)
    placed = sum(not o.IsNoOverlap for o in mine)
    print(f"{path}: {placed} placed, {len(mine) - placed} no overlap, {len(kept)} other rows kept; "
          f"checksum {MosaicOffsetsChecksum(kept + mine)}")


def status_of(sec: Section) -> dict:
    """Print and return linked tiles, open boundaries and the next step."""
    waiting = sum(p["status"] == "asked" for p in sec.pairs.values())
    left = sec.unlinked()
    rows = []
    for g in left:
        tiles = sec.group_tiles(g)
        askable = any(sec.askable(a, b) is not None for a, b in sec.adjacent
                      if (sec.group[sec.owner[a]] == g) != (sec.group[sec.owner[b]] == g))
        rows.append({"tiles": len(tiles), "first": tiles[:6], "askable": askable})
    disagree = [(k, v["spread"]) for k, v in sec.boundaries.items() if not v["agree"]]
    total = len(sec.tiles)
    print(f"linked to the body: {sec.linked_tiles()}/{total} tiles; {len(left)} groups open; {waiting} pairs asked, "
          f"not answered")
    print(f"{sec.cal.summary()} | {calibrate.answers_line(*calibrate.check_answers(sec.cal, sec.joins, sec.pairs))}")
    for r in rows[:20]:
        print(f"  open: {r['tiles']} tile(s) {r['first']}{'' if r['askable'] else ' (nothing left to ask)'}")
    for (fa, fb), spread in disagree:
        print(f"  disagree: fragments {sec.frags[fa][:3]}.. and {sec.frags[fb][:3]}..: placements {spread:.0f} px apart")
    if not left:
        nxt = "ready: rerun Translate, then crosscheck"
    elif waiting:
        nxt = "waiting for answers: collect, then plan"
    elif any(r["askable"] for r in rows):
        nxt = "plan the next round (write offsets and rerun Translate first if answers came in)"
    else:
        nxt = "stuck: no pair left to ask for the open groups (prune or remove them, or one small layout_merge)"
    print(nxt)
    return {"linked": sec.linked_tiles(), "total": total, "open": rows, "waiting": waiting, "next": nxt}


def main() -> None:
    """Dispatch the subcommand."""
    if len(sys.argv) < 3 or sys.argv[1] not in ("plan", "collect", "offsets", "status") or \
            (sys.argv[1] == "collect" and len(sys.argv) < 4):
        raise SystemExit(__doc__)
    cfg = load_json(sys.argv[2])
    if sys.argv[1] == "plan":
        plan(cfg)
    elif sys.argv[1] == "collect":
        collect(cfg, sys.argv[3])
    elif sys.argv[1] == "offsets":
        offsets(cfg)
    else:
        status_of(section_of(cfg)[0])


if __name__ == "__main__":
    main()
