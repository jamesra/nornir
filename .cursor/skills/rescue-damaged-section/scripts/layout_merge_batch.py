"""Build layout_merge questions: James drags a region's rigid fragments relative to each other (review-kit layout_merge),
and turn his answers into ManualOffsets rows.

usage:
  layout_merge_batch.py <spec.json>                                              build the questions
  layout_merge_batch.py apply <pieces.json> <answers> <offsets.csv> [<region> ...]   answers -> ManualOffsets rows
spec:{"out": folder, "batch", "volume", "section", "project": {name, title, goal}, "owner", "dispatcher_item",
       "layout": "<translated mosaic in RESCUE_SECTION_DIR>", "ds": 8, "margin": 3000, "hires_max_tiles": 40,
       "regions": [{"name": "r1", "prompt"?: "...", "description": "...", "supersedes"?: "q000545",
                    "focus"?: {"point": [y, x], "label": "tile 123"},
                    "pieces": [{"name": "body", "tiles": [...], "fixed": true},
                               {"name": "piece02", "tiles": [...], "offset"?: [dy, dx]}],
                    "versions"?: [{"label": "translate", "moves": {}}, {"label": "his unsure", "moves": {"piece02": [dy, dx]}}]}]}

Only small questions (James, 2026-12-03, on q000645: "Don't show the question type above with a large number of
individual tiles. It is too hard for me to get all of the offsets balanced with all neighbors"): after splitting into
parts, a region may have at most MAX_MOVABLE_PIECES movable pieces, each of at least two tiles. Anything bigger, or any
single movable tile, is refused: link it with adjacent tile-pair rounds (pair_rounds.py) and Translate instead.

Disconnected parts are always movable on their own (James, 2026-12-02): every piece is split into its connected parts
(mosaic_parts.connected_parts: tiles joined by overlapping in the layout). A movable piece's extra parts become
<name>_2, <name>_3, ...; a fixed piece keeps only its largest part that reaches into the region fixed, and its other
parts there become movable <name>_2, ...; its parts outside the region are left out (they stay where they are).
A version's move for a piece applies to all its parts. pieces.json records "split_from" for every extra part.

Use the translated (rigid) layout, never Grid (James, 2026-12-02). Every piece is rendered from that layout around its
own tiles (a fixed piece only within the region: the movable pieces' box + margin), as a PNG transparent outside its
tiles. A piece's `start` is its image origin in full-res mosaic px [y, x], moved by its `offset` (e.g. where an
earlier unsure answer left it). A version's `moves` are offsets from the layout too. The answer `placed` gives every
piece's origin; move = answer origin - layout origin (pieces.json: "layout_origin") for each tile of that piece in the
translated layout, then refine. Writes <out>/batch.json for review_client.py submit, and <out>/pieces.json (per
region: layout, pieces {name: tiles, layout_origin, start, fixed, split_from?}, versions as the payload has them).
RESCUE_SECTION_DIR and RESCUE_FILTER as for the other scripts.

apply: James's answers -> rows of the section's ManualOffsets.csv (row A B Y X = pos(B) - pos(A), pos = the tile's
target offset [y, x]; Translate reads them as known offsets). <answers> is the relay's answers/<batch>.json
({"questions": {qid: {"prompt", "latest"}}}), `review_client.py answers [--context]` JSON lines, or an /api/answers
response. A question belongs to a region by its first subject item (the builder puts the region name there), else by
the prompt "Line up the pieces of <region>"; the newest answered one counts. Regions: those named, else every region
of pieces.json. The tile boxes come from the region's layout (pieces.json `layout`, in RESCUE_SECTION_DIR).
- placed: the pieces that move are `moved`, plus every piece of a `grouped` group (James's own Group selected) that
  holds a moved piece, plus, when he started from a version (`from`), every piece whose origin differs from its start.
  Never the derived `groups`: it adds pieces that merely touch a moved piece (RC3 1619 q000875: f040 was only in
  `groups`, and its overlaps scored NCC -0.03 to 0.10). A moving piece's tiles move by answer origin - layout_origin;
  fixed pieces stay at their layout position + (start - layout_origin). Removed pieces get no rows.
  A fixed piece in `unlocked` (his "Unlock fixed") that he moved is a moving piece, with all its tiles; the layout is
  re-anchored on a piece he did not move (a fixed one first), and an answer where every piece moved is refused.
- version: the same, with the chosen version's offsets as the origins (a piece it does not list stays at its start)
  and the pieces whose origin differs from start as moved. The versions come from pieces.json, else from the answer's
  payload (review_client.py answers --context).
- Kept pieces: the movable pieces the answer leaves where the question put them (not moving, not removed). He saw
  them and saved the layout, but leaving a piece alone is weaker than placing it (q000875: f040, never touched, scored
  NCC -0.03 to 0.10 against f028's new place), so their rows are written only where they score: see Scoring. This
  is how an unmoved piece's place is confirmed (RC3-v2 1506 q000951, 2026-12-06: he moved only body_2 and left p001
  at r05, the place the question asked him to check; a version answer that moves nothing is the same).
- Rows: every pair of overlapping, not diagonal tiles (pair_rounds.adjacent_pairs on the moved tile boxes) of two
  different placed pieces, at least one of them moving or kept, with comment
  "James <qid> (layout_merge <piece A>-<piece B>)", or "(layout_merge kept <piece A>-<piece B>)" when one is kept.
  Rows this question wrote before (that comment) are replaced, so a re-answer updates them; a pair that already has
  a row from anything else is left alone and listed. Every other line of the CSV stays as it is.
- no overlap, unsure: no rows (rows the question wrote before are taken out); the answer and its note are printed.
- removed and marks are printed (tiles to leave out, seams to cut); nothing is done with them.
- Scoring: each new row is scored with crosscheck's masked NCC on the section's tiles at the crosscheck ds
  (pair_rounds.PairImages, QuantMean ds4 or ds16; set CROSSCHECK_EXTREMA=1 when the crosscheck was scored with the
  extrema mask, as on RC3), with the best NCC within BEST_PX, against the section's calibrated threshold
  (calibrate.py, from crosscheck_pairs.tsv where crosscheck_pairs.py writes it; else the fixed MIN_NCC). A kept
  piece's row is written only when its own NCC reaches the threshold. Rows of moving pieces are written either way;
  when every row between two pieces scores under the threshold it warns: James's placements are approximate
  (`precision`), so refine or ask again. Without the tile folder scoring is skipped, with a message, and no kept
  rows are written.
"""
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from nornir_imageregistration.settings import (
    LoadMosaicOffsets,
    SaveMosaicOffsets,
    TileOffset,
)
from PIL import Image

