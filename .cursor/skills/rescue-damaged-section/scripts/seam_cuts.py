"""Cut a section's bad seams out of its translate graph and see which layouts remain (dry run by default).

Experimental, the first slice of James's mosaic-repair process (2026-12-08): prune -> translate -> cut bad seams (low
phase-correlation score or high "tension") -> relax the thinned graph -> see what layouts remain -> merge them. The
question for this slice: does cutting bad seams let RC3-v2 1506's split translate groups ([402, 275, 86, 41, ...]
after r07) relax into cleaner layouts? Offline: nothing is submitted, and there is no image I/O except the optional
scoring fallback below and --question's images.

usage:
  seam_cuts.py <crosscheck.tsv> <ManualOffsets.csv> <answers.json> [<Translated_*_Graph.tsv>] [--write <out.csv>]
               [--question <dir>]
  seam_cuts.py apply <answer.json> <ManualOffsets.csv> <answers.json> <out.csv>

Edges (the graph to thin):
- With a graph sidecar (Translate writes Translated_<input>_Graph.tsv beside its TranslateReport since
  imageregistration 16dd47f / buildmanager 90abc08; translate_report.load_graph reads it): its "measured" and "known"
  edges, the graph translate relaxed. Its joins ("stage-merge", "disconnected-merge") link nothing and are left out.
  An edge's offset is the one it asks for (dy, dx: B's position minus A's), its tension is residual_px. Its score is
  the crosscheck's NCC at that offset: ncc_at_layout when the TSV's layout offset lies within calibrate.MATCH_PX of
  it, else best_ncc when the TSV's peak does; else, when RESCUE_SECTION_DIR and RESCUE_FILTER are set, the pair
  scored on its tiles at that offset (calibrate.score_placement, as crosscheck_pairs.py scores); else unscored. The
  TSV should be scored on the layout that graph produced.
- Without one (the 1.7.41 image writes none): the crosscheck TSV stands in. An edge is each pair the layout puts in
  overlap, not diagonal (pair_rounds.adjacent_pairs on the TSV's layout offsets); its offset is the crosscheck peak
  (best_dy, best_dx: what a measurement finds), its tension |layout offset - peak offset|, its score best_ncc.
- Either way James's placed pairs (ManualOffsets CSV rows and pair_rounds answers, the answers file winning for a
  pair in both) are edges at his offset, and his "no overlap" and cut pairs ("nan nan" rows) are no edges: translate
  drops them already.

Never cut: James's placements and "no overlap" answers (CSV rows, answers placed / no_overlap / cut, or a re-asked
pair's prior status), pairs he kept in a seam_cut answer (answers file "seam_kept", from apply), and pairs the
answers file marks "held" (left alone: James decides them elsewhere). All still
count in the cycles below; they are only never the edge a failing cycle is blamed on.

Cut rules, in this order:
(a) score: an edge whose score (NCC at its offset) is below the section's calibrated trust threshold for its overlap
    bin (calibrate.py: far Stage pairs' null_ncc p99 by overlap_frac, never below breakdown.MIN_NCC; the fixed MIN_NCC
    when the TSV has no usable null). Its overlap_frac: the TSV's for a peak score or a tile score, the geometric
    overlap of two TILE_PX tiles at the offset for a layout score. Unscored edges (and -inf: overlap too small or
    flat to score) are never cut by (a).
    Experiment switch SEAM_CUT_SCORE_RULE (RC3-v2 1506 trial, 2026-12-08: 475 score cuts on crushed data isolated 40
    tiles and split the body further): tension (default since James's q001259, 2026-12-08: a score cut only when the
    edge's tension also exceeds rule (b)'s X, so weak but consistent seams stay; 1506 kept a 399-tile main group
    instead of 199), all (every low score, as above), off (rule (b) only).
(b) loop closure, on the edges (a) left: every 3- and 4-cycle's closure error |sum of its directed offsets| (zero for
    consistent measurements). X = max(CLOSURE_FACTOR x the median closure error of the section's cycles,
    CLOSURE_FLOOR_PX). Failing cycles (error > X), worst first, each blame one edge: the one with the largest tension
    (residual), ties by the lowest score, never a James or held edge. A cycle holding an edge already blamed this pass
    is skipped (one bad edge fails both squares beside it in a grid). Passes repeat on the thinned graph until no
    failing cycle has an edge left to blame; X stays the one from the first pass. A failing cycle of only James or
    held edges is reported, not cut.

Output: the cut set with each cut's reason; the connected components before and after the cuts (sizes, largest first;
union-find over the edges, breakdown.components) and the tiles in no component (no edge left). With a graph sidecar,
its TranslateReport's groups are printed too (they should match "before"). --write <out.csv> copies the
ManualOffsets CSV to out.csv and appends one "A B nan nan seam cut <reason>" row per cut (pair_rounds reads "seam
cut" rows as cuts, never as James's "no overlap"). It refuses to write onto the input CSV (also through a hard link)
or over an existing file.

--question <dir>: writes <dir>/batch.json (review.question/1, one seam_cut question, review-kit
schema/types/seam_cut.json) for review_client.py submit, without submitting. The envelope (volume, section, project,
owner) and the layout come from the pair_rounds config whose crosscheck is this TSV (breakdown.configs). Payload:
tiles = the layout's tile boxes (full-res top-left and size; ds16 display JPEGs from RESCUE_SECTION_DIR /
RESCUE_FILTER, crushed and QuantMean tiles stretched for people), layout = a ds64 overview (assemble_mosaic.assemble,
from the ds16 tiles when the filter has no ds64 level), pairs = every edge (relaxed: the layout's offset; measured:
the edge's; score: its masked NCC when scored), premarks = the closure cuts, threshold = the calibrated threshold at
the edges' median overlap_frac (the slider start; rule (a) uses each edge's own bin), score_label "masked NCC",
metrics = the component sizes before and after the proposed cuts. Checked locally as the service checks it (unknown
tiles, repeated pairs, premarks that are not pairs, size limits). Without RESCUE_SECTION_DIR it goes without images.
apply: the answer (the question with its latest answer, GET /api/questions/<id>, or one review_client.py answers
--context line). "cuts": data.cuts become "A B nan nan seam cut <qid> <source>" rows in a copy of the CSV (out.csv;
a pair that already has a row keeps it and is listed); data.kept go into the answers file under "seam_kept" and count
as James's from then on (never cut); data.pending premarks are listed and left undecided. "none" (and unsure) write
nothing.

RC3 on srv (RC3-v2 1506, the isolated copy; paths are placeholders). Inputs: the crosscheck TSV of the current layout
(r07), the CSV that layout was built with, the pair_rounds answers file, and r07's graph when Translate wrote one.
  S=<repo>/.cursor/skills/rescue-damaged-section/scripts
  C=<isolated copy root of RC3-v2 1506>; SEC=$C/TEM/1506/TEM; W=<1506 work folder>
  export RESCUE_SECTION_DIR=$SEC RESCUE_FILTER=QuantMean
  1. Thresholds and dry run:
     python $S/calibrate.py $W/<r07 crosscheck>.tsv
     python $S/seam_cuts.py $W/<r07 crosscheck>.tsv $SEC/Translated_Prune_ManualOffsets.csv $W/<answers>.json \
         [$SEC/<r07>_Graph.tsv] | tee $W/seamcut_dryrun.txt
  2. A second copy sharing the tiles (hard links), with its own CSV (unlink first: the original keeps its file):
     cp -al $C ${C}_seamcut; SEC2=${C}_seamcut/TEM/1506/TEM
     rm $SEC2/Translated_Prune_ManualOffsets.csv
     python $S/seam_cuts.py <same arguments as 1> --write $SEC2/Translated_Prune_ManualOffsets.csv
  3. Relax the thinned graph, from the input mosaic r07 was translated from:
     RESCUE_SECTION_DIR=$SEC2 python $S/retranslate.py seamcut <r07's input mosaic, e.g. Prune_Thr*.mosaic>
  4. Compare translate groups and matched groups (body) before and after:
     python -c "import json,sys; [print(p, *(sorted(map(len, json.load(open(p))[k]), reverse=True)[:8]
         for k in ('groups', 'matched_groups'))) for p in sys.argv[1:]]" <r07 TranslateReport.json> \
         $SEC2/Translated_seamcut_TranslateReport.json
  5. The body as pair_rounds counts it: crosscheck the new layout, then status on a config copy whose layout,
     crosscheck, offsets_csv and answers (a copy) point at the seamcut files:
     RESCUE_SECTION_DIR=$SEC2 RESCUE_WORK_DIR=$W CROSSCHECK_EXTREMA=1 CROSSCHECK_STAGE_MOSAIC=Stage.mosaic \
         CROSSCHECK_LAYOUT=Translated_seamcut.mosaic CROSSCHECK_OUT=crosscheck_seamcut.tsv python $S/crosscheck_pairs.py
     python $S/pair_rounds.py status $W/<config>_seamcut.json
     Report r07 vs seamcut: groups, matched groups, linked body, and step 1's cut counts per reason.
  6. Only when asked to put it to James: add --question $W/seamcut_q to step 1 (writes batch.json, does not submit);
     after his answer: python $S/seam_cuts.py apply <answer.json> $SEC/Translated_Prune_ManualOffsets.csv \
         $W/<answers>.json $SEC2/Translated_Prune_ManualOffsets.csv   (into a fresh copy, as in step 2)
Nothing here touches $C's CSV or layouts; ${C}_seamcut can be deleted after (rm its CSV and new files only, or the
whole hard-linked tree: unlinking leaves $C intact).
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter
from dataclasses import dataclass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown
import calibrate
import pair_rounds

CLOSURE_FACTOR = 3.0     # X = this x the section's median cycle closure error ...
CLOSURE_FLOOR_PX = 32.0  # ... but never below this (full-res px): consistent ds4 measurements close within a few px
TILE_PX = breakdown.TILE_PX  # full-res tile side for adjacency and geometric overlap (4080)
JAMES = ("placed", "no_overlap", "cut")  # answer statuses that are James's and never cut
GRAPH_EDGES = ("measured", "known")      # graph sidecar sources translate relaxed; the joins link nothing
KEPT = "seam_kept"       # answers-file key of the pairs James kept in a seam_cut answer (apply writes it)
TILE_DS = 16             # seam_cut question: tile display JPEGs at ds16 ...
LAYOUT_DS = 64           # ... and one overview image at ds64
MAX_TILES = 5000         # review-kit schema/types/seam_cut.json payload.tiles maxItems
MAX_PAIRS = 30000        # ... payload.pairs maxItems
SCORE_LABEL = "masked NCC"  # the scores are crosscheck_pairs.py's masked NCC

Key = tuple[int, int]


@dataclass
class Edge:
    """One offset of the graph: B's position minus A's (full-res [dy, dx]) for a < b."""
    a: int
    b: int
    offset: np.ndarray
    source: str
    tension: float = math.nan      # graph residual_px, or |layout - peak| from the crosscheck
    score: float = math.nan        # NCC at the edge's offset
    frac: float = math.nan         # overlap_frac of that score
    scored_by: str = ""            # layout / peak / tiles / "" (unscored)
    james: str = ""                # why the edge is James's (never cut)
    held: str = ""                 # held reason in the answers file (left alone)

    @property
    def key(self) -> Key:
        return self.a, self.b


@dataclass
class Cut:
    """A cut edge and why."""
    edge: Edge
    rule: str      # "score" or "closure"
    reason: str


def norm(a: int, b: int, off) -> tuple[int, int, np.ndarray]:
    """(a, b, offset) with a < b; the offset negated when the pair is swapped."""
    off = np.asarray(off, dtype=float)
    return (a, b, off) if a < b else (b, a, -off)


def james_pairs(csv_path: str, answers: dict) -> tuple[dict[Key, tuple[np.ndarray, str]], dict[Key, str],
                                                       dict[Key, str]]:
    """James's pairs: placed {key: (offset, label)}, dropped (no overlap, cut) {key: label}, held {key: reason}.

    CSV rows first, then the answers file's pairs over them (pair_rounds: the answers file wins for a pair in both),
    except that a placement in either wins over a "no overlap" in the other (James, Dispatcher #252, 2026-12-08: "If I
    gave a placement once, and no overlap another time, use the placement"): a pair he placed stays an edge. A cut
    (his, or a "seam cut" row) is not a "no overlap" and still wins. A re-asked pair (reimport, contradicted, asked)
    keeps its prior status meanwhile, as pair_rounds.offset_rows does."""
    placed: dict[Key, tuple[np.ndarray, str]] = {}
    dropped: dict[Key, str] = {}
    held: dict[Key, str] = {}
    for source in (pair_rounds.csv_pairs(csv_path), answers.get("pairs", {})):
        for p in source.values():
            a, b = int(p["a"]), int(p["b"])
            k = (min(a, b), max(a, b))
            if p.get("held"):
                held[k] = str(p["held"])
            status, off = p.get("status"), p.get("offset")
            if status not in JAMES and p.get("prior_status") in JAMES:
                status, off = p["prior_status"], p.get("prior")
            label = f"{p.get('source', 'answers')} {p.get('qid') or p.get('comment') or ''}".strip()
            if status == "placed" and off is not None:
                placed[k] = (norm(a, b, off)[2], label)
                dropped.pop(k, None)
            elif status == "no_overlap" and k not in placed:
                dropped[k] = label
            elif status == "cut":
                dropped[k] = label
                placed.pop(k, None)
    return placed, dropped, held


def tsv_index(joins: list[dict]) -> dict[Key, dict]:
    """Crosscheck rows by pair, smaller id first."""
    return {(min(j["A"], j["B"]), max(j["A"], j["B"])): j for j in joins}


def row_offsets(j: dict, a: int) -> tuple[np.ndarray, np.ndarray]:
    """(layout, peak) offsets of a crosscheck row as B's position minus A's for the pair ordered with *a* first."""
    sign = 1.0 if j["A"] == a else -1.0
    return (sign * np.array([j["layout_dy"], j["layout_dx"]], dtype=float),
            sign * np.array([j["best_dy"], j["best_dx"]], dtype=float))


def geometric_frac(off: np.ndarray) -> float:
    """Overlap of two TILE_PX tiles at offset off, in overlap_frac's unit (a TILE_PX x TILE_PX tile)."""
    h = max(0.0, TILE_PX - abs(float(off[0])))
    w = max(0.0, TILE_PX - abs(float(off[1])))
    return h * w / (TILE_PX * TILE_PX)


def score_edge(e: Edge, rows: dict[Key, dict]) -> None:
    """Score a graph edge at its offset: the crosscheck's layout or peak NCC when either lies within MATCH_PX of it,
    else on the tiles when RESCUE_SECTION_DIR is set (calibrate.score_placement), else leave it unscored."""
    j = rows.get(e.key)
    if j is not None:
        layout, peak = row_offsets(j, e.a)
        if np.isfinite(layout).all() and np.linalg.norm(layout - e.offset) <= calibrate.MATCH_PX:
            e.score, e.frac, e.scored_by = j["ncc_at_layout"], geometric_frac(layout), "layout"
            return
        if np.isfinite(peak).all() and np.linalg.norm(peak - e.offset) <= calibrate.MATCH_PX:
            e.score, e.frac, e.scored_by = j["best_ncc"], j["overlap_frac"], "peak"
            return
    s = calibrate.score_placement(e.a, e.b, e.offset)
    if s is not None:
        e.score, e.frac, e.scored_by = s[0], s[1], "tiles"


def graph_edges(path: str, rows: dict[Key, dict]) -> list[Edge]:
    """The relaxed edges of a Translate graph sidecar, scored against the crosscheck (score_edge)."""
    from nornir_imageregistration.translate_report import load_graph
    out = []
    for g in load_graph(path):
        if g.source not in GRAPH_EDGES:
            continue
        a, b, off = norm(g.A, g.B, (g.dy, g.dx))
        e = Edge(a, b, off, g.source, tension=g.residual_px)
        score_edge(e, rows)
        out.append(e)
    return out


def crosscheck_edges(joins: list[dict]) -> list[Edge]:
    """Pairs the TSV's layout puts in overlap, not diagonal, at their crosscheck peak (tension |layout - peak|)."""
    out = []
    box_a = (0.0, 0.0, TILE_PX, TILE_PX)
    for j in joins:
        a, b = min(j["A"], j["B"]), max(j["A"], j["B"])
        layout, peak = row_offsets(j, a)
        if not (np.isfinite(layout).all() and np.isfinite(peak).all()):
            continue
        boxes = {0: box_a, 1: (layout[0], layout[1], layout[0] + TILE_PX, layout[1] + TILE_PX)}
        if not pair_rounds.adjacent_pairs(boxes, {0, 1}):
            continue
        out.append(Edge(a, b, peak, "crosscheck", tension=float(np.linalg.norm(layout - peak)),
                        score=j["best_ncc"], frac=j["overlap_frac"], scored_by="peak"))
    return out


def kept_pairs(answers: dict) -> dict[Key, dict]:
    """Pairs James kept in a seam_cut answer (answers file "seam_kept", written by apply): never cut again."""
    out = {}
    for rec in answers.get(KEPT, {}).values():
        a, b = int(rec["a"]), int(rec["b"])
        out[(min(a, b), max(a, b))] = rec
    return out


def apply_james(edges: list[Edge], placed: dict, dropped: dict, held: dict, tiles: set[int],
                kept: dict[Key, dict] | None = None) -> tuple[list[Edge], int]:
    """James's placed pairs become edges at his offset (added when missing), his dropped pairs are removed, held pairs
    are marked, and pairs he kept in a seam_cut answer count as his; returns the edges and how many dropped pairs
    were removed."""
    kept = kept or {}
    by_key = {e.key: e for e in edges if e.key not in dropped}
    removed = len(edges) - len(by_key)
    for k, (off, label) in placed.items():
        if k[0] not in tiles or k[1] not in tiles:
            continue
        e = by_key.get(k)
        if e is None:
            e = by_key[k] = Edge(k[0], k[1], off, "known")
        e.offset, e.james = off, f"placed ({label})"
    for k, reason in held.items():
        if k in by_key and not by_key[k].james:
            by_key[k].held = reason
    for k, rec in kept.items():
        if k in by_key and not by_key[k].james:
            by_key[k].james = f"kept ({rec.get('qid', '')} {rec.get('source', '')})".replace(" )", ")")
    return sorted(by_key.values(), key=lambda e: e.key), removed


def score_cuts(edges: list[Edge], cal: calibrate.Calibration) -> list[Cut]:
    """Rule (a): scored edges below the calibrated trust threshold for their overlap bin."""
    cuts = []
    for e in edges:
        if e.james or e.held or not math.isfinite(e.score) or not math.isfinite(e.frac):
            continue
        need = cal.threshold(e.frac)
        if e.score < need:
            cuts.append(Cut(e, "score", f"score {e.score:.2f} < {need:.2f} (overlap {e.frac:.3f}, "
                                        f"{cal.bin_of(e.frac).label()}, {e.scored_by})"))
    return cuts


def cycles(edges: list[Edge]) -> list[tuple[int, ...]]:
    """Every 3- and 4-cycle of the edges, each once, as its tiles in order around the cycle."""
    nbr: dict[int, set[int]] = {}
    for e in edges:
        nbr.setdefault(e.a, set()).add(e.b)
        nbr.setdefault(e.b, set()).add(e.a)
    out: list[tuple[int, ...]] = []
    for a in sorted(nbr):
        up = sorted(t for t in nbr[a] if t > a)
        for i, b in enumerate(up):
            for c in up[i + 1:]:
                if c in nbr[b]:
                    out.append((a, b, c))
                # 4-cycles a-b-d-c with a the smallest tile and b < c: each counted once
                for d in sorted(nbr[b] & nbr[c]):
                    if d > a:
                        out.append((a, b, d, c))
    return out


def closure(cycle: tuple[int, ...], by_key: dict[Key, Edge]) -> float:
    """|sum of the directed offsets around the cycle|."""
    total = np.zeros(2)
    for u, v in zip(cycle, cycle[1:] + cycle[:1]):
        e = by_key[(min(u, v), max(u, v))]
        total += e.offset if u < v else -e.offset
    return float(np.linalg.norm(total))


def badness(e: Edge) -> tuple[float, float]:
    """Sort key of the edge a failing cycle blames: largest tension, then lowest score (unknowns neutral)."""
    return (e.tension if math.isfinite(e.tension) else 0.0, -(e.score if math.isfinite(e.score) else 1.0))


def cycle_edges(cycle: tuple[int, ...], by_key: dict[Key, Edge]) -> list[Edge]:
    """The edges around a cycle, in order."""
    return [by_key[(min(u, v), max(u, v))] for u, v in zip(cycle, cycle[1:] + cycle[:1])]


def closure_threshold(edges: list[Edge]) -> float:
    """X of rule (b) for these edges: CLOSURE_FACTOR x the median 3-/4-cycle closure error, at least CLOSURE_FLOOR_PX."""
    by_key = {e.key: e for e in edges}
    errors = [closure(c, by_key) for c in cycles(edges)]
    return max(CLOSURE_FACTOR * float(np.median(errors)), CLOSURE_FLOOR_PX) if errors else CLOSURE_FLOOR_PX


def closure_cuts(edges: list[Edge]) -> tuple[list[Cut], dict]:
    """Rule (b): blame one edge per failing 3- or 4-cycle, pass after pass; returns the cuts and closure stats."""
    by_key = {e.key: e for e in edges}
    first = [closure(c, by_key) for c in cycles(edges)]
    stats = {"cycles": len(first), "median": float(np.median(first)) if first else math.nan, "x": CLOSURE_FLOOR_PX,
             "failing": 0, "unattributable": 0, "passes": 0}
    if not first:
        return [], stats
    x = max(CLOSURE_FACTOR * stats["median"], CLOSURE_FLOOR_PX)
    stats |= {"x": x, "failing": sum(err > x for err in first)}
    cuts: list[Cut] = []
    unattributable: set[tuple[int, ...]] = set()
    while True:
        stats["passes"] += 1
        failing = sorted(((closure(c, by_key), c) for c in cycles(list(by_key.values()))), reverse=True)
        failing = [(err, c) for err, c in failing if err > x]
        blamed: dict[Key, list[float]] = {}
        for err, c in failing:
            mine = cycle_edges(c, by_key)
            hit = [e.key for e in mine if e.key in blamed]
            if hit:
                blamed[hit[0]].append(err)
                continue
            free = [e for e in mine if not e.james and not e.held]
            if not free:
                unattributable.add(c)
                continue
            blamed[max(free, key=badness).key] = [err]
        if not blamed:
            break
        for k, errs in blamed.items():
            e = by_key.pop(k)
            cuts.append(Cut(e, "closure", f"loop closure: {len(errs)} cycle(s) up to {max(errs):.0f} px > "
                                          f"{x:.0f} px; tension {e.tension:.0f} px, score {e.score:.2f}"))
    stats["unattributable"] = len(unattributable)
    return cuts, stats


def report_groups(graph_path: str | None) -> list[list[int]] | None:
    """The groups of the TranslateReport beside a graph sidecar (<name>_Graph.tsv -> <name>_TranslateReport.json)."""
    if not graph_path or not graph_path.endswith("_Graph.tsv"):
        return None
    path = graph_path[:-len("_Graph.tsv")] + "_TranslateReport.json"
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("groups")


def sizes_line(groups: list[list[int]], top: int = 20) -> str:
    """Component sizes (2+ tiles) largest first, then the count of single tiles."""
    big = [len(g) for g in groups if len(g) > 1]
    more = f" ... {len(big) - top} more" if len(big) > top else ""
    return f"{len(big)} components {big[:top]}{more}; {sum(len(g) == 1 for g in groups)} single tiles"


def components(tiles: set[int], edges: list[Edge]) -> list[list[int]]:
    """Connected components over the edges (union-find), largest first; tiles without an edge are singletons."""
    return breakdown.components(tiles, [e.key for e in edges])


@dataclass
class Result:
    """What run() found: the edges, the cuts and the components before and after."""
    edges: list[Edge]
    cuts: list[Cut]
    before: list[list[int]]
    after: list[list[int]]
    tiles: set[int]
    closure: dict
    dropped: int


def run(joins: list[dict], cal: calibrate.Calibration, csv_path: str, answers: dict,
        graph_path: str | None = None) -> Result:
    """The cut set and the components before and after, for a section's crosscheck rows, calibration, ManualOffsets
    CSV, answers and (optional) Translate graph sidecar."""
    rows = tsv_index(joins)
    edges = graph_edges(graph_path, rows) if graph_path else crosscheck_edges(joins)
    tiles = {j["A"] for j in joins} | {j["B"] for j in joins} | {t for e in edges for t in e.key}
    for g in report_groups(graph_path) or []:
        tiles |= {int(t) for t in g}
    tiles -= {int(t) for t in answers.get("removed", [])}
    edges = [e for e in edges if e.a in tiles and e.b in tiles]
    placed, dropped, held = james_pairs(csv_path, answers)
    edges, n_dropped = apply_james(edges, placed, dropped, held, tiles, kept_pairs(answers))
    before = components(tiles, edges)
    cuts = score_cuts(edges, cal)
    rule = os.environ.get("SEAM_CUT_SCORE_RULE", "tension")
    if rule == "off":
        cuts = []
    elif rule == "tension":
        x = closure_threshold(edges)
        cuts = [c for c in cuts if math.isfinite(c.edge.tension) and c.edge.tension > x]
    elif rule != "all":
        raise SystemExit(f"SEAM_CUT_SCORE_RULE={rule}: expected all, tension or off")
    cut_keys = {c.edge.key for c in cuts}
    more, stats = closure_cuts([e for e in edges if e.key not in cut_keys])
    cuts += more
    cut_keys |= {c.edge.key for c in more}
    after = components(tiles, [e for e in edges if e.key not in cut_keys])
    return Result(edges, cuts, before, after, tiles, stats, n_dropped)


def print_report(res: Result, graph_path: str | None) -> None:
    """Counts per reason, the cuts, the component sizes before and after, and the tiles in no component."""
    e = res.edges
    by = Counter(x.scored_by or "unscored" for x in e)
    print(f"edges: {len(e)} from {'graph ' + graph_path if graph_path else 'the crosscheck TSV (no graph sidecar)'}; "
          f"James {sum(bool(x.james) for x in e)}, held {sum(bool(x.held) for x in e)}, "
          f"{res.dropped} dropped by his nan rows; scored at {dict(by)}")
    c = res.closure
    print(f"closure: {c['cycles']} 3/4-cycles, median error {c['median']:.1f} px, X = max({CLOSURE_FACTOR:g} x median, "
          f"{CLOSURE_FLOOR_PX:g}) = {c['x']:.1f} px; {c['failing']} failing at first, {c['passes']} passes, "
          f"{c['unattributable']} failing cycles of James/held edges only (not cut)")
    n = Counter(x.rule for x in res.cuts)
    print(f"cuts: {len(res.cuts)} (score {n['score']}, closure {n['closure']})")
    for x in sorted(res.cuts, key=lambda x: (x.rule, x.edge.key)):
        print(f"  {x.edge.a:4d} {x.edge.b:4d} {x.rule:7s} {x.reason}")
    groups = report_groups(graph_path)
    if groups is not None:
        print(f"TranslateReport groups: {sizes_line([list(g) for g in groups])}")
    print(f"before: {sizes_line(res.before)}")
    print(f"after:  {sizes_line(res.after)}")
    alone = sorted(t for g in res.after if len(g) == 1 for t in g)
    print(f"tiles in no component after the cuts ({len(alone)}): {alone}")


def cut_row(a: int, b: int, comment: str) -> str:
    """One "A B nan nan <comment>" ManualOffsets row (no overlap: Translate drops the pair's measured offset)."""
    return f"{min(a, b):4} {max(a, b):4} {'nan':>8} {'nan':>8} {comment.replace(chr(34), '')}"


def write_copy(src: str, out: str, cuts: list[Cut]) -> None:
    """Copy the ManualOffsets CSV to out and append one "A B nan nan seam cut <reason>" row per cut."""
    rows = [cut_row(x.edge.a, x.edge.b, f"seam cut {x.reason}") for x in sorted(cuts, key=lambda x: x.edge.key)]
    write_rows(src, out, rows)


def write_rows(src: str, out: str, rows: list[str]) -> None:
    """Copy the ManualOffsets CSV src to out (same line endings) and append the rows; never onto src or over a file."""
    if os.path.exists(out):
        if os.path.exists(src) and os.path.samefile(src, out):
            raise SystemExit(f"refusing to write the cuts into the input CSV {src}; give a copy's path")
        raise SystemExit(f"{out} exists; remove it first (a hard-linked copy: rm only unlinks it)")
    text = b""
    if os.path.exists(src):
        with open(src, "rb") as f:
            text = f.read()
    nl = b"\r\n" if b"\r\n" in text else b"\n"
    if text and not text.endswith(b"\n"):
        text += nl
    if not text:
        text = b"A    B    Y        X        Comment" + nl
    for row in rows:
        text += row.encode("ascii") + nl
    with open(out, "xb") as f:
        f.write(text)
    print(f"wrote {out}: {len(rows)} seam cut rows after the rows of {src}")


def sizes(groups: list[list[int]]) -> list[int]:
    """Component sizes, largest first (singletons included)."""
    return [len(g) for g in groups]


def question_payload(res: Result, cal: calibrate.Calibration, boxes: dict[int, pair_rounds.Box],
                     images: dict[int, str] | None = None, layout: dict | None = None) -> dict:
    """The seam_cut payload: tiles (layout boxes), pairs (relaxed = the layout's offset, measured = the edge's), the
    closure cuts as premarks, the calibrated threshold at the edges' median overlap as the slider start, and the
    component sizes before and after the proposed cuts. Edges with a tile the layout lacks are left out."""
    images = images or {}
    tiles = [t for t in sorted(res.tiles) if t in boxes]
    payload: dict = {"tiles": [], "tile_ds": TILE_DS, "pairs": [], "premarks": [], "score_label": SCORE_LABEL}
    for t in tiles:
        y0, x0, y1, x1 = boxes[t]
        rec = {"id": str(t), "x": round(x0, 1), "y": round(y0, 1), "w": round(x1 - x0, 1), "h": round(y1 - y0, 1)}
        if t in images:
            rec["image"] = images[t]
        payload["tiles"].append(rec)
    listed = set(tiles)
    edges = [e for e in res.edges if e.a in listed and e.b in listed]
    if len(edges) < len(res.edges):
        print(f"question: {len(res.edges) - len(edges)} edges left out (a tile not in the layout)")
    for e in edges:
        rec = {"a": str(e.a), "b": str(e.b), "relaxed": [round(float(v), 1) for v in pair_rounds.offset(boxes, e.a, e.b)],
               "measured": [round(float(v), 1) for v in e.offset]}
        if math.isfinite(e.score):
            rec["score"] = round(float(e.score), 4)
        payload["pairs"].append(rec)
    payload["premarks"] = [{"a": str(x.edge.a), "b": str(x.edge.b), "reason": x.reason[:200]}
                           for x in res.cuts if x.rule == "closure" and x.edge.a in listed and x.edge.b in listed]
    fracs = [e.frac for e in edges if math.isfinite(e.frac)]
    payload["threshold"] = round(cal.threshold(float(np.median(fracs)) if fracs else 0.1), 4)
    n = Counter(x.rule for x in res.cuts)
    payload["metrics"] = {"components_before": sizes(res.before), "components_after_proposed": sizes(res.after),
                          "proposed_cuts": {"score": n["score"], "closure": n["closure"]},
                          "closure": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in res.closure.items()}}
    if layout:
        payload["layout"] = layout
    return payload


