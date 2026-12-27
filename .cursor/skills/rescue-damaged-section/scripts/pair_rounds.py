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
- Rows already in offsets_csv (answers applied by hand, cuts) count as answers: plan and status read every row whose
  pair is not in the answers file, as an answer with source "csv" and the row's comment ("James q000636", "cut by
  James qNNN"). A placed row (A B Y X) is a placed answer and counts towards its boundary; an "A B nan nan" row is
  "no overlap", or a cut when its comment starts with "cut". They are never asked and never written to the answers
  file, so the CSV stays their only record (RC2 11, 2026-12-03: earlier answers and cuts in the CSV were re-asked and
  their links did not count). A cut pair is never a link: the fragments lose it and split only where that
  disconnects them, the same rule as breakdown.py split <name>:<a>-<b>. Scattered cuts usually leave a fragment
  connected: it stays one fragment, and the nan row drops that offset in Translate. Isolating a tile instead would
  make the planner ask James about it for no gain (RC3 1506's scattered cuts 22-458, 23-459, 462-494).
- Candidate pairs are Stage neighbours that overlap in the capture grid and are not diagonal (each tile's centre lies
  within the other's span along Y or X), with the two tiles in different fragments, not yet answered. Across a
  boundary that already has a placed pair, the candidates are instead the pairs that overlap (not diagonal) in the
  joined layout: the current layout with the second fragment moved by the boundary's median implied move. A placed
  pair can move a fragment by about a tile pitch from Stage, and then its Stage neighbours along the boundary no
  longer overlap (RC3-v2 1506: after 621-622 placed p001, 17 Stage-neighbour pairs on that edge were answered "no
  overlap"). These pairs start at the joined offset ("joined" version) unless the phase-correlation peak beats it,
  as below for stage. When the joined layout puts no pair in overlap, the Stage neighbours stay the candidates. A pair answered
  unsure (or anything that is not a placement or "no overlap") is asked again in a later round, at most MAX_REASKS
  more times, after the fresh pairs.
- Evenly spaced attachments (James, 2026-12-03: "Large fragments accumulate warping errors that mean two attachments
  at opposite ends can vary widely. We probably want a selection of evenly spaced attachments to feed into the
  relaxation algorithm to distribute the error across many tiles instead of a single overlap."). A boundary between
  two fragments needs about one placed pair per TILES_PER_PAIR tiles along it (the larger side's boundary tiles),
  at least NEEDED and at most MAX_NEEDED, never more than the smaller side has tiles; 1 when either side is a single
  tile. The pairs are chosen by farthest-point sampling over their Stage centres (pair centre = mid-point of the two
  tiles' Stage centres): the first spot is the candidate farthest from the boundary's middle (one end), each next
  spot the candidate farthest from every pair already placed or picked. At each spot the clearest pair within one
  Stage pitch of it is taken (fresh before re-asks, then the highest crosscheck best_ncc), no tile shared between
  picks or with placed pairs.
- Settled boundary. 1 placed pair: settled when the boundary needs 1. 2: their implied moves of one fragment against
  the other (answer minus layout offset) agree within AGREE_PX of their median (as before). 3 or more: each
  component of the implied move is fitted as a linear function of the pair's position along the boundary (Stage
  centre projected on the centres' principal axis; least squares), i.e. a smooth warp trend, and the boundary is
  settled when every leave-one-out residual (the pair's move minus the trend fitted to the other pairs) is within
  AGREE_PX. Leave-one-out, not the plain residual: the fit leans towards an outlier, so a 200 px outlier among four
  answers leaves a plain residual of only 140 px; its leave-one-out residual is the full 200. Either way the
  boundary also needs its number of independent placed pairs (no tile shared). A boundary that fails gets one more
  pair: with 3+ answers, the candidate nearest the outlier (largest studentized residual, r / sqrt(1 - h)); with 2,
  the next farthest-point spot. Fragments joined by settled boundaries are linked. Every placed pair stays its own
  ManualOffsets row, so the relaxation spreads the error over the many tiles instead of one overlap.
- Each round: for every fragment group not linked to the body (those bordering the body first, then the largest),
  pick one boundary (to the body if it borders it, else to its largest neighbour) and ask the pairs it still needs,
  independent of each other. At most MAX_PAIRS pairs per round. A group with a question still open waits.
- Start offset (James, 2026-12-03: "I'd like it if for pairs, phase correlation could be run and the suggested
  offset be the starting point. Run with no limits on min overlap or max overlap", and "If the phase correlation is
  not reasonably higher than stage placement in terms of the overall phase correlation scores of the mosaic, then
  use stage placement when prompting for pairs."). For each asked pair, nornir_imageregistration's FFT phase
  correlation (phasecorrelation.find_offset, min_overlap 0, max_overlap 1; tiles padded to twice their size so no
  placement wraps) runs on the two tiles at the crosscheck TSV's ds (4 for QuantMean, else 16; 16 for a TSV without
  the column), the resolution crosscheck_pairs.py and the calibration score at.
  The peak and the Stage offset are then scored with crosscheck's masked NCC on their overlaps
  (calibrate.masked_ncc_at). The question starts at the peak only when both hold:
    1. the peak's NCC is at or above the peak threshold for its overlap_frac (calibrate: p99 of the far pairs'
       best_ncc in its bin, never below MIN_NCC; a peak is a best over every placement, so its null is too), and
    2. it beats the Stage offset's NCC by the margin: the spread of that peak null in the peak's bin, null p99 minus
       null median, never below MARGIN_FLOOR (MARGIN_FLOOR alone without a calibrated null).
  Otherwise it starts at stage. The margin is the distance from a typical random match to the peak threshold on this
  section's texture: a peak that beats stage by less than that is no better than stage "in terms of the overall
  scores of the mosaic". Thin strips have a wider null, so they need a bigger lead. MARGIN_FLOOR (0.1 NCC) keeps a
  clean section, whose null is narrow, from switching to the peak on a lead its sub-pixel and warp noise can make.
  RC2 1240 (Leveled, 2026-12-03): null median 0.19-0.23 and p99 0.41-0.51 by bin, so margins 0.22-0.28 and
  threshold 0.51; round 1 started 17 of 24 pairs at the peak (NCC 0.74-0.95, 0.25-0.60 above stage) and 7 at stage
  (5 peaks on slivers of under 0.025 overlap that cannot be scored, one peak of NCC 0.01 at 0.65 overlap, and one
  0.77 peak only 0.18 above stage).
  Tiles: that level of RESCUE_SECTION_DIR / RESCUE_FILTER when set (exactly crosscheck's tiles), else that level of
  questions.tile_image's TilePyramid. With neither, phase correlation is not run, the question starts at
  stage, and plan says so.
- Each question shows tiles A (the side being joined to) and B (the unlinked side) alone, with versions "stage"
  (capture offset; only when the tiles overlap at Stage), "joined" (above; only when it differs from stage),
  "phase correlation <NCC>" (when it ran and found a scorable peak) and "layout" (current mosaic)
  only when the layout puts the two tiles in overlap: a layout far away is noise (q000652, RC3 1506 654/655, started
  at the layout (-6998, -6252) with the tiles far apart; its crosscheck peak was 0.39 and stage (-3604, 0) was the
  sensible start). The description says in one line which start was chosen and why. plan prints how many pairs
  start at the peak and at stage.
- plan and status print which trust rule applies (calibrated null p99 per overlap bin, or the fixed MIN_NCC), and
  status checks James's answers against it: his placements as null percentiles, crosscheck peaks more than
  calibrate.AGREE_PX off them, and any "no overlap" on a join the rule trusts. calibrate.py <config> prints it in full.
- Answer history first (James, 2026-12-08: check the review site's answer history before writing a round; RC3-v2
  1506: his Dec 3 piece placements q000590, q000591, q000467 never became ManualOffsets rows, and a round re-asked 7
  pairs across those piece edges). plan reads every answer on the service (REVIEW_KIT_URL, as review_client.py;
  GET /api/answers?since=..., paged, with a User-Agent: Cloudflare 403s Python's default one), keeps the latest answer
  of each image_overlap and layout_merge question on questions.volume / questions.section (mosaic questions only, not
  section-pair .stos ones), and fetches a question's
  payload only when it needs it (version offsets, piece tiles, layout_merge pieces). Nothing is cached between runs;
  when the service cannot be read, plan stops without writing a round. A pair is answered, and never asked, when:
    1. James answered that pair (placed, version, no overlap or remove) in any batch or round, or
    2. it crosses the edge of a piece he placed (placed, version or no overlap): an image_overlap piece question
       (B's tiles: payload.b.tiles; for older questions without the list, the moves[].tiles of a piece_moves.json
       apply record in out, the answers file's folder or the layout's folder; else the subject's tile items, and when
       those may be cut at the old 30-item cap, every pair touching them, with a warning naming the question), or a
       layout_merge question (any two of payload.pieces).
  Answers missing from the answers file and the offsets CSV are carried in as answers-file pairs (source "history";
  offsets writes their rows): a placed pair at his offset, "no overlap" as the drop row, remove as removed tiles. A
  piece "no overlap" carries a drop row for every Stage pair across the piece's edge (James, 2026-12-08). A
  placed piece or layout_merge answer, even one with some rows in the CSV already, carries the missing rows of every
  overlapping, not diagonal pair across its edge, derived on the question's layout (subject.transform.name, read from the
  layout's folder or RESCUE_SECTION_DIR; layout_merge also needs RESCUE_SECTION_DIR / RESCUE_FILTER to import
  layout_merge_batch's placement rules; without either, its pairs stay answered and no rows are carried). Such an
  answer is held for James instead (neither applied nor re-asked, listed with its question ids) when its implied
  move disagrees with the current layout by more than HOLD_PX and newer answers (pairs, pieces or layouts) sit on
  its tiles; and each of its derived rows is held on its own when that row is more than HOLD_PX from the current
  layout's offset for the pair and a newer answer touches either tile (RC3-v2 1506 q000590: the piece is about 120 px
  off as a whole, but 703|704, 704|734, 736|737 and others are 0.6-5.4 kpx off). Each edge pair gets the first
  of: held in the answers file (a pair record with a "held" reason, as RC3 writes them; neither carried nor asked),
  waiting on an open question, a tile removed, answered again later (a pair, or a later piece or layout across
  it), already in the CSV or the answers file, held (as above), carried; plan prints one line per edge pair.
- "No overlap" is kept (James, 2026-12-08) unless a relaxed layout built after his answer (the layout mosaic's
  mtime against the answer's "at") overlaps the two tiles and the crosscheck's ncc_at_layout passes the section's
  calibrated threshold; overlap alone is not enough. Then the pair is re-asked from the layout, naming his question,
  the overlap in px and the NCC; his drop row stays until he answers. An overlap of more than DUPLICATE_FRAC of the
  smaller tile is flagged as a possible duplicate capture (in the question and plan's line); James decides.
- A placement beats a "no overlap" for the same pair (or piece-edge pair) in any order, and of two placements the
  newer wins (James, Dispatcher #252: "If I gave a placement once, and no overlap another time, use the placement,
  otherwise newer placement is fine"): in the history guard (present), in collect, and in seam_cuts.james_pairs.
- Open questions supersede the history (one more request: GET /api/questions?status=open&volume=...). A pair an
  open question asks (two "tile N" subject items, else payload a/b labels) is "waiting on qNNN": neither carried nor
  asked. Such a pair question that re-asks part of a piece answer (RC3's q001238-q001240 of q000462) leaves the rest
  of that answer carried. A piece or layout_merge answer that an open question naming no pair re-asks (its id, or
  the short form q467, in the open question's parent, supersedes, batch name, description or version labels;
  q001156 re-asks the layout_merge q000951) carries none of its rows. Rows the guard carried in an earlier run that it would not carry now are taken back out of the answers file.
- Reimport: plan records each asked or answered pair's tile signature (the crosscheck TSV's stdA / stdB, with its ds,
  RESCUE_FILTER and CROSSCHECK_EXTREMA): no reads beyond the TSV. When a later TSV of the same ds, filter and mask
  gives either tile a std more than STD_CHANGED off, the tiles were reimported: the pair is asked again with a note,
  starting from his earlier offset (version "earlier answer"); its old row stays until he answers. A pair first seen
  after a reimport has no earlier signature, so that reimport is not detected.

Offsets: an image_overlap answer is B's image origin in A's image frame, full-res [dy, dx]; for same-size tiles that
is B's position minus A's, which is what a ManualOffsets row A B Y X holds (TileOffset). "no overlap" is the row
A B nan nan. A version answer uses that version's offset. Placements are used as James left them: in translate the
pair is a 10x spring, and the grid refine afterwards takes out the last pixels. offsets rewrites only the rows it
wrote before (comment "pair_rounds ..."): every other row stays as it is unless an answer in the answers file now
covers its pair, and rows read from the CSV are never written again.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import urllib.parse
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown
import calibrate

MAX_PAIRS = 24        # questions per round (James answers a round in one sitting)
MAX_REASKS = 2        # an unsure pair is asked again at most this many times
NEEDED = 2            # fewest independent placed pairs on a boundary of two multi-tile fragments (1 for a single tile)
TILES_PER_PAIR = 4    # about one placed pair per this many tiles along a boundary
MAX_NEEDED = 6        # most placed pairs a boundary needs
AGREE_PX = 150.0      # full-res px: placements on one boundary agree when their implied moves are this close (2), or
                      # each is this close to the trend of the others (3+)
JOINED_SAME_PX = 1.0  # a joined offset this close to Stage's is asked as a Stage neighbour
MARGIN_FLOOR = 0.1    # NCC: the phase-correlation peak must beat stage by at least this (see the docstring)
PC_DS = 16            # phase correlation and scoring downsample when the crosscheck TSV has no ds column
REVIEW_URL = "https://review.codepharm.net"  # review_client.py's default when REVIEW_KIT_URL is unset
HOLD_PX = 500.0       # full-res px: an old piece placement this far off the current layout, under newer pair answers,
                      # is held for James
OLD_ITEMS_CAP = 30    # piece questions before 2026-12-03 cut subject.items at 30 entries
STD_CHANGED = 0.02    # relative change of a tile's crosscheck std that means its image was reimported
EARLIER = "earlier answer"  # the version label of a pair re-asked after a reimport
OVERLAP_TYPES = ("image_overlap", "image_translation_transform")  # image_overlap: deprecated name (agent-hub 06c1fcf)
PLACEMENTS = ("placed", "version")  # answers that place B (a placement wins over a "no overlap": James, #252)
DUPLICATE_FRAC = 0.8  # a contradicted "no overlap" whose layout overlap covers more than this of the smaller tile is
                      # flagged as a possible duplicate capture (RC3-v2 1506 610|643: 3806 x 3759 px); James decides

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
                   cal: calibrate.Calibration | None = None, stage: dict[int, Box] | None = None,
                   cuts: set[tuple[int, int]] | None = None) -> list[list[int]]:
    """Fragments, largest first: fragments.json's open ones (when given), else groups of trusted joins; then split
    where the cut pairs (a, b), a < b, disconnect them (split_cuts)."""
    links = {(min(j["A"], j["B"]), max(j["A"], j["B"])) for j in joins if breakdown.trusted(j, cal)}
    if fragments is not None:
        groups = [[t for t in f["tiles"] if t in tiles] for f in fragments["fragments"].values()
                  if f.get("status", "open") == "open"]
        groups = [g for g in groups if g]
        seen = {t for g in groups for t in g}
        groups += [[t] for t in sorted(tiles - seen)]
        links |= set(adjacent_pairs(stage, tiles)) if stage else set()
    else:
        groups = breakdown.components(tiles, sorted(links))
    groups = split_cuts(groups, links, cuts or set())
    return sorted((sorted(g) for g in groups), key=lambda g: (-len(g), g[0]))


def split_cuts(groups: list[list[int]], links: set[tuple[int, int]], cuts: set[tuple[int, int]]) -> list[list[int]]:
    """Groups split where their cut links disconnect them, as breakdown.py split <name>:<a>-<b> does.

    A group holding cut pairs loses those links (breakdown.cut_links) and splits only where that disconnects it, and
    only when its links held it together before the cut. Scattered cuts in a 2-D grid of tiles usually leave it
    connected: it stays one fragment, and the cut's "nan nan" row still drops that offset in Translate."""
    out: list[list[int]] = []
    for g in groups:
        inside = set(g)
        mine = {c for c in cuts if c[0] in inside and c[1] in inside}
        if not mine:
            out.append(g)
            continue
        own = {lk for lk in links if lk[0] in inside and lk[1] in inside}
        parts = breakdown.cut_links(g, own, set(), mine) if len(breakdown.components(inside, list(own))) == 1 else [g]
        if len(parts) == 1:
            print(f"cuts {sorted(f'{a}-{b}' for a, b in mine)} leave the fragment of {len(g)} tiles connected; it "
                  f"stays one fragment (their nan rows drop those offsets in Translate)")
        out += parts
    return out


def offset(boxes: dict[int, Box], a: int, b: int) -> np.ndarray:
    """B's origin minus A's origin in a mosaic: B's image origin in A's frame for rigid tiles [dy, dx]."""
    return np.array([boxes[b][0] - boxes[a][0], boxes[b][1] - boxes[a][1]])


def pair_centre(boxes: dict[int, Box], a: int, b: int) -> np.ndarray:
    """Mid-point of the two tiles' box centres [y, x]."""
    ba, bb = boxes[a], boxes[b]
    return np.array([(ba[0] + ba[2] + bb[0] + bb[2]) / 4, (ba[1] + ba[3] + bb[1] + bb[3]) / 4])


def boxes_overlap(boxes: dict[int, Box], a: int, b: int) -> bool:
    """True when the two tiles' boxes overlap."""
    ba, bb = boxes[a], boxes[b]
    return min(ba[2], bb[2]) > max(ba[0], bb[0]) and min(ba[3], bb[3]) > max(ba[1], bb[1])


def touching(boxes: dict[int, Box], tiles: list[int], other: list[int]) -> set[int]:
    """The tiles whose boxes meet the bounding box of the other tiles' boxes (a body can hold a whole section)."""
    b = np.array([boxes[t] for t in other], dtype=float)
    y0, x0, y1, x1 = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
    return {t for t in tiles if boxes[t][2] > y0 and boxes[t][3] > x0 and boxes[t][0] < y1 and boxes[t][1] < x1}


def trend_check(centres: np.ndarray, moves: np.ndarray) -> tuple[float, int | None]:
    """How far a boundary's implied moves disagree, and the most likely outlier (index; None below 3 answers).

    1-2 moves: the largest distance from their median (the 2-answer agree test). 3+: the largest leave-one-out
    residual of a linear trend of each move component along the boundary (position = centre projected on the
    centres' principal axis), and the outlier is the largest studentized residual |r| / sqrt(1 - h)."""
    n = len(moves)
    if n < 3:
        return float(np.max(np.linalg.norm(moves - np.median(moves, axis=0), axis=1))) if n else 0.0, None
    c = centres - centres.mean(axis=0)
    _, s, vt = np.linalg.svd(c, full_matrices=False)
    t = c @ vt[0] if s[0] > 1e-6 else np.zeros(n)
    design = np.column_stack((np.ones(n), t)) if np.ptp(t) > 1e-6 else np.ones((n, 1))
    hat = design @ np.linalg.pinv(design)
    resid = np.linalg.norm(moves - hat @ moves, axis=1)
    keep = np.clip(1.0 - np.diag(hat), 1e-9, None)
    return float(np.max(resid / keep)), int(np.argmax(resid / np.sqrt(keep)))


def spread_pick(cands: list[tuple[tuple, int, int]], k: int, busy: set[int], anchors: list[np.ndarray],
                centre_of: Callable[[int, int], np.ndarray], radius: float,
                near: np.ndarray | None = None) -> list[tuple[int, int]]:
    """Up to k pairs (a, b) from cands [(score, a, b)] by farthest-point sampling over their centres.

    Each spot is the candidate farthest from the anchors (placed pairs and picks so far; with none, the one farthest
    from the candidates' middle), or, for the first pick when near is given, the candidate nearest that point.
    Within radius of the spot the lowest score wins, then the one nearest the spot. No tile is shared with busy or
    between picks."""
    busy = set(busy)
    anchors = list(anchors)
    out: list[tuple[int, int]] = []
    while len(out) < k:
        free = [c for c in cands if c[1] not in busy and c[2] not in busy]
        if not free:
            break
        pts = np.array([centre_of(a, b) for _, a, b in free])
        if near is not None:
            spot = pts[int(np.argmin(np.linalg.norm(pts - near, axis=1)))]
        elif anchors:
            dist = np.min(np.linalg.norm(pts[:, None] - np.array(anchors)[None], axis=2), axis=1)
            spot = pts[int(np.argmax(dist))]
        else:
            spot = pts[int(np.argmax(np.linalg.norm(pts - pts.mean(axis=0), axis=1)))]
        dist = np.linalg.norm(pts - spot, axis=1)
        _, _, a, b = min((c[0], float(d), c[1], c[2]) for c, d in zip(free, dist) if d <= radius + 1e-6)
        out.append((a, b))
        busy |= {a, b}
        anchors.append(centre_of(a, b))
        near = None
    return out


class Section:
    """The linkage state of one section: fragments, answers, settled boundaries and linked groups."""
    layout: dict[int, Box]
    stage: dict[int, Box]
    tiles: set[int]
    frags: list[list[int]]
    owner: dict[int, int]
    adjacent: list[tuple[int, int]]
    joined: dict[tuple[int, int], np.ndarray]
    candidates: list[tuple[int, int]]
    pairs: dict[str, dict]
    boundaries: dict[tuple[int, int], dict]
    group: dict[int, int]
    body: int
    joins: list[dict]
    cal: calibrate.Calibration
    pitch: float
    ds: int
    guard: HistoryGuard | None

    def __init__(self, layout: dict[int, Box], stage: dict[int, Box], joins: list[dict], fragments: dict | None,
                 answers: dict, guard: HistoryGuard | None = None) -> None:
        self.guard = guard
        self.pairs = answers.setdefault("pairs", {})
        removed = {int(t) for t in answers.get("removed", [])}
        self.layout, self.stage = layout, stage
        self.tiles = set(layout) - removed
        calibrate.add_stage_dist(joins, {t: (box[0], box[1]) for t, box in stage.items()})
        self.joins, self.cal = joins, calibrate.from_joins(joins)
        self.ds = crosscheck_ds(joins)
        cuts = {(min(p["a"], p["b"]), max(p["a"], p["b"])) for p in self.pairs.values() if p["status"] == "cut"}
        self.frags = base_fragments(self.tiles, joins, fragments, self.cal, stage, cuts)
        self.owner = {t: i for i, g in enumerate(self.frags) for t in g}
        self.adjacent = adjacent_pairs(stage, self.tiles)
        self.pitch = self._pitch()
        self._boundaries()
        self._groups()
        self._candidates()

    def _candidates(self) -> None:
        """The pairs a round may ask (module docstring): across a boundary with a placed pair, the pairs that overlap
        in the layout once the boundary's median move is applied to its second fragment (self.joined holds their
        offset there); across any other boundary, or one where that finds none, the Stage neighbours."""
        self.joined = {}
        for (fa, fb), bd in self.boundaries.items():
            dy, dx = bd["move"]
            boxes = {t: self.layout[t] for t in self.frags[fa]}
            boxes |= {t: (y0 + dy, x0 + dx, y1 + dy, x1 + dx) for t in self.frags[fb] for y0, x0, y1, x1 in [self.layout[t]]}
            near = touching(boxes, self.frags[fa], self.frags[fb]) | touching(boxes, self.frags[fb], self.frags[fa])
            for a, b in adjacent_pairs(boxes, near):
                if {self.owner[a], self.owner[b]} == {fa, fb}:
                    self.joined[(a, b)] = offset(boxes, a, b)
        rejoined = {frozenset((self.owner[a], self.owner[b])) for a, b in self.joined}
        self.candidates = [(a, b) for a, b in self.adjacent
                           if frozenset((self.owner[a], self.owner[b])) not in rejoined] + sorted(self.joined)

    def joined_offset(self, a: int, b: int) -> np.ndarray | None:
        """B's origin in A's frame in the joined layout (_candidates), or None when the pair is not a joined one."""
        if (a, b) in self.joined:
            return self.joined[(a, b)]
        if (b, a) in self.joined:
            return -self.joined[(b, a)]
        return None

    def _pitch(self) -> float:
        """Median Stage centre distance of adjacent pairs (full-res px)."""
        if not self.adjacent:
            return 0.0
        return float(np.median([np.linalg.norm(pair_centre(self.stage, a, a) - pair_centre(self.stage, b, b))
                                for a, b in self.adjacent]))

    def centre(self, a: int, b: int) -> np.ndarray:
        """A pair's Stage centre."""
        return pair_centre(self.stage, a, b)

    def needed(self, fa: int, fb: int) -> int:
        """Independent placed pairs a boundary needs: 1 for a single tile; else one per TILES_PER_PAIR tiles along
        it (the larger side's boundary tiles), within NEEDED..MAX_NEEDED and at most the smaller side's tiles."""
        if min(len(self.frags[fa]), len(self.frags[fb])) == 1:
            return 1
        lo, hi = set(), set()
        for a, b in self.adjacent:
            if {self.owner[a], self.owner[b]} == {fa, fb}:
                (lo if self.owner[a] == min(fa, fb) else hi).add(a)
                (lo if self.owner[b] == min(fa, fb) else hi).add(b)
        want = min(MAX_NEEDED, max(NEEDED, int(max(len(lo), len(hi)) / TILES_PER_PAIR + 0.5)))
        return max(1, min(want, len(lo), len(hi)))

    def _boundaries(self) -> None:
        """Placed answers grouped by the fragment pair they join, with independence and agreement (trend_check)."""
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
            centres = np.array([self.centre(a, b) for _, a, b in rows])
            spread, worst = trend_check(centres, moves)
            independent = min(len({a for _, a, _ in rows}), len({b for _, _, b in rows}))
            need = self.needed(fa, fb)
            self.boundaries[(fa, fb)] = {"pairs": len(rows), "independent": independent, "needed": need,
                                         "spread": spread, "agree": spread <= AGREE_PX,
                                         "settled": independent >= need and spread <= AGREE_PX,
                                         "move": np.median(moves, axis=0),
                                         "tiles": {t for _, a, b in rows for t in (a, b)},
                                         "centres": list(centres),
                                         "outlier": None if worst is None else centres[worst]}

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
        """0 for a fresh pair, 1 for a pair to ask again, None when it is answered (here or in the review history),
        open, held in the answers file ("held": the reason) or used up. A pair whose tiles were reimported since its
        answer, or whose "no overlap" a newer layout contradicts, is fresh."""
        p = self.pairs.get(key(a, b))
        if p is not None and p.get("held"):
            return None  # marked held in the answers file: James decides it elsewhere
        if p is not None and p["status"] in ("reimport", "contradicted"):
            return 0
        if self.guard is not None and self.guard.covers(a, b):
            return None
        if p is None:
            return 0
        if p["status"] == "unsure" and p.get("tries", 0) <= MAX_REASKS:
            return 1
        return None


def tsv_rows(joins: list[dict]) -> dict[tuple[int, int], dict]:
    """Crosscheck rows by (A, B), A < B."""
    return {(min(j["A"], j["B"]), max(j["A"], j["B"])): j for j in joins}


def crosscheck_ds(joins: list[dict]) -> int:
    """The downsample the crosscheck scored at (its ds column); PC_DS for a TSV without it."""
    ds = joins[0].get("ds", math.nan) if joins else math.nan
    return int(ds) if math.isfinite(ds) else PC_DS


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
        if p["status"] == "asked" and not p.get("held") and p["a"] in sec.owner and p["b"] in sec.owner:
            ga, gb = sec.group[sec.owner[p["a"]]], sec.group[sec.owner[p["b"]]]
            if ga != gb:
                waiting |= {ga, gb} - {sec.body}
    by_group: dict[int, dict[tuple[int, int], list]] = defaultdict(lambda: defaultdict(list))
    for a, b in sec.candidates:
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
            near = None
            if have is None:
                k, busy, anchors = need, set(), []
            else:
                busy, anchors = set(have["tiles"]), list(have["centres"])
                k = need - have["independent"] if have["agree"] else 1
                if not have["agree"] and have["outlier"] is not None:
                    near = have["outlier"]  # one more pair beside the outlier, not a new set
            k = max(1, min(k, max_pairs - len(out)))
            chosen = spread_pick(options[(f_in, f_out)], k, busy, anchors, sec.centre, sec.pitch, near)
            picked = [{"a": a, "b": b, "boundary": [f_out, f_in], "group": g} for a, b in chosen]
            if picked:
                used.add(frozenset((f_in, f_out)))
                out += picked
                break
    # a "no overlap" that a newer layout contradicts (check_no_overlap) is re-asked wherever it is
    asked = {key(p["a"], p["b"]) for p in out}
    for p in sec.pairs.values():
        a, b = p["a"], p["b"]
        if (p["status"] == "contradicted" and key(a, b) not in asked and len(out) < max_pairs and
                a in sec.owner and b in sec.owner and sec.askable(a, b) is not None):
            out.append({"a": a, "b": b, "boundary": [sec.owner[a], sec.owner[b]], "group": sec.group[sec.owner[b]]})
    return out


@dataclass
class Start:
    """Where a pair question starts, and why: the phase-correlation peak or the base offset (Stage, or the joined
    layout's for a pair across a boundary with a placed pair)."""
    label: str                      # the base ("stage" or "joined") or the phase-correlation version label
    reason: str                     # one line for the question description
    peak: np.ndarray | None = None  # phase-correlation peak, full-res [dy, dx] (B's origin in A's frame)
    peak_ncc: float = -math.inf
    peak_frac: float = 0.0
    stage_ncc: float = -math.inf    # NCC at the base offset
    threshold: float = math.nan
    margin: float = math.nan
    base: str = "stage"

    @property
    def at_peak(self) -> bool:
        """True when the question starts at the phase-correlation peak."""
        return self.label != self.base


def margin(cal: calibrate.Calibration, overlap_frac: float) -> float:
    """NCC lead the peak needs over stage: its peak bin's null p99 minus null median, never below MARGIN_FLOOR."""
    b = cal.peak_bin_of(overlap_frac)
    if not b.null.size:
        return MARGIN_FLOOR
    return max(MARGIN_FLOOR, float(b.quantile - np.median(b.null)))


def fmt(v: float) -> str:
    """An NCC for a description: two decimals, 'none' when it could not be scored."""
    return f"{v:.2f}" if math.isfinite(v) else "none"


def pc_label(ncc: float) -> str:
    """The phase-correlation version's label, with its NCC."""
    return f"phase correlation {ncc:.2f}" if math.isfinite(ncc) else "phase correlation (overlap too small to score)"


def decide_start(cal: calibrate.Calibration, peak: np.ndarray | None, peak_ncc: float, peak_frac: float,
                 stage_ncc: float, base: str = "stage") -> Start:
    """Start at the phase-correlation peak only when its NCC clears the peak threshold for its overlap and beats the
    base offset's NCC (stage_ncc; base "stage" or "joined") by margin(); otherwise at the base."""
    if peak is None:
        return Start(base, f"Start: {base} (phase correlation not run: no tiles)", stage_ncc=stage_ncc, base=base)
    need, lead = cal.peak_threshold(peak_frac), margin(cal, peak_frac)
    label = pc_label(peak_ncc)
    s = Start(base, "", peak, peak_ncc, peak_frac, stage_ncc, need, lead, base)
    gain = peak_ncc - stage_ncc if math.isfinite(peak_ncc) else -math.inf
    if not peak_ncc >= need:
        s.reason = (f"Start: {base} (phase correlation NCC {fmt(peak_ncc)} is below this section's peak threshold "
                    f"{need:.2f} for its overlap {peak_frac:.3f})")
    elif not gain >= lead:
        s.reason = (f"Start: {base} (phase correlation NCC {fmt(peak_ncc)} beats {base} {fmt(stage_ncc)} by less "
                    f"than the section's margin {lead:.2f})")
    else:
        s.label = label
        s.reason = (f"Start: phase correlation (NCC {fmt(peak_ncc)} >= threshold {need:.2f} at overlap "
                    f"{peak_frac:.3f}, and {fmt(gain)} above {base} {fmt(stage_ncc)}, margin {lead:.2f})")
    return s


class PairImages:
    """The section's tiles as crosscheck_pairs.py scored them (at its ds: 4 for QuantMean, else 16), for phase
    correlation and masked NCC."""
    pattern: str | None
    ds: int
    _cache: dict[int, tuple[np.ndarray, np.ndarray] | None]

    def __init__(self, questions: dict, ds: int = PC_DS) -> None:
        self.ds = ds
        self.pattern = self.find_pattern(questions, ds)
        self._cache = {}

    @staticmethod
    def find_pattern(questions: dict, ds: int = PC_DS) -> str | None:
        """The tile path pattern at ds: RESCUE_SECTION_DIR / RESCUE_FILTER's level ds when RESCUE_SECTION_DIR is
        set (RESCUE_FILTER is then required), else level ds of questions.tile_image's TilePyramid; None when
        neither has tiles."""
        if os.environ.get("RESCUE_SECTION_DIR"):
            import rescue_images
            folder = rescue_images.level_dir(os.environ["RESCUE_SECTION_DIR"], ds)
            return os.path.join(folder, "{tile:03d}.png") if os.path.isdir(folder) else None
        image = questions.get("tile_image", "")
        m = re.search(r"([\\/]TilePyramid[\\/])\d{3}([\\/])", image)
        if m is None:
            return None
        pattern = image[:m.start()] + f"{m.group(1)}{ds:03d}{m.group(2)}" + image[m.end():]
        return pattern if os.path.isdir(os.path.dirname(pattern)) else None

    def tile(self, t: int) -> tuple[np.ndarray, np.ndarray] | None:
        """(tile * mask, mask) as float32, as crosscheck_pairs.masked_tile; None when the image is missing."""
        if t not in self._cache:
            path = self.pattern.format(tile=t) if self.pattern else ""
            if not os.path.exists(path):
                self._cache[t] = None
            else:
                from nornir_imageregistration import noise_crush

                import rescue_images
                params = noise_crush.read_crush_params(path)
                a = rescue_images.read_tile(path, params)
                valid = rescue_images.valid_mask(a, params)
                if os.environ.get("CROSSCHECK_EXTREMA") == "1":
                    import nornir_imageregistration
                    valid = valid & np.asarray(nornir_imageregistration.CreateExtremaMask(a, mask=valid,
                                                                                          size_cutoff=0.01), dtype=bool)
                m = valid.astype(np.float32)
                self._cache[t] = (a * m, m)
        return self._cache[t]

    def phase_peak(self, a: int, b: int) -> np.ndarray | None:
        """nornir's FFT phase correlation of tile b against tile a with no overlap limits: B's origin in A's frame,
        full-res [dy, dx]; None without both tiles. Host-only (NumPy)."""
        ta, tb = self.tile(a), self.tile(b)
        if ta is None or tb is None:
            return None
        from nornir_imageregistration import phasecorrelation as pc
        h = 2 * max(ta[0].shape[0], tb[0].shape[0])
        w = 2 * max(ta[0].shape[1], tb[0].shape[1])
        pa = pc.pad_image_for_phase_correlation(ta[0], min_overlap=0.0, new_width=w, new_height=h, power_of_two=False)
        pb = pc.pad_image_for_phase_correlation(tb[0], min_overlap=0.0, new_width=w, new_height=h, power_of_two=False)
        record = pc.find_offset(pa, pb, min_overlap=0.0, max_overlap=1.0, target_shape=ta[0].shape,
                                source_shape=tb[0].shape)
        return np.asarray(record.peak, dtype=float) * self.ds

    def score(self, a: int, b: int, off: np.ndarray) -> tuple[float, float]:
        """crosscheck's masked NCC of b at off (full-res, B's origin in A's frame) and its overlap_frac."""
        ta, tb = self.tile(a), self.tile(b)
        if ta is None or tb is None:
            return -math.inf, 0.0
        return calibrate.masked_ncc_at(ta[0], ta[1], tb[0], tb[1], off, self.ds)

    def start(self, cal: calibrate.Calibration, stage: dict[int, Box], a: int, b: int,
              joined: np.ndarray | None = None) -> Start:
        """The pair's start (decide_start) from its phase-correlation peak and its base offset: the joined layout's
        (Section.joined_offset) when given, else Stage's."""
        base, st = ("stage", offset(stage, a, b)) if joined is None else ("joined", joined)
        pk = self.phase_peak(a, b)
        base_ncc = self.score(a, b, st)[0]
        if pk is None:
            return decide_start(cal, None, -math.inf, 0.0, base_ncc, base)
        peak_ncc, frac = self.score(a, b, pk)
        return decide_start(cal, pk, peak_ncc, frac, base_ncc, base)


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


def csv_pairs(path: str | None) -> dict[str, dict]:
    """The pairs a ManualOffsets CSV holds, as answers-file entries with source "csv" and the row's comment.

    A placed row is "placed" at its offset (B's origin in A's frame, as an answer); a "nan nan" row is "cut" when its
    comment starts with "cut" or "seam cut" (seam_cuts.py; a leading "#" ignored), else "no_overlap". qid is the first qNNN in the comment."""
    if not path or not os.path.exists(path):
        return {}
    from nornir_imageregistration.settings import LoadMosaicOffsets
    out: dict[str, dict] = {}
    for o in LoadMosaicOffsets(path):
        comment = (o.Comment or "").strip()
        p: dict = {"a": o.A, "b": o.B, "source": "csv", "comment": comment}
        if not o.IsNoOverlap:
            p |= {"status": "placed", "offset": [float(o.Y), float(o.X)]}
        else:
            # "seam cut" rows are seam_cuts.py's, not James's "no overlap"
            p["status"] = ("cut" if comment.lstrip("#").strip().lower().startswith(("cut", "seam cut"))
                           else "no_overlap")
        m = re.search(r"\bq\d+", comment)
        if m:
            p["qid"] = m.group(0)
        out[key(o.A, o.B)] = p
    return out


def add_csv_pairs(answers: dict, path: str | None) -> int:
    """Add the CSV's pairs that the answers file does not hold (csv_pairs); returns how many."""
    pairs = answers.setdefault("pairs", {})
    new = {k: p for k, p in csv_pairs(path).items() if k not in pairs}
    pairs |= new
    return len(new)


def without_csv(answers: dict) -> dict:
    """The answers file to save: the pairs read from the CSV left out (the CSV stays their record)."""
    return {**answers, "pairs": {k: p for k, p in answers.get("pairs", {}).items() if p.get("source") != "csv"}}


def csv_line(sec: Section) -> str:
    """One line on the pairs read from the offsets CSV."""
    n: dict[str, int] = defaultdict(int)
    for p in sec.pairs.values():
        if p.get("source") == "csv":
            n[p["status"]] += 1
    return (f"offsets CSV: {sum(n.values())} rows not in the answers file used as answers ({n['placed']} placed, "
            f"{n['no_overlap']} no overlap, {n['cut']} cut)")


def fetch_json(path: str) -> object:
    """GET a review-service path as JSON through the installed review_client.py, which signs in (the service answers
    401 to anonymous reads). Its errors stop the run with their message."""
    folder = os.environ.get("REVIEW_CLIENT") or os.path.expanduser("~/.review-kit")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    try:
        import review_client
    except ImportError as e:
        raise SystemExit(f"no review_client.py in {folder}: install it (review-service-questions skill, Scripts) or "
                         "set REVIEW_CLIENT to its folder") from e
    return review_client.call(path)


def tile_items(items: list) -> tuple[list[int], list[str]]:
    """A subject's "tile N" items as ids, and its other items (piece or region names)."""
    tiles, names = [], []
    for it in items or []:
        m = re.fullmatch(r"tile (\d+)", str(it))
        if m:
            tiles.append(int(m.group(1)))
        else:
            names.append(str(it))
    return tiles, names


class History:
    """James's latest answer to every image_overlap and layout_merge question on one section, from the review
    service; question payloads fetched on demand. Lives for one plan run (no cache on disk)."""
    volume: str
    section: int
    source: str
    latest: list[dict]
    open: list[dict]
    _fetch: Callable[[str], object]
    _questions: dict[str, dict]

    def __init__(self, volume: str, section: int, fetch: Callable[[str], object] = fetch_json) -> None:
        self.volume, self.section, self._fetch, self._questions = str(volume), int(section), fetch, {}
        self.source = os.environ.get("REVIEW_KIT_URL", REVIEW_URL).rstrip("/") if fetch is fetch_json else "fetch"
        rows: list[dict] = []
        since = 0
        while True:  # the service pages answers by cursor (500 at a time)
            doc = fetch(f"/api/answers?since={since}")
            page = (doc or {}).get("answers") or []
            rows += page
            nxt = int((doc or {}).get("cursor") or since)
            if not page or nxt <= since:
                break
            since = nxt
        latest: dict[str, dict] = {}
        for r in rows:
            s = r.get("subject") or {}
            if r.get("type") not in (*OVERLAP_TYPES, "layout_merge") or str(s.get("volume")) != self.volume or \
                    self.section not in {int(x) for x in s.get("sections") or []}:
                continue
            old = latest.get(r.get("id"))
            if old is None or r.get("cursor", 0) >= old.get("cursor", 0):
                latest[r["id"]] = r
        self.latest = sorted(latest.values(), key=lambda r: (r.get("cursor", 0), r["id"]))
        # the section's open (unanswered) questions: one request, filtered by volume on the service
        listed = (fetch(f"/api/questions?status=open&volume={urllib.parse.quote(self.volume)}") or {}).get("questions")
        self.open = [q for q in listed or [] if q.get("status", "open") == "open" and
                     str((q.get("subject") or {}).get("volume")) == self.volume and
                     self.section in {int(x) for x in (q.get("subject") or {}).get("sections") or []} and
                     ((q.get("subject") or {}).get("transform") or {}).get("kind", "mosaic") == "mosaic"]

    def question(self, qid: str) -> dict:
        """The question (with its payload) from the service, fetched once."""
        if qid not in self._questions:
            self._questions[qid] = self._fetch(f"/api/questions/{qid}") or {}
        return self._questions[qid]


@dataclass
class Placement:
    """A piece or layout answer of James's in the history: the pairs it answers and the rows it implies."""
    qid: str
    cursor: int
    kind: str                # "piece" (image_overlap of a piece), "layout_merge", or "items" (tile list incomplete)
    answer: str
    groups: list[set[int]]   # piece: [its tiles]; layout_merge: every piece's tiles; items: [the listed tiles]
    label: str = ""
    rows: list[tuple[int, int, np.ndarray]] = field(default_factory=list)
    moving: set[int] = field(default_factory=set)  # the tiles his answer moved (the rows' moving side)
    derived: bool = False                          # rows were worked out this run (so earlier carried ones can go)
    at: str = ""                                   # when he answered (the answer's "at")
    applied: bool = False                          # the CSV or the answers file already holds rows from this answer

    @property
    def tiles(self) -> set[int]:
        """Every tile the answer names."""
        return set().union(*self.groups) if self.groups else set()

    def crosses(self, a: int, b: int) -> bool:
        """True when the pair crosses the edge of a piece this answer placed (items: touches a listed tile)."""
        if self.kind == "items":
            return a in self.groups[0] or b in self.groups[0]
        if self.kind == "piece":
            return (a in self.groups[0]) != (b in self.groups[0])
        ia = next((i for i, g in enumerate(self.groups) if a in g), None)
        ib = next((i for i, g in enumerate(self.groups) if b in g), None)
        return ia is not None and ib is not None and ia != ib


@dataclass
class HistoryGuard:
    """What the review history says about a section's pairs (module docstring, "Answer history first")."""
    source: str
    answers: int = 0                                                     # answers on the section in the history
    direct: dict[str, list[str]] = field(default_factory=dict)           # pair key -> question ids that answered it
    placements: list[Placement] = field(default_factory=list)
    held: list[dict] = field(default_factory=list)                       # whole piece/layout answers held
    held_pairs: list[dict] = field(default_factory=list)                 # single derived rows held
    waiting: dict[str, str] = field(default_factory=dict)                # pair key -> open question asking it
    superseded: dict[str, list[str]] = field(default_factory=dict)       # answer qid -> open questions re-asking it
    carried: dict[str, int] = field(default_factory=lambda: defaultdict(int))  # status -> pairs carried this run
    uncarried: list[str] = field(default_factory=list)                   # earlier carried pairs taken back out
    removed: list[int] = field(default_factory=list)
    reimport: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    at_of: dict[int, str] = field(default_factory=dict)                  # question number -> its answer's "at"
    edges: list[dict] = field(default_factory=list)                      # each piece/layout edge pair's decision
    held_file: list[str] = field(default_factory=list)                   # pairs the answers file marks held
    contradicted: list[str] = field(default_factory=list)                # no-overlap pairs re-asked (newer layout)
    placed_pairs: set[str] = field(default_factory=set)                  # pairs James placed anywhere in the history

    def covers(self, a: int, b: int) -> list[str]:
        """The question ids that answered the pair (itself, or a piece edge it crosses) or ask it now (an open
        question: "waiting on qNNN"); empty when none."""
        out = [f"waiting on {self.waiting[key(a, b)]}"] if key(a, b) in self.waiting else []
        out += list(self.direct.get(key(a, b), []))
        out += [p.qid for p in self.placements if p.crosses(a, b)]
        return out

    def warn(self, text: str) -> None:
        """Record and print a warning."""
        self.warnings.append(text)
        print(f"WARNING: {text}")


def answer_translate(history: History, r: dict) -> np.ndarray | None:
    """The [dy, dx] of a placed answer, or of the version a version answer names (from its question's payload)."""
    data = r.get("data") or {}
    if r.get("answer") == "placed":
        t = (data.get("transform") or {}).get("translate")
        return None if t is None else np.asarray(t, dtype=float)
    if r.get("answer") == "version":
        payload = history.question(r["id"]).get("payload") or {}
        for v in payload.get("versions") or []:
            if v.get("label") == data.get("label"):
                t = (v.get("transform") or {}).get("translate") or v.get("offset")
                return None if t is None else np.asarray(t, dtype=float)
    return None


def apply_records(cfg: dict) -> dict[str, list[int]]:
    """Piece tile lists by question id from a piece_moves.json apply record ({"moves": [{"from": qid, "tiles"}]}) in
    the round folder, the answers file's folder or the layout's folder (the first found)."""
    for folder in (cfg.get("out"), os.path.dirname(cfg.get("answers") or ""), os.path.dirname(cfg.get("layout") or "")):
        path = os.path.join(folder, "piece_moves.json") if folder else ""
        rec = load_json(path)
        if isinstance(rec, dict):
            print(f"piece apply record: {path}")
            return {str(m["from"]): [int(t) for t in m["tiles"]] for m in rec.get("moves", []) if "from" in m}
    return {}


def layout_boxes_of(cfg: dict, shape: tuple[float, float]) -> Callable[[str], dict[int, Box] | None]:
    """A loader of a question's layout (subject.transform.name) by name, from the layout's folder or
    RESCUE_SECTION_DIR; None when neither has it. Each layout is read once per plan run."""
    cache: dict[str, dict[int, Box] | None] = {}

    def boxes_of(name: str) -> dict[int, Box] | None:
        if name not in cache:
            folders = [os.path.dirname(cfg["layout"]), os.environ.get("RESCUE_SECTION_DIR", "")]
            path = next((os.path.join(f, name) for f in folders if f and os.path.exists(os.path.join(f, name))), None)
            cache[name] = load_boxes(path, shape) if path else None
        return cache[name]
    return boxes_of


def edge_rows(base: dict[int, Box], piece: set[int], move: np.ndarray) -> list[tuple[int, int, np.ndarray]]:
    """Rows (a, b, B's origin in A's frame) of every overlapping, not diagonal pair across the piece's edge once the
    piece is moved by move on the base layout (the rest stays)."""
    placed = {t: (y0 + move[0], x0 + move[1], y1 + move[0], x1 + move[1]) if t in piece else (y0, x0, y1, x1)
              for t, (y0, x0, y1, x1) in base.items()}
    near = touching(placed, list(placed), [t for t in piece if t in placed])
    return [(a, b, offset(placed, a, b)) for a, b in adjacent_pairs(placed, near) if (a in piece) != (b in piece)]


def merge_placement(r: dict, q: dict, base: dict[int, Box] | None, guard: HistoryGuard) -> Placement | None:
    """A layout_merge answer: its pieces, and the rows between its moving pieces (layout_merge_batch's rules; kept
    pieces need scoring, so they carry no rows here)."""
    payload = q.get("payload") or {}
    pieces = payload.get("pieces") or []
    if not pieces:
        guard.warn(f"{r['id']} (layout_merge): no payload.pieces; its pairs are not checked")
        return None
    groups = [{int(t) for t in p.get("tiles") or []} for p in pieces]
    pl = Placement(r["id"], r.get("cursor", 0), "layout_merge", r["answer"], groups,
                   str(((q.get("subject") or r.get("subject") or {}).get("items") or [""])[0]))
    if r["answer"] not in ("placed", "version") or base is None:
        return pl
    if not (os.environ.get("RESCUE_SECTION_DIR") and os.environ.get("RESCUE_FILTER")):
        guard.warn(f"{r['id']} (layout_merge): RESCUE_SECTION_DIR / RESCUE_FILTER unset, so its rows are not derived; "
                   "its pairs stay answered")
        return pl
    import layout_merge_batch as lmb
    rec = {"layout": (q.get("subject") or {}).get("transform", {}).get("name", ""), "versions": payload.get("versions"),
           "pieces": {p["label"]: {k: p.get(k) for k in ("tiles", "start", "layout_origin", "fixed")} for p in pieces}}
    try:
        moves, moving, kept = lmb.placement(rec, {**r, "payload": payload})
        rows = lmb.merge_rows(base, rec, moves, moving, kept)
    except SystemExit as e:
        guard.warn(f"{r['id']} (layout_merge): rows not derived ({e}); its pairs stay answered")
        return pl
    pl.rows = [(m.a, m.b, m.offset) for m in rows if not m.kept]
    pl.moving = {int(t) for n in moving for t in rec["pieces"][n]["tiles"]}
    pl.derived = True
    return pl


def piece_placement(history: History, r: dict, q: dict, record: dict[str, list[int]], base: dict[int, Box] | None,
                    guard: HistoryGuard) -> Placement:
    """An image_overlap piece answer: the piece's tiles (payload.b.tiles, else the apply record, else the subject's
    tile items) and, for placed or version, the rows across its edge after the move (answer - start)."""
    payload = q.get("payload") or {}
    tiles, names = tile_items((q.get("subject") or r.get("subject") or {}).get("items"))
    listed = (payload.get("b") or {}).get("tiles")
    kind = "piece"
    if isinstance(listed, list) and listed:
        piece = {int(t) for t in listed}
    elif r["id"] in record:
        piece = set(record[r["id"]])
    else:
        piece = set(tiles)
        if len(tiles) + len(names) > OLD_ITEMS_CAP:
            kind = "items"
            guard.warn(f"{r['id']} ({names[0] if names else 'piece'}): no tile list in its payload or an apply record, "
                       f"and its {len(tiles)} subject tiles may be cut at {OLD_ITEMS_CAP} items; every pair touching "
                       "them counts as answered, and no rows are carried")
    pl = Placement(r["id"], r.get("cursor", 0), kind, r["answer"], [piece], names[0] if names else "")
    if kind != "piece" or r["answer"] not in ("placed", "version") or base is None:
        return pl
    t = answer_translate(history, r)
    if t is None:
        guard.warn(f"{r['id']} ({pl.label}): {r['answer']} answer without a translate; its pairs stay answered")
        return pl
    if not piece & set(base):
        guard.warn(f"{r['id']} ({pl.label}): none of its tiles is in its layout; no rows carried")
        return pl
    start = np.asarray((payload.get("start") or {}).get("translate") or [0.0, 0.0], dtype=float)
    pl.rows, pl.moving, pl.derived = edge_rows(base, piece, t - start), piece, True
    return pl


def refers_to(q: dict, qid: str) -> bool:
    """True when an open question re-asks an answer of question qid: qid (or its short form, q467 for q000467) in
    its parent, supersedes, batch name, description or version labels (RC3's re-asks of q000467: batch
    rc3v2-pairs-1506-r06-q467, version "your q000467", "you placed this pair in q000467")."""
    m = re.fullmatch(r"q0*(\d+)", qid)
    if m is None:
        return False
    pattern = re.compile(rf"(?<![A-Za-z0-9])q0*{m.group(1)}(?![0-9])")
    payload = q.get("payload") or {}
    text = [q.get("parent"), q.get("supersedes"), q.get("batch"), q.get("description")]
    text += [v.get("label") for v in payload.get("versions") or [] if isinstance(v, dict)]
    return any(pattern.search(str(t)) for t in text if t)


def tile_stds(joins: list[dict]) -> dict[int, float]:
    """Each tile's intensity std from the crosscheck TSV (stdA / stdB); empty for a TSV without them."""
    out: dict[int, float] = {}
    for j in joins:
        for t, k in ((j["A"], "stdA"), (j["B"], "stdB")):
            if k in j and math.isfinite(j[k]):
                out[int(t)] = float(j[k])
    return out


def image_sig(stds: dict[int, float], ds: int, a: int, b: int) -> dict | None:
    """The pair's tile signature (module docstring, "Reimport"); None when the TSV has no std for a tile."""
    if a not in stds or b not in stds:
        return None
    return {"ds": ds, "filter": os.environ.get("RESCUE_FILTER", ""),
            "extrema": os.environ.get("CROSSCHECK_EXTREMA") == "1", "std": {str(a): stds[a], str(b): stds[b]}}


def reimported(old: dict, new: dict) -> bool:
    """True when two signatures of the same ds, filter and mask differ by more than STD_CHANGED in a tile's std."""
    if any(old.get(k) != new.get(k) for k in ("ds", "filter", "extrema")):
        return False
    return any(abs(new["std"][t] - s) > STD_CHANGED * max(abs(s), 1e-6)
               for t, s in old.get("std", {}).items() if t in new["std"])


def check_reimport(answers: dict, stds: dict[int, float], ds: int, guard: HistoryGuard) -> None:
    """Mark answered pairs whose tiles changed since their signature ("reimport"), and record a signature on the
    answered pairs that have none."""
    for k, p in answers.get("pairs", {}).items():
        if p.get("source") == "csv" or p["status"] not in ("placed", "no_overlap"):
            continue
        sig = image_sig(stds, ds, p["a"], p["b"])
        if sig is None:
            continue
        if p.get("images") and reimported(p["images"], sig):
            p["prior"], p["prior_status"], p["status"] = p.get("offset"), p["status"], "reimport"
            guard.reimport.append(k)
        p["images"] = sig


def effective(p: dict) -> str:
    """A pair entry's answer meanwhile: its prior status while it is re-asked (reimport, contradicted, asked)."""
    if p.get("status") in ("reimport", "contradicted", "asked") and p.get("prior_status"):
        return p["prior_status"]
    return p.get("status", "")


def present(answers: dict, a: int, b: int, cursor: int, status: str = "",
            cursors: dict[int, int] | None = None) -> dict | None:
    """The pair's entry in the answers file or the CSV that a history answer (status, at cursor) would not replace;
    None when there is none. Replaced: an unsure or exhausted one, an older history one, and (James, Dispatcher #252,
    2026-12-08: "If I gave a placement once, and no overlap another time, use the placement, otherwise newer placement
    is fine") a "no overlap" by a placement in any order, an older placement by a newer one (cursors: question number
    -> cursor, for CSV rows). A placement is never replaced by a "no overlap"."""
    old = answers.get("pairs", {}).get(key(a, b))
    if old is None or old.get("held"):
        return old
    was = effective(old)
    if status == "no_overlap" and was == "placed":
        return old
    if status == "placed" and was == "no_overlap":
        return None
    if old.get("source") != "csv" and old["status"] in ("unsure", "exhausted"):
        return None
    if old.get("source") == "history" and old.get("cursor", -1) < cursor:
        return None
    old_cursor = old.get("cursor")
    if old_cursor is None:
        old_cursor = (cursors or {}).get(qnum(old.get("qid")))
    if status == "placed" and was == "placed" and old_cursor is not None and old_cursor < cursor:
        return None
    return old


def qnum(qid: str | None) -> int | None:
    """A question id's number (q000590 and q590 are both 590); None for anything else."""
    m = re.fullmatch(r"q0*(\d+)", qid or "")
    return int(m.group(1)) if m else None


def pair_of(q: dict) -> str | None:
    """The pair an image_overlap question asks (its two "tile N" subject items, else payload a/b labels), as a key;
    None for a piece, layout or other question."""
    if q.get("type") not in OVERLAP_TYPES:
        return None
    tiles, names = tile_items((q.get("subject") or {}).get("items"))
    if not names and len(tiles) == 2:
        return key(*tiles)
    payload = q.get("payload") or {}
    labels = [str((payload.get(f) or {}).get("label") or "") for f in ("a", "b")]
    tiles, names = tile_items(labels)
    return key(*tiles) if not names and len(tiles) == 2 else None


def removed_by(a: int, b: int, r: dict) -> list[int]:
    """The tiles a remove answer on pair (a, b) took out (data.frames, "b" by default)."""
    return [{"a": a, "b": b}[f] for f in (r.get("data") or {}).get("frames") or ["b"]]


def carry(answers: dict, a: int, b: int, status: str, off: np.ndarray | None, qid: str, cursor: int,
          comment: str, at: str = "", cursors: dict[int, int] | None = None) -> bool:
    """Add an answer from the history as an answers-file pair (source "history"), unless the pair already has an
    answer here or in the CSV that it does not replace (present)."""
    pairs = answers.setdefault("pairs", {})
    if present(answers, a, b, cursor, status, cursors) is not None:
        return False
    p: dict = {"a": a, "b": b, "status": status, "qid": qid, "cursor": cursor, "source": "history", "comment": comment}
    if at:
        p["at"] = at
    if off is not None:
        p["offset"] = [round(float(off[0]), 1), round(float(off[1]), 1)]
    pairs[key(a, b)] = p
    return True


def no_overlap_rows(stage: dict[int, Box], pl: Placement) -> list[tuple[int, int, None]]:
    """A piece's "no overlap": a drop row for every Stage pair across its edge (Stage neighbours, not diagonal).
    guard_history leaves out the pairs James answered again later."""
    piece = pl.groups[0] & set(stage)
    near = touching(stage, list(stage), list(piece)) if piece else set()
    return [(a, b, None) for a, b in adjacent_pairs(stage, near) if (a in piece) != (b in piece)]


def guard_history(cfg: dict, answers: dict, layout: dict[int, Box], joins: list[dict], history: History,
                  boxes_of: Callable[[str], dict[int, Box] | None],
                  stage: dict[int, Box] | None = None) -> HistoryGuard:
    """Check the review history against the answers file and the CSV (module docstring, "Answer history first"):
    which pairs are answered, which answers are carried in or held, and which pairs were reimported. Changes answers
    in place (carried pairs, removed tiles, reimport marks). stage: the Stage boxes, for a piece's "no overlap" rows
    (without them its edge pairs stay answered, with no rows)."""
    guard = HistoryGuard(history.source, len(history.latest))
    guard.at_of = {n: r.get("at") or "" for r in history.latest if (n := qnum(r["id"])) is not None}
    cursors = {n: r.get("cursor", 0) for r in history.latest if (n := qnum(r["id"])) is not None}
    # answers with rows in the CSV or collected here (rows this guard carried before are derived again each run)
    applied = {qnum(p.get("qid")) for p in answers.get("pairs", {}).values() if p.get("source") != "history"}
    record = None
    direct: list[tuple[int, int, str, int, str, np.ndarray | None, dict]] = []
    for r in history.latest:
        if ((r.get("subject") or {}).get("transform") or {}).get("kind", "mosaic") != "mosaic":
            continue  # a section-pair (.stos) question, not about this mosaic's tiles
        tiles, names = tile_items((r.get("subject") or {}).get("items"))
        ans = r.get("answer")
        if r["type"] in OVERLAP_TYPES and not names and len(tiles) == 2:
            if ans not in ("placed", "version", "no overlap", "remove"):
                continue  # unsure, not aligned and the like are not answers to the pair
            a, b = tiles
            guard.direct.setdefault(key(a, b), []).append(r["id"])
            direct.append((a, b, r["id"], r.get("cursor", 0), ans, answer_translate(history, r), r))
            continue
        if ans not in ("placed", "version", "no overlap"):
            continue
        q = history.question(r["id"])
        name = ((q.get("subject") or r.get("subject") or {}).get("transform") or {}).get("name")
        # an answer with rows in the CSV is derived too: its pairs without a row are checked one by one (RC3-v2 1506
        # q000590: its rows far off the layout had been left out of the CSV, and none was carried, held or listed)
        base = boxes_of(name) if name and ans != "no overlap" else None
        if name and base is None and ans != "no overlap":
            guard.warn(f"{r['id']}: its layout {name} is not in the layout's folder or RESCUE_SECTION_DIR; its pairs "
                       "stay answered, no rows carried")
        if r["type"] == "layout_merge":
            pl = merge_placement(r, q, base, guard)
        else:
            if record is None:
                record = apply_records(cfg)
            pl = piece_placement(history, r, q, record, base, guard)
        if pl is not None:
            pl.at, pl.applied = r.get("at") or "", qnum(r["id"]) in applied
            guard.placements.append(pl)
    # pairs James placed anywhere in the history (a pair answer or a placed piece or layout edge): a "no overlap"
    # never beats them, and they are never re-asked as a contradicted "no overlap"
    guard.placed_pairs = {key(a, b) for a, b, _, _, ans, *_ in direct if ans in PLACEMENTS}
    guard.placed_pairs |= {key(a, b) for pl in guard.placements if pl.answer in PLACEMENTS for a, b, _ in pl.rows}
    # a piece's "no overlap" is kept like a placement: a nan row for each Stage pair across its edge (James, 2026-12-08)
    for pl in guard.placements:
        if pl.answer == "no overlap" and pl.kind == "piece" and stage:
            pl.rows, pl.derived = no_overlap_rows(stage, pl), True
    # an open question supersedes the history: a pair it asks is waiting on it; a piece or layout answer it re-asks
    # (refers to its id) carries no rows
    for q in history.open:
        k = pair_of(q)
        if k is not None:
            guard.waiting.setdefault(k, q["id"])
    pairs = answers.get("pairs", {})
    guard.held_file = sorted(k for k, p in pairs.items() if p.get("held"))

    def decide(pl: Placement, a: int, b: int, text: str) -> None:
        guard.edges.append({"qid": pl.qid, "label": pl.label, "pair": key(a, b), "a": a, "b": b, "decision": text})

    for pl in guard.placements:
        # a re-ask that names its pair (RC3's no-overlap re-asks q001238-q001240 of q000462) makes only that pair wait;
        # one that doesn't (a layout_merge re-ask, q001156 of q000951) supersedes the whole answer
        reasks = [q["id"] for q in history.open if refers_to(q, pl.qid) and pair_of(q) is None]
        if reasks:
            guard.superseded[pl.qid] = reasks
            for a, b, _ in pl.rows:
                decide(pl, a, b, f"not carried: {pl.qid} is re-asked by open {', '.join(reasks)}")
            pl.rows, pl.derived = [], True

    def newer_on(pl: Placement, tiles: set[int]) -> list[str]:
        """Answers after pl (pairs, pieces and layouts) that touch any of the tiles."""
        out = {qid for a, b, qid, cur, *_ in direct if cur > pl.cursor and (a in tiles or b in tiles)}
        out |= {o.qid for o in guard.placements if o.cursor > pl.cursor and o.tiles & tiles}
        return sorted(out)

    gone = {int(t): "answers file" for t in answers.get("removed", [])}
    gone |= {t: qid for a, b, qid, _, ans, _, r in direct if ans == "remove" for t in removed_by(a, b, r)}
    for pl in guard.placements:
        # held as a whole: the answer's move of its moving side is far from the current layout's, under newer answers
        # (not for an answer already in the CSV: its missing rows are checked pair by pair below)
        on_layout = [(off - offset(layout, a, b)) * (1.0 if b in pl.moving else -1.0)
                     for a, b, off in pl.rows if off is not None and a in layout and b in layout]
        dist = float(np.linalg.norm(np.median(np.array(on_layout), axis=0))) if on_layout else 0.0
        newer = newer_on(pl, pl.tiles) if dist > HOLD_PX and not pl.applied else []
        if newer:
            guard.held.append({"qid": pl.qid, "label": pl.label, "kind": pl.kind, "tiles": len(pl.tiles),
                               "off_layout_px": round(dist), "newer": newer})
            for a, b, off in pl.rows:
                px = f"; this pair {round(float(np.linalg.norm(off - offset(layout, a, b))))} px" \
                    if off is not None and a in layout and b in layout else ""
                decide(pl, a, b, f"held: the whole answer is {round(dist)} px off the current layout under newer "
                                 f"answers ({', '.join(newer[:4])}){px}")
            pl.rows = []
            continue
        # pair by pair (the first that applies): held in the answers file, waiting on an open question, a tile
        # removed, answered again later, already in the CSV or the answers file, held (a row far from the current
        # layout's offset for the pair, under newer answers on its tiles), else carried
        keep = []
        for a, b, off in pl.rows:
            k = key(a, b)
            status = "placed" if off is not None else "no_overlap"
            # a placement wins over a "no overlap" in any order; otherwise the newer answer wins (James, #252)
            placed_by = [qid for x, y, qid, _, ans, *_ in direct if key(x, y) == k and ans in PLACEMENTS]
            placed_by += [o.qid for o in guard.placements if o is not pl and o.answer in PLACEMENTS and
                          o.crosses(a, b)]
            later = [qid for x, y, qid, cur, ans, *_ in direct if key(x, y) == k and cur > pl.cursor and
                     (status == "no_overlap" or ans != "no overlap")]
            later += [o.qid for o in guard.placements if o.cursor > pl.cursor and o.crosses(a, b) and
                      (status == "no_overlap" or o.answer != "no overlap")]
            old = present(answers, a, b, pl.cursor, status, cursors)
            own = old is not None and old.get("source") == "history" and old.get("qid") == pl.qid
            dev = float(np.linalg.norm(off - offset(layout, a, b))) \
                if off is not None and a in layout and b in layout else 0.0
            newer = newer_on(pl, {a, b}) if dev > HOLD_PX else []
            px = f" ({round(dev)} px off the current layout)" \
                if off is not None and a in layout and b in layout else ""
            # removed: in a remove answer or the answers file, or (with a layout) not in the current layout
            out = [(t, gone[t]) for t in (a, b) if t in gone] + \
                  [(t, "not in the current layout") for t in (a, b) if layout and t not in layout and t not in gone]
            if (pairs.get(k) or {}).get("held"):
                decide(pl, a, b, f"held (answers file): {pairs[k]['held']}{px}")
            elif k in guard.waiting:
                decide(pl, a, b, f"waiting on {guard.waiting[k]}{px}")
            elif out:
                decide(pl, a, b, f"not carried: tile {out[0][0]} removed ({out[0][1]})")
            elif status == "no_overlap" and placed_by:
                decide(pl, a, b, f"not carried: James placed it ({', '.join(sorted(set(placed_by)))}); a placement "
                                 "wins over no overlap")
            elif later:
                decide(pl, a, b, f"not carried: answered again later ({', '.join(later)}){px}")
            elif old is not None and not own:
                decide(pl, a, b, f"already present ({old.get('source', 'answers file')} {old['status']}"
                                 f"{' ' + old['qid'] if old.get('qid') else ''}){px}")
            elif newer:
                guard.held_pairs.append({"qid": pl.qid, "pair": k, "off_layout_px": round(dev), "newer": newer})
                decide(pl, a, b, f"held: {round(dev)} px off the current layout, newer answers on its tiles "
                                 f"({', '.join(newer[:4])})")
            else:
                keep.append((a, b, off))
                decide(pl, a, b, ("carried" if old is None else f"carried in an earlier run ({old['status']})") +
                       ("" if off is not None else ", no overlap") + px)
        pl.rows = keep
    # earlier carried rows that this run would not carry (waiting, held, re-asked) come back out
    carrying = {(pl.qid, key(a, b)) for pl in guard.placements for a, b, _ in pl.rows}
    derived = {pl.qid for pl in guard.placements if pl.derived}
    for k, p in list(answers.get("pairs", {}).items()):
        if p.get("source") == "history" and (k in guard.waiting or
                                             (p.get("qid") in derived and (p.get("qid"), k) not in carrying)):
            del answers["pairs"][k]
            guard.uncarried.append(k)
    # carry, oldest first, so a newer answer about the same pair wins
    events = [(cur, 0, (a, b, qid, ans, off, r)) for a, b, qid, cur, ans, off, r in direct
              if key(a, b) not in guard.waiting]
    events += [(pl.cursor, 1, pl) for pl in guard.placements if pl.rows]
    for cur, kind, ev in sorted(events, key=lambda e: (e[0], e[1])):
        if kind == 1:
            for a, b, off in ev.rows:
                if key(a, b) in guard.waiting:
                    continue
                status = "placed" if off is not None else "no_overlap"
                note = f"James {ev.qid} ({ev.kind} {ev.label} edge{'' if off is not None else ', no overlap'})"
                if carry(answers, a, b, status, off, ev.qid, cur, note, ev.at, cursors):
                    guard.carried[status] += 1
            continue
        a, b, qid, ans, off, r = ev
        if ans == "remove":
            for t in removed_by(a, b, r):
                if t not in answers.setdefault("removed", []):
                    answers["removed"].append(t)
                    guard.removed.append(t)
        elif ans == "no overlap":
            guard.carried["no_overlap"] += carry(answers, a, b, "no_overlap", None, qid, cur, f"James {qid}",
                                                 r.get("at") or "", cursors)
        elif off is None:
            guard.warn(f"{qid} ({a}|{b}): {ans} answer without an offset (version not in its payload); the pair stays "
                       "answered, no row carried")
        else:
            guard.carried["placed"] += carry(answers, a, b, "placed", off, qid, cur, f"James {qid}", r.get("at") or "",
                                             cursors)
    return guard


def answered_at(guard: HistoryGuard, p: dict) -> datetime | None:
    """When James gave the pair's answer: its question's "at" in the history, else the pair's own record."""
    at = guard.at_of.get(qnum(p.get("qid"))) or p.get("at") or ((p.get("history") or [{}])[-1].get("at"))
    try:
        t = datetime.fromisoformat(str(at)) if at else None
    except ValueError:
        return None
    return t.replace(tzinfo=UTC) if t is not None and t.tzinfo is None else t


def overlap_hw(boxes: dict[int, Box], a: int, b: int) -> tuple[int, int]:
    """Height and width (full-res px) of the two tiles' overlap in the layout."""
    (ay0, ax0, ay1, ax1), (by0, bx0, by1, bx1) = boxes[a], boxes[b]
    return round(min(ay1, by1) - max(ay0, by0)), round(min(ax1, bx1) - max(ax0, bx0))


def check_no_overlap(sec: Section, guard: HistoryGuard, layout_mtime: float) -> None:
    """Mark for re-asking ("contradicted") each "no overlap" of James's that a relaxed layout built after his answer
    contradicts: the layout overlaps the two tiles and the crosscheck's ncc_at_layout passes the section's calibrated
    threshold (James, 2026-12-08). Overlap alone isn't enough: Translate puts tiles near their Stage neighbours
    whatever the rows say. His row stays until he answers again."""
    built = datetime.fromtimestamp(layout_mtime, tz=UTC)
    rows = tsv_rows(sec.joins)
    for k, p in sec.pairs.items():
        a, b = p["a"], p["b"]
        if p["status"] != "no_overlap" or p.get("held") or a not in sec.tiles or b not in sec.tiles or \
                k in guard.placed_pairs:
            continue  # (a pair he also placed keeps his placement: no re-ask)
        at = answered_at(guard, p)
        j = rows.get((min(a, b), max(a, b)))
        if at is None or at >= built or j is None or not boxes_overlap(sec.layout, a, b):
            continue
        ncc, frac = j.get("ncc_at_layout", math.nan), j.get("overlap_frac", math.nan)
        if not (math.isfinite(ncc) and math.isfinite(frac)) or ncc < sec.cal.threshold(frac):
            continue
        h, w = overlap_hw(sec.layout, a, b)
        smaller = min((y1 - y0) * (x1 - x0) for y0, x0, y1, x1 in (sec.layout[a], sec.layout[b]))
        p["prior_status"], p["prior"], p["status"] = "no_overlap", None, "contradicted"
        p["contradicted"] = {"qid": p.get("qid", ""), "overlap": [h, w], "ncc": round(float(ncc), 2),
                             "duplicate": h * w > DUPLICATE_FRAC * smaller}
        guard.contradicted.append(k)


def history_lines(guard: HistoryGuard, sec: Section) -> list[str]:
    """plan's report on the answer history: counts, then each held answer."""
    fresh = [(a, b) for a, b in sec.candidates
             if sec.pairs.get(key(a, b), {}).get("status") not in ("reimport", "contradicted")]
    waiting = sum(key(a, b) in guard.waiting for a, b in fresh)
    covered = sum(bool(guard.covers(a, b)) and key(a, b) not in guard.waiting for a, b in fresh)
    ids = lambda qids: f"{', '.join(qids[:8])}{' ...' if len(qids) > 8 else ''}"
    lines = [(f"answer history ({guard.source}): {guard.answers} answers on this section, {len(guard.direct)} pairs "
              f"answered directly, {len(guard.placements)} piece/layout answers, {len(guard.waiting)} pairs asked in "
              "open questions"),
             (f"answered in history: {covered} candidate pairs not asked; waiting on open questions: {waiting}; "
              f"carried rows: {sum(guard.carried.values())} ({guard.carried['placed']} placed, "
              f"{guard.carried['no_overlap']} no overlap), {len(guard.removed)} removed tiles, "
              f"{len(guard.uncarried)} earlier carried rows taken back out; held for James: {len(guard.held)} answers, "
              f"{len(guard.held_pairs)} pairs, {len(guard.held_file)} pairs held in the answers file; re-asked after "
              f"reimport: {len(guard.reimport)}; no overlap re-asked (a newer layout overlaps with matching "
              f"texture): {len(guard.contradicted)}")]
    candidates = set(sec.candidates)
    stage_pairs = set(sec.adjacent)
    for e in guard.edges:
        a, b = e["a"], e["b"]
        pair = (min(a, b), max(a, b))
        why = ""
        if pair not in candidates and (pair[1], pair[0]) not in candidates:
            why = ("tile removed or not in the current layout" if a not in sec.tiles or b not in sec.tiles else
                   "not Stage neighbours, and not overlapping where the boundary's placed pairs put it"
                   if pair not in stage_pairs else
                   "its fragments are rejoined by placed pairs and it does not overlap there")
            why = f"; not a candidate: {why}"
        lines.append(f"  edge {e['pair']} of {e['qid']}{' ' + e['label'] if e['label'] else ''}: {e['decision']}{why}")
    for k in guard.held_file:
        lines.append(f"  held (answers file): {k}: {sec.pairs[k]['held']}")
    for k in guard.contradicted:
        c = sec.pairs[k]["contradicted"]
        lines.append(f"  re-ask {k}: no overlap in {c['qid']}, but the layout overlaps them by {c['overlap'][0]} x "
                     f"{c['overlap'][1]} px with NCC {c['ncc']}{'; possible duplicate' if c.get('duplicate') else ''}")
    for qid, reasks in guard.superseded.items():
        lines.append(f"  not carried: {qid} is re-asked by open {ids(reasks)}")
    for h in guard.held:
        lines.append(f"  held for James: {h['qid']} ({h['kind']} {h['label']}, {h['tiles']} tiles) is "
                     f"{h['off_layout_px']} px off the current layout and newer answers sit on its tiles "
                     f"({ids(h['newer'])}); not applied, not re-asked")
    for h in guard.held_pairs:
        lines.append(f"  held for James: {h['pair']} from {h['qid']} is {h['off_layout_px']} px off the current "
                     f"layout and newer answers touch its tiles ({ids(h['newer'])}); not applied, not re-asked")
    return lines


def section_of(cfg: dict, history: History | None = None,
               boxes_of: Callable[[str], dict[int, Box] | None] | None = None) -> tuple[Section, dict, dict]:
    """Load the section's state from the config: (section, answers with the offsets CSV's other rows, crosscheck
    rows). With the review history, the answers first get guard_history and check_reimport (sec.guard)."""
    answers = load_json(cfg["answers"], {"rounds": [], "pairs": {}, "removed": []})
    add_csv_pairs(answers, cfg.get("offsets_csv"))
    joins = breakdown.read_joins(cfg["crosscheck"])
    shape = tile_shape(cfg["questions"], sorted({j["A"] for j in joins} | {j["B"] for j in joins}))
    layout, stage = load_boxes(cfg["layout"], shape), load_boxes(cfg["stage"], shape)
    guard = None
    if history is not None:
        guard = guard_history(cfg, answers, layout, joins, history, boxes_of or layout_boxes_of(cfg, shape), stage)
        check_reimport(answers, tile_stds(joins), crosscheck_ds(joins), guard)
    sec = Section(layout, stage, joins, load_json(cfg.get("fragments")), answers, guard)
    if guard is not None:
        check_no_overlap(sec, guard, os.path.getmtime(cfg["layout"]))
    return sec, answers, tsv_rows(joins)


def round_spec(cfg: dict, sec: Section, picked: list[dict], n: int, images: PairImages | None = None) -> dict:
    """A build_questions.py spec for the round; records each pair's versions and start in the answers file.

    images: the section's tiles for phase correlation (PairImages); None or without tiles, every pair starts
    at stage."""
    q = cfg["questions"]
    spec = {k: v for k, v in q.items()}
    spec |= {"out": os.path.join(cfg["out"], f"round_{n:02d}"), "batch": f"{cfg['batch']}-r{n:02d}", "questions": []}
    stds = tile_stds(sec.joins)
    for p in picked:
        a, b = p["a"], p["b"]
        joined = sec.joined_offset(a, b)
        stage_off = offset(sec.stage, a, b)
        if joined is not None and np.linalg.norm(joined - stage_off) <= JOINED_SAME_PX:
            joined = None  # the placed pairs agree with Stage here: ask it as a Stage neighbour
        st = images.start(sec.cal, sec.stage, a, b, joined) if images is not None and images.pattern else             decide_start(sec.cal, None, -math.inf, 0.0, -math.inf, "stage" if joined is None else "joined")
        versions = {"stage": stage_off} if boxes_overlap(sec.stage, a, b) else {}
        if joined is not None:
            versions["joined"] = joined
        if st.peak is not None:
            versions[pc_label(st.peak_ncc)] = st.peak
        if boxes_overlap(sec.layout, a, b):
            versions["layout"] = offset(sec.layout, a, b)
        prev = sec.pairs.get(key(a, b), {})
        again = prev.get("status") == "reimport"
        if again and prev.get("prior") is not None:
            # his earlier placement, as B's origin in this question's A frame
            versions[EARLIER] = np.asarray(prev["prior"], dtype=float) * (1.0 if prev["a"] == a else -1.0)
        versions = {k: [round(float(v[0]), 1), round(float(v[1]), 1)] for k, v in versions.items()}
        start_label = EARLIER if EARLIER in versions else st.label
        reason = st.reason if start_label == st.label else \
            f"Re-asked after reimport, starting from your earlier offset {versions[EARLIER]}"
        if again and start_label == st.label:
            reason = f"Re-asked after reimport (your earlier answer: no overlap). {st.reason}"
        contra = prev.get("contradicted") if prev.get("status") == "contradicted" else None
        if contra and "layout" in versions:
            # James, 2026-12-08: kept unless a newer relaxed layout overlaps the tiles with matching texture
            start_label = "layout"
            reason = (f"You answered no overlap in {contra['qid']}; the relaxed layout overlaps them by "
                      f"{contra['overlap'][0]} x {contra['overlap'][1]} px and the texture matches (NCC "
                      f"{contra['ncc']:.2f}). " +
                      ("The tiles overlap almost completely: possibly the same area captured twice. "
                       if contra.get("duplicate") else "") + "Starting at the layout")
        size = len(sec.group_tiles(p["group"]))
        side = "the main body" if sec.group[sec.owner[a]] == sec.body else             f"a group of {len(sec.group_tiles(sec.group[sec.owner[a]]))} tiles"
        shown = "\n".join(f"- {text}" for k, text in (
            ("stage", "stage = capture position"),
            ("joined", "joined = current mosaic with this boundary's placed pairs applied"),
            ("peak", "phase correlation = FFT peak with its NCC"),
            ("layout", "layout = current mosaic"),
            (EARLIER, f"{EARLIER} = your placement before the tiles were reimported"))
            if k in versions or (k == "peak" and st.peak is not None))
        where = f"its Stage neighbour in {side}" if joined is None else             f"in {side}, next to it once the placed pairs on this boundary are applied"
        about = f"tile {b} belongs to a group of {size} tile(s) not yet linked to the main body; tile {a} is {where}" \
            if not contra else f"tiles {a} and {b}, which you answered before"
        spec["questions"].append({
            "a": a, "b": b, "start": {"label": start_label, "offset": versions[start_label]},
            "versions": [{"label": k, "offset": v} for k, v in versions.items()],
            # Markdown (James, q001104): paragraphs split by blank lines, versions as a list.
            "description": (f"Pair round {n}: {about}. Place B where its texture continues A's, "
                            f"or answer 'no overlap'.\n\nVersions:\n\n{shown}\n\n{reason}.")})
        print(f"  {a}|{b}: {reason}")
        sig = image_sig(stds, sec.ds, a, b)
        sec.pairs[key(a, b)] = {"a": a, "b": b, "status": "asked", "tries": prev.get("tries", 0), "round": n,
                                "versions": versions, "start": start_label, "history": prev.get("history", []),
                                **({"cursor": prev["cursor"]} if "cursor" in prev else {}),
                                **({"images": sig} if sig else {}),
                                **({k: prev[k] for k in ("prior", "prior_status", "qid", "contradicted") if k in prev}
                                   if again or contra else {})}
    return spec


def plan(cfg: dict) -> str | None:
    """Choose the next round and write its spec; returns the spec path (None when nothing is left to ask).

    The review service's answer history is read first (module docstring, "Answer history first"); plan stops
    without a round when it cannot be read."""
    q = cfg["questions"]
    try:
        history = History(q["volume"], q["section"], fetch_json)
    except (OSError, ValueError) as e:
        raise SystemExit(f"answer history unreadable ({os.environ.get('REVIEW_KIT_URL', REVIEW_URL)}: {e}); no round "
                         "written. Set REVIEW_KIT_URL (https://review.codepharm.net from the build hosts).") from e
    sec, answers, rows = section_of(cfg, history)
    print(sec.cal.summary())
    print(csv_line(sec))
    for line in history_lines(sec.guard, sec):
        print(line)
    picked = choose(sec, rows)
    if not picked:
        print("nothing to ask this round")
        status_of(sec)
        save_json(cfg["answers"], without_csv(answers))  # carried history answers and signatures
        return None
    n = len(answers.setdefault("rounds", [])) + 1
    images = PairImages(cfg["questions"], sec.ds)
    if images.pattern is None:
        print(f"PHASE CORRELATION NOT RUN: no ds{sec.ds} tiles (set RESCUE_SECTION_DIR and RESCUE_FILTER as for "
              "crosscheck_pairs.py, or use a TilePyramid tile_image); every pair starts at stage")
    else:
        print(f"phase correlation and scoring at ds{images.ds}: {images.pattern}")
    spec = round_spec(cfg, sec, picked, n, images)
    starts = [sec.pairs[key(p["a"], p["b"])]["start"] for p in picked]
    at_peak = sum(s not in ("stage", "joined") for s in starts)
    print(f"starts: {at_peak} at the phase-correlation peak, {len(starts) - at_peak} at stage or joined")
    answers["rounds"].append({"round": n, "batch": spec["batch"], "pairs": [key(p["a"], p["b"]) for p in picked]})
    os.makedirs(cfg["out"], exist_ok=True)
    path = os.path.join(cfg["out"], f"round_{n:02d}.spec.json")
    save_json(path, spec)
    save_json(cfg["answers"], without_csv(answers))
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
    elif answer == "no overlap" and effective(pair) == "placed" and pair.get("offset", pair.get("prior")) is not None:
        # James, Dispatcher #252: "If I gave a placement once, and no overlap another time, use the placement"
        pair["offset"] = pair.get("offset") if pair.get("offset") is not None else pair["prior"]
        pair["status"] = "placed"
        placed_in = [h["id"] for h in pair["history"] if h.get("answer") in PLACEMENTS and h.get("id")]
        if placed_in:
            pair["qid"] = placed_in[-1]  # the row stays his placement's
        print(f"  {pair['a']}|{pair['b']}: no overlap after his placement; the placement stays")
    elif answer == "no overlap":
        pair["status"] = "no_overlap"
        pair.pop("offset", None)
    elif answer == "remove":
        # data.frames names the tiles taken out: "b" (green, the default for answers before 2026-12-05), "a"
        # (magenta) or both (James, 2026-12-05, q000824). A reversed question showed the pair as (B, A).
        shown = {"a": pair["b"], "b": pair["a"]} if reverse else {"a": pair["a"], "b": pair["b"]}
        pair["status"] = "removed"
        for frame in data.get("frames") or ["b"]:
            if shown[frame] not in answers.setdefault("removed", []):
                answers["removed"].append(shown[frame])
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
        if line.get("type", "image_overlap") not in OVERLAP_TYPES:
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
    """TileOffset rows for every placed or no-overlap pair answered here (not the rows read from the CSV)."""
    from nornir_imageregistration.settings import TileOffset
    out = []
    for p in sorted(answers.get("pairs", {}).values(), key=lambda p: (min(p["a"], p["b"]), max(p["a"], p["b"]))):
        if p.get("source") == "csv":
            continue
        tag = f"pair_rounds {'history ' if p.get('source') == 'history' else ''}{p.get('qid', '')}".strip()
        status, off = p["status"], p.get("offset")
        if status in ("reimport", "contradicted", "asked") and p.get("prior_status"):
            status, off = p["prior_status"], p.get("prior")  # re-asked (reimport, newer layout): his row stays meanwhile
        if status == "placed":
            out.append(TileOffset(A=p["a"], B=p["b"], Y=float(off[0]), X=float(off[1]), Comment=tag))
        elif status == "no_overlap":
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
    waiting = sum(p["status"] == "asked" and not p.get("held") for p in sec.pairs.values())
    held = sum(bool(p.get("held")) for p in sec.pairs.values())
    left = sec.unlinked()
    rows = []
    for g in left:
        tiles = sec.group_tiles(g)
        askable = any(sec.askable(a, b) is not None for a, b in sec.candidates
                      if (sec.group[sec.owner[a]] == g) != (sec.group[sec.owner[b]] == g))
        rows.append({"tiles": len(tiles), "first": tiles[:6], "askable": askable})
    disagree = [(k, v["spread"]) for k, v in sec.boundaries.items() if not v["agree"]]
    total = len(sec.tiles)
    print(f"linked to the body: {sec.linked_tiles()}/{total} tiles; {len(left)} groups open; {waiting} pairs asked, "
          f"not answered; {held} pairs held in the answers file (James decides them elsewhere)")
    print(f"{sec.cal.summary()} | {calibrate.answers_line(*calibrate.check_answers(sec.cal, sec.joins, sec.pairs))}")
    print(csv_line(sec))
    for r in rows[:20]:
        print(f"  open: {r['tiles']} tile(s) {r['first']}{'' if r['askable'] else ' (nothing left to ask)'}")
    for (fa, fb), spread in disagree:
        print(f"  disagree: fragments {sec.frags[fa][:3]}.. and {sec.frags[fb][:3]}..: placements disagree by {spread:.0f} px "
              f"(from their median with 2 answers, else leave-one-out off the trend along the boundary)")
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