import breakdown
import calibrate
import mosaic_parts as mp
import pair_rounds as pr
import piece_overlap_batch as pob
import place_tiles as pt
import rescue_images
from review_kit import envelope as env

# The review service takes blobs up to 64 MB; above about that the upload dies with a broken pipe (RC2 825/850,
# 2026-12-02: 203-247 MB fixed bodies). A piece image over this is rendered coarser (ds doubled) until it fits, and a
# hires copy over it is dropped.
MAX_IMAGE_BYTES = 48 * 1024 * 1024
MAX_PIECES = 400  # schema/types/layout_merge.json payload.pieces maxItems
MAX_MOVABLE_PIECES = 8  # what James is shown: more than this goes to pair_rounds.py (James, 2026-12-03)
BEST_PX, BEST_STEP = 400, 40  # apply: best NCC within +-BEST_PX full-res px of a row, on this grid (RC3 1619)
ORIGIN_PX = 1.0  # apply: an origin this far from a piece's start moved it (answers are whole px, starts 0.1 px)
PROMPT_RE = re.compile(r"^Line up the pieces of (\S+)$")  # the builder's default prompt

Scorer = Callable[[int, int, np.ndarray], tuple[float, float]]  # (a, b, offset of b in a's frame) -> (NCC, overlap)


def check_small(name: str, pieces: list[dict]) -> None:
    """Refuse a region James should not be asked to balance by hand: over MAX_MOVABLE_PIECES movable pieces, or a
    movable piece of a single tile (pieces as split_parts returns them)."""
    movable = [p for p in pieces if not p.get("fixed")]
    single = [p["name"] for p in movable if len({int(t) for t in p["tiles"]}) == 1]
    problems = []
    if len(movable) > MAX_MOVABLE_PIECES:
        problems.append(f"{len(movable)} movable pieces (at most {MAX_MOVABLE_PIECES})")
    if single:
        problems.append(f"single-tile movable pieces {single[:10]}")
    if problems:
        raise SystemExit(f"region {name}: {'; '.join(problems)} after splitting disconnected parts. A layout_merge "
                         "question is only for a few multi-tile pieces; link these with adjacent tile-pair rounds "
                         "instead: scripts/pair_rounds.py plan (then ManualOffsets.csv and Translate).")