def check_payload(payload: dict) -> None:
    """The checks the review service makes (unknown tiles, repeated pairs, premarks that are not pairs) and the
    schema's size limits; SystemExit naming the first problem."""
    ids = [t["id"] for t in payload["tiles"]]
    if len(set(ids)) != len(ids):
        raise SystemExit("seam_cut payload: repeated tile ids")
    if not 2 <= len(ids) <= MAX_TILES:
        raise SystemExit(f"seam_cut payload: {len(ids)} tiles (2..{MAX_TILES})")
    if not 1 <= len(payload["pairs"]) <= MAX_PAIRS:
        raise SystemExit(f"seam_cut payload: {len(payload['pairs'])} pairs (1..{MAX_PAIRS})")
    known, seen = set(ids), set()
    for p in payload["pairs"]:
        if p["a"] not in known or p["b"] not in known:
            raise SystemExit(f"seam_cut payload: pair {p['a']}-{p['b']} names an unknown tile")
        k = frozenset((p["a"], p["b"]))
        if k in seen or len(k) != 2:
            raise SystemExit(f"seam_cut payload: pair {p['a']}-{p['b']} repeated or a tile with itself")
        seen.add(k)
    for m in payload.get("premarks", []):
        if frozenset((m["a"], m["b"])) not in seen:
            raise SystemExit(f"seam_cut payload: premark {m['a']}-{m['b']} is not one of the pairs")


def question_config(tsv: str) -> dict:
    """The pair_rounds config naming this TSV (breakdown.configs), with its layout, stage and questions paths
    resolved: the question's envelope (volume, section, project, owner) and layout come from it."""
    for path, folder, cfg in breakdown.configs(tsv, tsv):
        layout = breakdown._existing(cfg.get("layout") or "", folder)
        if isinstance(cfg.get("questions"), dict) and layout:
            print(f"question: config {path}, layout {layout}")
            return {**cfg, "layout": layout}
    raise SystemExit(f"--question needs a pair_rounds config whose crosscheck is {tsv} (in its folder or the parent):"
                     " it gives the layout and the question's volume, section and project")


def tile_jpegs(out: str, tiles: list[int]) -> dict[int, str]:
    """ds16 display JPEGs of the tiles from RESCUE_SECTION_DIR / RESCUE_FILTER (crushed and QuantMean tiles
    stretched for people: rescue_images.display_u8); {tile: images key}. Tiles without an image are left out."""
    import rescue_images
    from PIL import Image
    section = rescue_images.section_dir()
    folder = rescue_images.level_dir(section, TILE_DS)
    params = rescue_images.crush(section)
    keys = {}
    for t in tiles:
        path = os.path.join(folder, f"{t:03d}.png")
        if not os.path.exists(path):
            continue
        a = rescue_images.read_tile(path, params)
        Image.fromarray(rescue_images.display_u8(a, rescue_images.valid_mask(a, params), params)).save(
            os.path.join(out, f"tile_{t}.jpg"), quality=85)
        keys[t] = f"tile{t}"
    return keys