def box(ts: dict, tiles: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Full-res (lo, hi) corners [y, x] of the tiles' target boxes."""
    b = np.array([[ts[t].TargetSpaceBoundingBox.MinY, ts[t].TargetSpaceBoundingBox.MinX,
                   ts[t].TargetSpaceBoundingBox.MaxY, ts[t].TargetSpaceBoundingBox.MaxX] for t in tiles])
    return b[:, :2].min(0), b[:, 2:].max(0)


def in_region(b: object, lo: np.ndarray, hi: np.ndarray) -> bool:
    """Whether a tile's target box touches the region (lo, hi corners [y, x])."""
    return bool(np.all([b.MaxY, b.MaxX] >= lo) and np.all([b.MinY, b.MinX] <= hi))


def region_box(ts: dict, pieces: list[dict], margin: float) -> tuple[np.ndarray, np.ndarray]:
    """The region: the box of the movable pieces where the layout has them and where their `offset` starts them,
    plus the margin.

    Build2 RC3, 1619 (2026-12-05): with only the layout positions, a group started 8 kpx away by its offset left the
    fixed block outside a 3000 px margin, so the question had no fixed piece."""
    movable = [p for p in pieces if not p.get("fixed")]
    if not movable:
        raise SystemExit("a region needs a movable piece")
    los, his = [], []
    for p in movable:
        lo, hi = box(ts, [int(t) for t in p["tiles"]])
        off = np.asarray(p.get("offset") or [0.0, 0.0], dtype=float)
        los += [lo, lo + off]
        his += [hi, hi + off]
    return np.min(los, axis=0) - margin, np.max(his, axis=0) + margin


def split_parts(ts: dict, reg: dict, margin: float) -> list[dict]:
    """The region's pieces with every disconnected part a piece of its own (see the module docstring).

    A tile belongs to one piece only: tiles of a movable piece are taken out of the fixed pieces (RC2 850, q000568:
    259 of 287 movable tiles were also in the body, so James saw them twice and clicks hit the body's copy); a tile
    in two movable pieces is refused."""
    movable = [int(t) for p in reg["pieces"] if not p.get("fixed") for t in p["tiles"]]
    twice = sorted({t for t in movable if movable.count(t) > 1})
    if twice:
        raise SystemExit(f"region {reg['name']}: tiles in two movable pieces: {twice[:20]}")
    moving = set(movable)
    lo, hi = region_box(ts, reg["pieces"], margin)
    out = []
    for p in reg["pieces"]:
        tiles = [int(t) for t in p["tiles"]]
        if p.get("fixed") and moving & set(tiles):
            print(f"{reg['name']} {p['name']}: {len(moving & set(tiles))} tiles of movable pieces taken out of the fixed piece")
            tiles = [t for t in tiles if t not in moving]
        parts = mp.connected_parts(ts, tiles)
        if p.get("fixed"):
            parts = [g for g in parts if mp.touches(ts, g, lo, hi)]
            if not parts:
                continue  # the fixed piece does not reach the region: nothing of it to show
        for k, g in enumerate(parts):
            q = dict(p, tiles=g)
            if k:
                q["name"], q["split_from"] = f"{p['name']}_{k + 1}", p["name"]
                q.pop("fixed", None)
            out.append(q)
        if len(parts) > 1:
            print(f"{reg['name']} {p['name']}: {len(parts)} disconnected parts, each movable"
                  + (" (largest stays fixed)" if p.get("fixed") else ""))
    return out


def build(spec_path: str) -> None:
    """Render every region's pieces and write batch.json and pieces.json."""
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    out, layout, ds = spec["out"], spec["layout"], spec.get("ds", 8)
    os.makedirs(out, exist_ok=True)
    ts = pt.tiles_of(layout)
    questions, record = [], {}
    for reg in spec["regions"]:
        missing = [t for p in reg["pieces"] for t in p["tiles"] if int(t) not in ts]
        if missing:
            raise SystemExit(f"region {reg['name']}: tiles not in {layout}: {missing}")
        reg = dict(reg, pieces=split_parts(ts, reg, spec.get("margin", 3000)))
        check_small(reg["name"], reg["pieces"])
        if len(reg["pieces"]) > MAX_PIECES:  # checked before any rendering (RC2 515: 62 pieces, refused at submit)
            raise SystemExit(f"region {reg['name']}: {len(reg['pieces'])} pieces after splitting disconnected parts; "
                             f"a layout_merge question takes at most {MAX_PIECES}. Split the region.")
        lo, hi = region_box(ts, reg["pieces"], spec.get("margin", 3000))
        n_tiles = sum(len(p["tiles"]) for p in reg["pieces"])
        levels = [ds] + ([4] if ds > 4 and n_tiles <= spec.get("hires_max_tiles", 40) else [])
        images, pieces, rec = {}, [], {}
        for p in reg["pieces"]:
            tiles = [int(t) for t in p["tiles"]]
            missing = [t for t in tiles if t not in ts]
            if missing:
                raise SystemExit(f"region {reg['name']} piece {p['name']}: tiles not in {layout}: {missing}")
            keep = {"%03d.png" % t for t in tiles}
            plo, phi = box(ts, tiles)
            if p.get("fixed"):  # only the part of a large fixed body inside the region
                plo, phi = np.maximum(plo, lo), np.minimum(phi, hi)
            centre, half = (plo + phi) / 2, float(np.max(phi - plo) / 2)
            origin, piece_ds, hires = None, ds, False
            for level in levels:
                while True:
                    g, org = pob.render_subset(layout, keep, centre, half, level)
                    f = f"{reg['name']}_{p['name']}_ds{level}.png"
                    path = os.path.join(out, f)
                    Image.fromarray(np.dstack([g, g, g, np.where(g > 0, 255, 0).astype(np.uint8)])).save(path, optimize=True)
                    if os.path.getsize(path) <= MAX_IMAGE_BYTES or level != piece_ds:
                        break
                    os.remove(path)
                    print(f"{reg['name']} {p['name']}: ds{level} image over {MAX_IMAGE_BYTES >> 20} MB, rendering at ds{2 * level}")
                    level = piece_ds = 2 * level
                if level != piece_ds and os.path.getsize(path) > MAX_IMAGE_BYTES:
                    os.remove(path)  # hires copy too big to upload: the piece goes without one
                    continue
                images[f"{p['name']}{level}"] = {"file": f}
                hires = hires or level != piece_ds
                if origin is None:
                    origin = org
            layout_origin = [round(float(v), 1) for v in origin]
            start = [round(layout_origin[k] + float((p.get("offset") or [0, 0])[k]), 1) for k in (0, 1)]
            # layout_origin in the payload too: an answer can be applied from the service alone (answers --context)
            # A fixed body shows only its tiles in the region, so the page gets only those; pieces.json keeps them all.
            shown = [t for t in tiles if not p.get("fixed") or in_region(ts[t].TargetSpaceBoundingBox, lo, hi)]
            piece = {"label": p["name"], "image": f"{p['name']}{piece_ds}", "ds": piece_ds, "start": start, "tiles": shown,
                     "layout_origin": layout_origin}
            # tile centres (full-res offsets from the piece origin), one per tile: a click picks the nearest tile's piece
            piece["tile_centres"] = [[round((ts[t].TargetSpaceBoundingBox.MinY + ts[t].TargetSpaceBoundingBox.MaxY) / 2 - origin[0], 1),
                                      round((ts[t].TargetSpaceBoundingBox.MinX + ts[t].TargetSpaceBoundingBox.MaxX) / 2 - origin[1], 1)]
                                     for t in shown]
            if hires:
                piece["hires"] = {"image": f"{p['name']}4", "ds": 4}
            if p.get("fixed"):
                piece["fixed"] = True
            pieces.append(piece)
            rec[p["name"]] = {"tiles": tiles, "layout_origin": layout_origin, "start": start, "fixed": bool(p.get("fixed"))}
            if p.get("split_from"):
                rec[p["name"]]["split_from"] = p["split_from"]
        payload = {"pieces": pieces}
        if reg.get("versions"):
            origins = {k: v["layout_origin"] for k, v in rec.items()}
            parts_of = {}  # a version's move for a piece moves all its parts
            for name, r in rec.items():
                parts_of.setdefault(r.get("split_from", name), []).append(name)
            payload["versions"] = [{"label": v["label"], "offsets": {
                part: [round(origins[part][k] + float(m[k]), 1) for k in (0, 1)]
                for name, m in v.get("moves", {}).items() for part in parts_of.get(name, [])}}
                for v in reg["versions"]]
        if reg.get("focus"):
            payload["focus"] = reg["focus"]
        # "tile N" items let the service supersede older open questions about these tiles. Only the movable pieces':
        # the fixed body is context, shared by every region of a section (RC2 825: region r2 superseded r1).
        items = env.subject_items([reg["name"]] + [p["name"] for p in reg["pieces"]],
                                  [t for p in reg["pieces"] if not p.get("fixed") for t in p["tiles"]])
        q = env.envelope(spec, "layout_merge", reg.get("prompt", f"Line up the pieces of {reg['name']}"),
                         reg["description"], items, transform={"kind": "mosaic", "name": layout})
        q |= {"images": images, "payload": payload}
        if reg.get("supersedes"):
            q["supersedes"] = reg["supersedes"]
        questions.append(q)
        record[reg["name"]] = {"layout": layout, "pieces": rec}
        if payload.get("versions"):  # apply needs a "version" answer's offsets
            record[reg["name"]]["versions"] = payload["versions"]
        print(reg["name"], len(pieces), "pieces,", n_tiles, "tiles, levels", levels, flush=True)
    with open(os.path.join(out, "batch.json"), "w") as f:
        json.dump(env.batch_file(spec, questions), f, indent=1)
    with open(os.path.join(out, "pieces.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)


@dataclass
class MergeRow:
    """A ManualOffsets row an answer implies: tiles a < b, offset = pos(b) - pos(a) [y, x], and their pieces."""
    a: int
    b: int
    offset: np.ndarray
    piece_a: str
    piece_b: str
    kept: bool = False  # one of the pieces is a kept piece: written only where it scores

    def tile_offset(self, qid: str) -> TileOffset:
        """The row, with the comment that marks it as this question's."""
        kind = "kept " if self.kept else ""
        return TileOffset(A=self.a, B=self.b, Y=float(self.offset[0]), X=float(self.offset[1]),
                          Comment=f"James {qid} (layout_merge {kind}{self.piece_a}-{self.piece_b})")


def own_rows(qid: str) -> re.Pattern:
    """Matches the comment of a row this question wrote."""
    return re.compile(rf"\b{re.escape(qid)} \(layout_merge ")


def read_answers(path: str) -> list[dict]:
    """The latest answer of every question in an answers file, flat (id, prompt, subject?, payload?, answer, data,
    note, cursor): the relay's {"questions": {qid: {..., "latest"}}}, an /api/answers response {"answers": [...]}, or
    review_client.py answers JSON lines (the newest cursor of a question wins)."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        doc = None
    if isinstance(doc, dict) and isinstance(doc.get("questions"), dict):
        return [{**{k: v for k, v in q.items() if k not in ("latest", "answers")}, **q["latest"], "id": qid}
                for qid, q in doc["questions"].items() if q.get("latest")]
    if isinstance(doc, dict):
        lines = doc["answers"] if isinstance(doc.get("answers"), list) else [doc]
    elif isinstance(doc, list):
        lines = doc
    else:
        lines = [json.loads(s) for s in text.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    latest: dict[str, dict] = {}
    for line in lines:
        old = latest.get(line.get("id"))
        if line.get("id") is not None and (old is None or line.get("cursor", 0) >= old.get("cursor", 0)):
            latest[line["id"]] = line
    return list(latest.values())


def region_of(ans: dict) -> str | None:
    """The region a layout_merge answer is about: its first subject item (the builder's region name), else the
    builder's default prompt; None for other questions."""
    if ans.get("type", "layout_merge") != "layout_merge":
        return None
    items = (ans.get("subject") or {}).get("items") or []
    if items:
        return str(items[0])
    m = PROMPT_RE.match(str(ans.get("prompt") or "").strip())
    return m.group(1) if m else None


def answer_for(answers: list[dict], region: str) -> dict | None:
    """The newest answer about the region (by cursor); the others are listed as ignored."""
    mine = sorted((a for a in answers if region_of(a) == region and a.get("answer")),
                  key=lambda a: (a.get("cursor", 0), str(a.get("id"))))
    for a in mine[:-1]:
        print(f"{region}: {a.get('id')} ({a.get('answer')}) ignored, {mine[-1].get('id')} is newer")
    return mine[-1] if mine else None


def placement(rec: dict, ans: dict) -> tuple[dict[str, np.ndarray], set[str], set[str]]:
    """The move [dy, dx] of the layout tiles of every piece a placed or version answer places (fixed, moving and kept
    pieces, removed pieces left out), the moving pieces and the kept ones (module docstring)."""
    pieces, data = rec["pieces"], ans.get("data") or {}
    start = {n: np.asarray(p["start"], dtype=float) for n, p in pieces.items()}
    fixed = {n for n, p in pieces.items() if p.get("fixed")}
    if ans["answer"] == "version":
        versions = rec.get("versions") or (ans.get("payload") or {}).get("versions") or []
        chosen = next((v for v in versions if v["label"] == data.get("label")), None)
        if chosen is None:
            raise SystemExit(f"{ans.get('id')}: version {data.get('label')!r} is not among "
                             f"{[v['label'] for v in versions]} (pieces.json, or the payload of "
                             "review_client.py answers --context)")
        origin = {n: np.asarray(chosen["offsets"].get(n, pieces[n]["start"]), dtype=float) for n in pieces}
        moving = {n for n in pieces if np.linalg.norm(origin[n] - start[n]) > ORIGIN_PX}
    else:
        origin = {n: np.asarray(v, dtype=float) for n, v in (data.get("pieces") or {}).items()}
        moving = set(data.get("moved") or [])
        if data.get("from"):  # pieces the version he started from moved, though he did not drag them
            moving |= {n for n in pieces if n in origin and np.linalg.norm(origin[n] - start[n]) > ORIGIN_PX}
        grown = True
        while grown:  # his own groups move with a moved piece; never the derived `groups`
            before = len(moving)
            for g in data.get("grouped") or []:
                if moving & set(g):
                    moving |= set(g)
            grown = len(moving) > before
    unknown = sorted(moving - set(pieces))
    if unknown:
        raise SystemExit(f"{ans.get('id')}: pieces {unknown} are not in pieces.json for this region")
    removed = set(data.get("removed") or [])
    # A fixed piece he unlocked ("Unlock fixed", James 2026-12-06, q000955: "body_2 cannot be moved, and I need to
    # move either the left or right half") and then moved is no longer the anchor: it moves with all its tiles.
    moved_unlocked = (set(data.get("unlocked") or []) & fixed & moving) - removed
    fixed -= moved_unlocked
    moving -= fixed | removed
    missing = sorted(n for n in moving if n not in origin)
    if missing:
        raise SystemExit(f"{ans.get('id')}: the answer gives no origin for moved pieces {missing}")
    if moved_unlocked:
        # Re-anchor on a piece he did not move (a fixed one first): his frame may have drifted with the moved
        # anchor, so shift every moved origin by that piece's start - origin. Refuse when nothing stayed put.
        anchors = sorted(n for n in (fixed | (set(pieces) - moving)) - removed if n in origin)
        anchors.sort(key=lambda n: n not in fixed)
        if not anchors:
            raise SystemExit(f"{ans.get('id')}: he moved every piece, including unlocked fixed {sorted(moved_unlocked)}; "
                             "no piece is left to anchor the layout on. Ask again with one piece locked.")
        shift = start[anchors[0]] - origin[anchors[0]]
        origin = {n: v + shift for n, v in origin.items()}
        print(f"{ans.get('id')}: unlocked fixed {sorted(moved_unlocked)} moved; anchored on {anchors[0]} "
              f"(shift [{shift[0]:.1f}, {shift[1]:.1f}])")
    kept = set(pieces) - fixed - removed - moving
    layout_origin = {n: np.asarray(p["layout_origin"], dtype=float) for n, p in pieces.items()}
    moves = {n: start[n] - layout_origin[n] for n in (fixed | kept) - removed}
    moves |= {n: origin[n] - layout_origin[n] for n in moving}
    return moves, moving, kept


def merge_rows(boxes: dict[int, pr.Box], rec: dict, moves: dict[str, np.ndarray], moving: set[str],
               kept: set[str] = frozenset()) -> list[MergeRow]:
    """Rows for every overlapping, not diagonal pair of tiles (pair_rounds.adjacent_pairs on the moved boxes) of two
    different placed pieces, at least one of them moving or kept; MergeRow.kept when one is kept."""
    owner = {int(t): n for n in moves for t in rec["pieces"][n]["tiles"]}
    missing = sorted(t for t in owner if t not in boxes)
    if missing:
        raise SystemExit(f"tiles not in the layout {rec['layout']}: {missing[:20]}")
    placed: dict[int, pr.Box] = {}
    for t, n in owner.items():
        (y0, x0, y1, x1), (dy, dx) = boxes[t], moves[n]
        placed[t] = (y0 + dy, x0 + dx, y1 + dy, x1 + dx)
    active = moving | kept
    near = [placed[t] for t, n in owner.items() if n in active]
    if not near:
        return []
    lo, hi = np.min([b[:2] for b in near], axis=0), np.max([b[2:] for b in near], axis=0)
    # only the tiles that reach the moving and kept pieces' box: a fixed body can hold a whole section
    keep = {t for t, b in placed.items() if b[2] > lo[0] and b[3] > lo[1] and b[0] < hi[0] and b[1] < hi[1]}
    rows = []
    for a, b in pr.adjacent_pairs({t: placed[t] for t in keep}, keep):
        pa, pb = owner[a], owner[b]
        if pa != pb and (pa in active or pb in active):
            rows.append(MergeRow(a, b, pr.offset(placed, a, b), pa, pb, kept=pa in kept or pb in kept))
    return rows


def write_rows(path: str, qid: str, rows: list[TileOffset]) -> tuple[list[TileOffset], list[TileOffset], int]:
    """Replace the question's earlier rows in the offsets CSV with rows; a pair that has a row from anything else is
    left alone. Every other line stays as it is. Returns (rows written, other rows left alone, earlier rows dropped)."""
    own = own_rows(qid)
    lines: list[str] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            lines = f.read().splitlines(keepends=True)
    mine = {k for k, s in enumerate(lines) if not s.lstrip().startswith("#") and own.search(s)}
    others = {o.ID: o for o in (LoadMosaicOffsets(path) if lines else []) if not own.search(o.Comment or "")}
    clash = [others[r.ID] for r in rows if r.ID in others]
    new = [r for r in rows if r.ID not in others]
    if not new and not mine:
        return [], clash, 0
    if not lines:
        SaveMosaicOffsets([], path)  # the header, as pair_rounds.py offsets writes it
        with open(path, encoding="utf-8", newline="") as f:
            lines = f.read().splitlines(keepends=True)
    nl = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    keep = [s for k, s in enumerate(lines) if k not in mine]
    if keep and not keep[-1].endswith(("\n", "\r")):
        keep[-1] += nl
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("".join(keep) + "".join(str(r).replace("\n", nl) for r in new))
    return new, clash, len(mine)


def score_rows(rows: list[MergeRow], scorer: Scorer, threshold: Callable[[float], float],
               precision: float | None) -> None:
    """Print each row's masked NCC and the best within BEST_PX; warn when every row between two pieces scores under
    the threshold for its overlap."""
    steps = range(-BEST_PX, BEST_PX + 1, BEST_STEP)
    passed: dict[tuple[str, str], list[bool]] = {}
    for r in rows:
        ncc, frac = scorer(r.a, r.b, r.offset)
        best = max((scorer(r.a, r.b, r.offset + np.array([dy, dx], dtype=float))[0], dy, dx)
                   for dy in steps for dx in steps)
        need = threshold(frac)
        print(f"  {r.a}|{r.b} {r.piece_a}-{r.piece_b}: NCC {pr.fmt(ncc)} (overlap {frac:.3f}, threshold {need:.2f}); "
              f"best within +-{BEST_PX} px {pr.fmt(best[0])} at {best[1]:+d},{best[2]:+d}")
        passed.setdefault(tuple(sorted((r.piece_a, r.piece_b))), []).append(ncc >= need)
    for (pa, pb), ok in passed.items():
        if not any(ok):
            print(f"  WARNING: all {len(ok)} rows between {pa} and {pb} score under the threshold. James's placement "
                  f"is approximate (precision {precision} full-res px per screen px): refine it or ask again before "
                  "Translate. The rows are written.")


def scored_kept(rows: list[MergeRow], scorer: Scorer | None, threshold: Callable[[float], float]) -> list[MergeRow]:
    """The rows to write: every moving piece's row, and a kept piece's row only where its NCC reaches the threshold
    for its overlap (none without a scorer)."""
    kept = [r for r in rows if r.kept]
    if kept and scorer is None:
        print(f"  {len(kept)} kept-piece rows not written: they need scoring, and there are no tiles to score on")
    out = [r for r in rows if not r.kept]
    for r in kept if scorer is not None else []:
        ncc, frac = scorer(r.a, r.b, r.offset)
        need = threshold(frac)
        ok = ncc >= need
        print(f"  kept {r.a}|{r.b} {r.piece_a}-{r.piece_b}: NCC {pr.fmt(ncc)} (overlap {frac:.3f}, threshold "
              f"{need:.2f}): {'written' if ok else 'not written'}")
        if ok:
            out.append(r)
    return out


def layout_boxes(layout: str) -> dict[int, pr.Box]:
    """Tile id -> target box (minY, minX, maxY, maxX) of a mosaic in RESCUE_SECTION_DIR."""
    out = {}
    for t, tile in pt.tiles_of(layout).items():
        b = tile.TargetSpaceBoundingBox
        out[int(t)] = (float(b.MinY), float(b.MinX), float(b.MaxY), float(b.MaxX))
    return out


def section_threshold() -> Callable[[float], float]:
    """The section's calibrated trust threshold by overlap_frac (calibrate.py), from crosscheck_pairs.tsv where
    crosscheck_pairs.py writes it; the fixed MIN_NCC without it."""
    import crosscheck_pairs as cp
    tsv = os.path.join(cp.OUT, os.environ.get("CROSSCHECK_OUT", "crosscheck_pairs.tsv"))
    if not os.path.exists(tsv):
        print(f"threshold: fixed MIN_NCC {breakdown.MIN_NCC:g} (no crosscheck TSV {tsv})")
        return lambda frac: breakdown.MIN_NCC
    cal = calibrate.from_joins(breakdown.read_joins(tsv))
    print(f"threshold from {tsv}: {cal.summary()}")
    return cal.threshold


def apply(pieces_path: str, answers_path: str, csv_path: str, regions: list[str],
          boxes_of: Callable[[str], dict[int, pr.Box]] = layout_boxes, scorer: Scorer | None = None,
          threshold: Callable[[float], float] | None = None) -> dict[str, dict]:
    """Write the ManualOffsets rows of the regions' answers (module docstring); returns per region the question, the
    answer, the rows written, the other rows left alone and how many earlier rows of the question were dropped."""
    with open(pieces_path, encoding="utf-8") as f:
        record = json.load(f)
    answers = read_answers(answers_path)
    names = regions or list(record)
    unknown = [n for n in names if n not in record]
    if unknown:
        raise SystemExit(f"regions {unknown} are not in {pieces_path} ({list(record)})")
    boxes: dict[str, dict[int, pr.Box]] = {}
    out: dict[str, dict] = {}
    for name in names:
        rec = record[name]
        ans = answer_for(answers, name)
        if ans is None:
            print(f"{name}: no answer")
            continue
        qid, kind, data = str(ans["id"]), ans.get("answer"), ans.get("data") or {}
        print(f"{name}: {qid} {kind}" + (f"; note (verbatim): {ans['note']}" if ans.get("note") else ""))
        if data.get("removed"):
            print(f"  removed (leave their tiles out of the mosaic; no rows for them): {data['removed']}")
        if data.get("marks"):
            print(f"  marks (bad seams to cut, breakdown.py split): {json.dumps(data['marks'])}")
        rows: list[MergeRow] = []
        if kind in ("placed", "version"):
            moves, moving, kept = placement(rec, ans)
            for n in sorted(moves):
                how = "moves" if n in moving else "kept, stays" if n in kept else "stays"
                print(f"  {n}: {how} {moves[n][0]:+.1f},{moves[n][1]:+.1f} from the layout")
            if rec["layout"] not in boxes:
                boxes[rec["layout"]] = boxes_of(rec["layout"])
            rows = merge_rows(boxes[rec["layout"]], rec, moves, moving, kept)
            rows = scored_kept(rows, scorer, threshold or (lambda frac: breakdown.MIN_NCC))
        elif kind in ("no overlap", "unsure"):
            print("  no rows")
        else:
            print(f"  answer {kind!r} is not applied")
            continue
        new, clash, dropped = write_rows(csv_path, qid, [r.tile_offset(qid) for r in rows])
        print(f"  {csv_path}: {len(new)} rows written, {dropped} earlier rows of {qid} replaced")
        for o in new:
            print(f"    {str(o).rstrip()}")
        for o in clash:
            print(f"  left alone (the pair has a row from another source): {str(o).rstrip()}")
        ids = {o.ID for o in new}
        written = [r for r in rows if (r.a, r.b) in ids and not r.kept]  # kept rows were scored above
        if written and scorer is None:
            print("  scoring skipped: no tiles to score on")
        elif written:
            score_rows(written, scorer, threshold or (lambda frac: breakdown.MIN_NCC), data.get("precision"))
        out[name] = {"qid": qid, "answer": kind, "written": new, "left_alone": clash, "replaced": dropped}
    return out


def apply_main(args: list[str]) -> None:
    """apply from the command line: score on the section's tiles at the crosscheck ds when they exist."""
    section = rescue_images.section_dir()
    images = pr.PairImages({}, rescue_images.score_ds(section))
    if images.pattern is None:
        print(f"scoring skipped: no tile folder {rescue_images.level_dir(section, images.ds)}")
    else:
        print(f"scoring at ds{images.ds}: {images.pattern}")
    apply(args[0], args[1], args[2], args[3:], scorer=images.score if images.pattern else None,
          threshold=section_threshold() if images.pattern else None)


def main() -> None:
    """Build the questions (layout_merge_batch.py <spec.json>) or apply answers (apply ...)."""
    if len(sys.argv) >= 2 and sys.argv[1] == "apply":
        if len(sys.argv) < 5:
            raise SystemExit(__doc__)
        apply_main(sys.argv[2:])
    elif len(sys.argv) >= 2:
        build(sys.argv[1])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