def overview(out: str, layout_path: str) -> dict | None:
    """The ds64 overview of the layout (assemble_mosaic.assemble; from the ds16 tiles when the filter has no ds64
    level) as layout.jpg; the payload's layout entry, or None when the layout is not in RESCUE_SECTION_DIR."""
    import rescue_images
    from PIL import Image
    section = rescue_images.section_dir()
    if not os.path.exists(os.path.join(section, os.path.basename(layout_path))):
        print(f"question: {os.path.basename(layout_path)} is not in {section}; no overview image")
        return None
    import assemble_mosaic
    level = LAYOUT_DS if os.path.isdir(rescue_images.level_dir(section, LAYOUT_DS)) else TILE_DS
    Image.fromarray(assemble_mosaic.assemble(os.path.basename(layout_path), LAYOUT_DS, level)).save(
        os.path.join(out, "layout.jpg"), quality=85)
    return {"image": "layout", "ds": LAYOUT_DS, "origin": [0.0, 0.0]}


def write_question(out: str, res: Result, cal: calibrate.Calibration, cfg: dict, boxes: dict[int, pair_rounds.Box],
                   with_images: bool) -> dict:
    """Write <out>/batch.json (review.question/1, one seam_cut question; not submitted) and its images; returns the
    question."""
    from datetime import UTC, datetime

    from review_kit import envelope as env
    os.makedirs(out, exist_ok=True)
    spec = dict(cfg["questions"])
    spec.setdefault("batch", f"{spec['volume']}-{spec['section']}-seamcut-{datetime.now(UTC):%Y%m%d-%H%M}")
    images, tiles, layout = {}, {}, None
    if with_images:
        tiles = tile_jpegs(out, sorted(t for t in res.tiles if t in boxes))
        images = {k: {"file": f"tile_{t}.jpg"} for t, k in tiles.items()}
        layout = overview(out, cfg["layout"])
        if layout:
            images["layout"] = {"file": "layout.jpg"}
    else:
        print("question: RESCUE_SECTION_DIR not set; tiles and layout go without images")
    payload = question_payload(res, cal, boxes, tiles, layout)
    check_payload(payload)
    n = Counter(x.rule for x in res.cuts)
    description = (f"Section {spec['section']}: {len(payload['pairs'])} overlaps of the translate graph, scored with "
                   f"crosscheck's masked NCC. The slider starts at the section's calibrated threshold "
                   f"({payload['threshold']}); {n['score']} overlaps score below their overlap bin's threshold. "
                   f"{len(payload['premarks'])} dashed suspects fail loop closure (3- and 4-cycles off by more than "
                   f"{res.closure['x']:.0f} px). Your cuts become no-overlap rows and Translate relaxes the rest; "
                   f"components before {sizes_line(res.before)}, after the proposed cuts {sizes_line(res.after)}.")
    q = env.envelope(spec, "seam_cut", "Which seams should translate drop?", description,
                     [f"section {spec['section']} seams"], transform={"kind": "mosaic",
                                                                      "name": os.path.basename(cfg["layout"])})
    q |= {"images": images, "payload": payload}
    with open(os.path.join(out, "batch.json"), "w", encoding="utf-8") as f:
        json.dump(env.batch_file(spec, [q]), f, indent=1)
    print(f"question: wrote {os.path.join(out, 'batch.json')} ({len(payload['tiles'])} tiles, "
          f"{len(payload['pairs'])} pairs, {len(payload['premarks'])} premarks); not submitted")
    return q


def apply(answer_path: str, csv_path: str, answers_path: str, out: str) -> None:
    """A seam_cut answer: "cuts" -> data.cuts as "A B nan nan seam cut <qid> <source>" rows in a copy of the CSV
    (out), data.kept into the answers file's "seam_kept" (never auto-cut later), data.removed_tiles (James's Remove
    tile tool, agent-hub e7a8b46) into the answers file's "removed" list, as pair_rounds records a "remove" answer, so
    the next layout, seam_cuts and pair_rounds run leave those tiles out; data.pending listed and left undecided;
    "none" writes nothing. *answer_path* is the question with its latest answer (GET
    /api/questions/<id>) or one line of review_client.py answers --context."""
    with open(answer_path, encoding="utf-8") as f:
        doc = json.load(f)
    latest = doc.get("latest") or doc
    qid, answer, data = doc.get("id", "q?"), latest.get("answer"), latest.get("data") or {}
    if answer != "cuts":
        print(f"{qid}: answer {answer!r}{': ' + latest['note'] if latest.get('note') else ''}; nothing written")
        return
    have = pair_rounds.csv_pairs(csv_path)
    rows, skipped = [], []
    for c in data.get("cuts", []):
        a, b = int(c["a"]), int(c["b"])
        if pair_rounds.key(a, b) in have:
            skipped.append(f"{a}-{b} ({have[pair_rounds.key(a, b)]['comment'] or 'row'})")
            continue
        rows.append(cut_row(a, b, f"seam cut {qid} {c.get('source', '')}".strip()))
    for line in skipped:
        print(f"  {qid}: {line} already has a row; left as it is")
    pending = [f"{p['a']}-{p['b']}" for p in data.get("pending", [])]
    if pending:
        print(f"  {qid}: {len(pending)} premarks left undecided: {', '.join(pending)}")
    kept = data.get("kept", [])
    removed_tiles = [int(t) for t in data.get("removed_tiles", [])]
    if kept or removed_tiles:
        answers = pair_rounds.load_json(answers_path, {"pairs": {}})
        store = answers.setdefault(KEPT, {})
        for k in kept:
            a, b = int(k["a"]), int(k["b"])
            store[pair_rounds.key(a, b)] = {"a": min(a, b), "b": max(a, b), "qid": qid, "source": k.get("source")}
        gone = answers.setdefault("removed", [])
        new = [t for t in removed_tiles if t not in gone]
        gone.extend(new)
        pair_rounds.save_json(answers_path, answers)
        if kept:
            print(f"  {qid}: {len(kept)} kept pairs recorded in {answers_path} ({KEPT}); never auto-cut later")
        if removed_tiles:
            print(f"  {qid}: {len(new)} tile(s) removed ({', '.join(map(str, new)) or 'all already removed'}); "
                  f"recorded in {answers_path} (removed), left out of the next layout")
    if rows:
        write_rows(csv_path, out, rows)
    else:
        print(f"{qid}: no new cut rows; nothing written to {out}")


def main() -> None:
    """Parse the arguments: apply, or the report with --write and --question."""
    args = sys.argv[1:]
    if args and args[0] == "apply":
        if len(args) != 5:
            raise SystemExit(__doc__)
        apply(*args[1:])
        return
    flags: dict[str, str] = {}
    for flag in ("--write", "--question"):
        if flag in args:
            i = args.index(flag)
            if i + 1 >= len(args):
                raise SystemExit(__doc__)
            flags[flag] = args[i + 1]
            del args[i:i + 2]
    if len(args) not in (3, 4):
        raise SystemExit(__doc__)
    tsv, csv_path, answers_path = args[:3]
    graph = args[3] if len(args) == 4 else None
    joins, cal, _, _ = breakdown.load_section(tsv, tsv, need_stage=False)
    answers = pair_rounds.load_json(answers_path, {"pairs": {}})
    res = run(joins, cal, csv_path, answers, graph)
    print_report(res, graph)
    if "--write" in flags:
        write_copy(csv_path, flags["--write"], res.cuts)
    else:
        print("dry run: nothing written (--write <out.csv> writes a copy of the CSV with the cuts)")
    if "--question" in flags:
        cfg = question_config(tsv)
        try:
            shape = pair_rounds.tile_shape(cfg["questions"], sorted(res.tiles))
        except (SystemExit, KeyError, OSError):
            shape = (TILE_PX, TILE_PX)
        boxes = pair_rounds.load_boxes(cfg["layout"], shape)
        write_question(flags["--question"], res, cal, cfg, boxes, bool(os.environ.get("RESCUE_SECTION_DIR")))


if __name__ == "__main__":
    main()
