"""Break a misjoined mosaic into trusted fragments, split further when James says one is not aligned, and propose
only the merges two independent joins agree on (James, 2026-12-02: "a consistent approach, one that continues to
break down the problem until we can start rebuilding, with as much automation help as possible without introducing
mistakes in these very difficult cases").

usage:
  breakdown.py split   <crosscheck.tsv> <fragments.json> [<fragment>[:<tile>,<tile>...|:<a>-<b>,...] ...]
  breakdown.py seams   <crosscheck.tsv> <fragments.json> <answer.json>
  breakdown.py propose <crosscheck.tsv> <fragments.json> <proposals.json>

A join is a tile pair from crosscheck_pairs.py (scored at the layout being tested). It is TRUSTED when the NCC peak
is strong (best_ncc >= MIN_NCC), the layout position scores as well (ncc_at_layout >= MIN_NCC) and the peak sits
where the layout puts the tile (within MAX_PEAK_SHIFT full-res px), and the two tiles overlap by at most MAX_OVERLAP
of a tile: SerialEM captures overlap by ~10%, so two tiles stacked over half of each other contradict the capture
however well they correlate (RC3 1619's 2022 translate piles tiles within a few hundred px). Trust is never inferred from one weak signal.
MIN_NCC is the floor: when the TSV holds enough pairs that never overlapped in the capture (calibrate.py), "strong"
means at or above the section's own null p99 for the join's overlap_frac, which is higher on noisy sections and for
thin strips. Trust uses the null scored at join placements (null_ncc); propose, whose peaks may lie anywhere, uses
the null of the best over every placement (far pairs' best_ncc). Both subcommands print which rule they used.

split, no fragments.json yet: fragments = connected groups of links over every tile (singletons included). A link
  is a trusted join or one of James's placed joins the layout honours: a placed ManualOffsets row (not "nan nan") whose
  pair's layout offset in the TSV lies within calibrate.AGREE_PX (150 px) of the row. Trust alone dropped them: on
  RC3-v2 1619 (2026-12-05) 72 of the 161 placed rows inside the seed's 99-tile body failed the NCC rule, and the
  split scattered that body over 18 fragments. Placed rows the layout does not honour stay untrusted and are listed;
  "nan nan" rows (no overlap, cuts) are never links. The CSV is the "offsets_csv" of the pair_rounds config that
  names this TSV, else RESCUE_SECTION_DIR/Translated_Prune_ManualOffsets.csv.
split <names>: those fragments were answered "not aligned". Each is cut at its weakest links (lowest ncc_at_layout,
  James's placed joins last) until no part holds more than half its tiles: a binary search for the bad seams.
  Repeating this on every "not aligned" answer always terminates: a single tile cannot be misjoined.
Links: a fragment's membership asserts its tiles are right among themselves (James grouped or placed them, or trust
  joined them), so its links are every pair of its tiles that are neighbours: overlapping and not diagonal
  (pair_rounds.adjacent_pairs) in the layout (the TSV's layout offsets) or in the Stage capture grid. Trusted-only
  links lost every link James made: RC3 p001 (178 tiles seeded from his pair answers) fell into 83 pieces on a cut
  of 3 joins (2026-12-03). A fragment whose tiles are not all linked before any cut (no Stage mosaic found and a
  layout that does not hold them together) is not cut, and says so.
Stage mosaic: the "stage" of a pair_rounds config in the TSV's or fragments.json's folder (or its parent) whose
  "crosscheck" is this TSV, else RESCUE_SECTION_DIR/Stage.mosaic. It also fills stage_dist into TSVs older than the
  column, as pair_rounds does, so trust is calibrated; without one, trust stays at the fixed MIN_NCC.
split <name>:<tiles>: James showed where it is wrong (the tiles of the region the question showed, or the two
  nearest tiles of each bad-seam mark, data.marks[].tiles). Only the links touching those tiles are cut: each
  listed tile becomes its own fragment and the rest of the fragment stays whole (it splits only where a listed tile
  was its one link). James, 2026-12-03 (Pending 108): "cut only the joins touching those tiles, leaving the rest of
  the body whole".
split <name>:<a>-<b>,...: cut only those links (tile pairs) inside the fragment; it splits only where they
  disconnect it. A few joins in a 2-D grid of tiles usually don't: it stays one fragment, and the ManualOffsets rows
  "a b nan nan" still drop those offsets in Translate. A real cut needs a cut line across it (data.lines in a seams
  answer). Tile and join items can be mixed.
fragments.json written by another script may lack "next" (taken as the highest fragment number + 1), a fragment's
  "status" (open) or "parent"; a fragment may be a bare tile list.
seams: apply James's "where to cut" answer (approve_images "cut" or "needs work", James 2026-12-03, q000702; see the
  type's cut_convention). <answer.json> is the question as GET /api/questions/<id> returns it (latest answer) or one
  line of review_client.py answers --context. Joins cut: data.cuts (the page's resolution of his marks and lines),
  else each mark's two nearest tiles in its frame's tile_centres; plus every crosscheck join whose centre-to-centre
  segment crosses one of his lines (crosscheck pairs reach several tile pitches, past the neighbours the page sees).
  A line that crosses no join cuts nothing and is reported. Creates fragments.json first if missing, prints the
  equivalent split targets and the ManualOffsets rows ("a b nan nan", cut by James qNNN) that drop those offsets in
  Translate, then splits.
propose: for each pair of fragments, the joins between them whose peak is strong (best_ncc >= MIN_NCC, or the
  calibrated peak threshold) each imply a
  rigid move of one fragment relative to the other (peak offset - layout offset). A merge is proposed only when at
  least MIN_AGREEING independent joins (no tile shared between them, on either side) agree on that move within
  MAX_PEAK_SHIFT, and no strong join between them disagrees. A move longer than one tile pitch (tile_pitch) needs one more independent join: two joins agreeing on a ~10,000 px jump on crushed RC3 1619
  (f009+f022, 2026-12-02) is more likely repeated texture than a true merge.
  Proposals are shown to James as a layout_merge version ("automatic"); nothing is applied without his answer.

The loop: crosscheck the layout -> split -> a small layout_merge question (at most 8 multi-tile fragments; largest
fixed, proposals as a version) or, for anything bigger and for single tiles, adjacent tile-pair rounds
(pair_rounds.py: answers -> ManualOffsets.csv -> Translate) -> crosscheck the new layout -> split anything he marks
not aligned -> repeat. fragments.json keeps each fragment's tiles, parent and history so the breakdown is auditable.
"""
from __future__ import annotations

import csv
import glob
import itertools
import json
import math
import os
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from calibrate import Calibration

MIN_NCC = 0.5          # RC3 1619 (2026-12-02): joins at or above this with the peak on the layout were consistent
MAX_PEAK_SHIFT = 96.0  # full-res px; peak and layout (or two joins' implied moves) agree within this
MIN_AGREEING = 2       # independent joins that must agree before a merge is proposed
MAX_OVERLAP = 0.5      # overlap_frac (overlap px / a 255x255 ds16 tile) above this contradicts the capture
LONG_MOVE_EXTRA = 1    # extra independent joins needed when the move is longer than a tile pitch
TILE_PX = 255.0 * 16   # full-res tile side when no config gives it: crosscheck's overlap_frac tile (255 px at ds16)
OFFSETS_CSV = "Translated_Prune_ManualOffsets.csv"  # in RESCUE_SECTION_DIR, when no pair_rounds config names one

Box = tuple[float, float, float, float]  # minY, minX, maxY, maxX (full-res px), as pair_rounds.Box


def read_joins(tsv: str) -> list[dict]:
    """Rows of crosscheck_pairs.tsv with numeric fields."""
    with open(tsv, encoding="ascii") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return [{k: (int(v) if k in ("A", "B") else float(v)) for k, v in r.items()} for r in rows]


def peak_shift(j: dict) -> np.ndarray:
    """Where the NCC peak puts B minus where the layout puts it (full-res px [dy, dx])."""
    return np.array([j["best_dy"] - j["layout_dy"], j["best_dx"] - j["layout_dx"]])


def calibration(joins: list[dict]) -> Calibration:
    """The section's trust thresholds from its crosscheck rows (calibrate.py); prints which rule applies."""
    import calibrate
    cal = calibrate.from_joins(joins)
    print(cal.summary())
    return cal


def min_ncc(j: dict, cal: Calibration | None = None) -> float:
    """The NCC a join's layout placement needs to be trusted: the calibrated threshold for its overlap, else MIN_NCC."""
    return MIN_NCC if cal is None else cal.threshold(j["overlap_frac"])


def min_peak_ncc(j: dict, cal: Calibration | None = None) -> float:
    """The NCC a join's peak (its best placement anywhere) needs to be strong: the calibrated peak threshold for its
    overlap, else MIN_NCC."""
    return MIN_NCC if cal is None else cal.peak_threshold(j["overlap_frac"])


def trusted(j: dict, cal: Calibration | None = None) -> bool:
    """A join whose peak is strong, whose layout position scores as well, and whose peak is on the layout."""
    need = min_ncc(j, cal)
    return (j["best_ncc"] >= need and j["ncc_at_layout"] >= need
            and float(np.linalg.norm(peak_shift(j))) <= MAX_PEAK_SHIFT
            and j["overlap_frac"] <= MAX_OVERLAP)


def components(tiles: set[int], edges: list[tuple[int, int]]) -> list[list[int]]:
    """Connected groups of tiles, largest first."""
    parent = {t: t for t in tiles}

    def find(t: int) -> int:
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    for a, b in edges:
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    groups = defaultdict(list)
    for t in tiles:
        groups[find(t)].append(t)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: (-len(g), g[0]))


def link_edges(joins: list[dict], cal: Calibration | None, placed: set[tuple[int, int]]) -> list[dict]:
    """The joins that link tiles: trusted ones and James's placed joins the layout honours (placed_links)."""
    return [j for j in joins if trusted(j, cal) or (min(j["A"], j["B"]), max(j["A"], j["B"])) in placed]


def cut(tiles: list[int], joins: list[dict], cal: Calibration | None = None,
        placed: set[tuple[int, int]] = frozenset()) -> list[list[int]]:
    """Halve a fragment answered "not aligned": drop its weakest links until no part keeps over half its tiles.

    Stopping at the first split shed one tile from RC3 1619's 41-tile body while James saw it wrong "deeper than a
    tile or two past the edge" (q000547, 2026-12-02). Halving at the weakest joins is a binary search for the bad
    seams: every "not aligned" at least halves the largest part, so a fragment of n tiles needs at most log2(n)
    rounds. James's placed joins (*placed*) are dropped only after every join trusted on its NCC alone.
    """
    inside = set(tiles)
    half = len(tiles) // 2
    mine = sorted((j for j in link_edges(joins, cal, placed) if j["A"] in inside and j["B"] in inside),
                  key=lambda j: ((min(j["A"], j["B"]), max(j["A"], j["B"])) in placed, j["ncc_at_layout"]))
    for k in range(len(mine) + 1):
        groups = components(inside, [(j["A"], j["B"]) for j in mine[k:]])
        if len(groups[0]) <= half:
            return groups
    return [[t] for t in tiles]


def _existing(path: str, base: str) -> str | None:
    """*path* as given when it exists, else relative to *base*, else None."""
    for p in (path, os.path.join(base, path)):
        if os.path.exists(p):
            return p
    return None


def config_folders(tsv: str, state_path: str) -> list[str]:
    """Where breakdown looks for the section's pair_rounds config: the TSV's folder, fragments.json's, and their
    parents."""
    folders: list[str] = []
    for d in (os.path.dirname(os.path.abspath(tsv)), os.path.dirname(os.path.abspath(state_path))):
        for f in (d, os.path.dirname(d)):
            if f not in folders:
                folders.append(f)
    return folders


def configs(tsv: str, state_path: str) -> Iterator[tuple[str, str, dict]]:
    """(path, folder, config) of every pair_rounds config in config_folders whose "crosscheck" is this TSV."""
    for folder in config_folders(tsv, state_path):
        for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
            if os.path.getsize(path) > 1 << 20:
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    cfg = json.load(f)
            except (OSError, ValueError):
                continue
            if not (isinstance(cfg, dict) and isinstance(cfg.get("crosscheck"), str)):
                continue
            named = _existing(cfg["crosscheck"], folder)
            if named is not None and os.path.samefile(named, tsv):
                yield path, folder, cfg


def find_stage(tsv: str, state_path: str) -> tuple[str | None, dict | None, str]:
    """The section's Stage mosaic: (path, the config's "questions" or None, where it came from or why there is none).

    A pair_rounds config in the TSV's folder, fragments.json's folder or its parent whose "crosscheck" is this TSV,
    else RESCUE_SECTION_DIR/Stage.mosaic."""
    folders = config_folders(tsv, state_path)
    for path, folder, cfg in configs(tsv, state_path):
        if not isinstance(cfg.get("stage"), str):
            continue
        stage = _existing(cfg["stage"], folder)
        if stage is None:
            print(f"WARNING: {path} names Stage mosaic {cfg['stage']}, which does not exist")
            continue
        return stage, cfg.get("questions"), path
    env = os.environ.get("RESCUE_SECTION_DIR")
    if env and os.path.exists(os.path.join(env, "Stage.mosaic")):
        return os.path.join(env, "Stage.mosaic"), None, "RESCUE_SECTION_DIR"
    return None, None, (f"none (no pair_rounds config naming this TSV in {folders}; RESCUE_SECTION_DIR/Stage.mosaic "
                        "not found)")


def find_offsets_csv(tsv: str, state_path: str) -> tuple[str | None, str]:
    """The section's ManualOffsets CSV: (path, where it came from) or (None, why there is none).

    The "offsets_csv" of a pair_rounds config naming this TSV (as find_stage), else
    RESCUE_SECTION_DIR/Translated_Prune_ManualOffsets.csv."""
    for path, folder, cfg in configs(tsv, state_path):
        if isinstance(cfg.get("offsets_csv"), str):
            csv_path = _existing(cfg["offsets_csv"], folder)
            if csv_path is not None:
                return csv_path, path
    env = os.environ.get("RESCUE_SECTION_DIR")
    if env and os.path.exists(os.path.join(env, OFFSETS_CSV)):
        return os.path.join(env, OFFSETS_CSV), "RESCUE_SECTION_DIR"
    return None, f"none (no pair_rounds config's offsets_csv; RESCUE_SECTION_DIR/{OFFSETS_CSV} not found)"


def placed_links(joins: list[dict], csv_path: str | None) -> tuple[set[tuple[int, int]], list[str]]:
    """James's placed joins the layout honours, as links (smaller id first), and one line per placed row it doesn't.

    A placed row of the ManualOffsets CSV (not "nan nan": no overlap and cuts stay out) is honoured when the
    crosscheck's layout offset for the pair lies within calibrate.AGREE_PX of the row's offset. A row whose pair is
    not in the TSV cannot be checked and is listed."""
    if csv_path is None:
        return set(), []
    import calibrate
    import pair_rounds
    rows = {(min(j["A"], j["B"]), max(j["A"], j["B"])): j for j in joins}
    honoured: set[tuple[int, int]] = set()
    not_honoured: list[str] = []
    for p in pair_rounds.csv_pairs(csv_path).values():
        if p["status"] != "placed":
            continue
        a, b = int(p["a"]), int(p["b"])
        key = (min(a, b), max(a, b))
        j = rows.get(key)
        why = f" ({p['comment']})" if p["comment"] else ""
        if j is None:
            not_honoured.append(f"{a}-{b}: not in the crosscheck TSV{why}")
            continue
        layout = np.array([j["layout_dy"], j["layout_dx"]]) * (1 if j["A"] == a else -1)
        off = float(np.linalg.norm(layout - np.array(p["offset"])))
        if off <= calibrate.AGREE_PX:
            honoured.add(key)
        else:
            not_honoured.append(f"{a}-{b}: layout {off:.0f} px from the row{why}" if math.isfinite(off)
                                else f"{a}-{b}: no layout offset in the TSV{why}")
    return honoured, not_honoured


def load_placed(tsv: str, state_path: str, joins: list[dict]) -> set[tuple[int, int]]:
    """placed_links for this section, with where the CSV came from and the rows the layout doesn't honour printed."""
    path, where = find_offsets_csv(tsv, state_path)
    if path is None:
        print(f"ManualOffsets: {where}")
        return set()
    honoured, not_honoured = placed_links(joins, path)
    print(f"ManualOffsets: {path} (from {where}); {len(honoured)} placed joins the layout honours are links, "
          f"{len(not_honoured)} it does not honour stay untrusted" + (":" if not_honoured else ""))
    for line in not_honoured:
        print(f"  {line}")
    return honoured


def stage_boxes(tsv: str, state_path: str, tiles: set[int]) -> tuple[dict[int, Box] | None, tuple[float, float]]:
    """Tile id -> Stage box (None without a Stage mosaic), and the full-res tile shape (the config's tile images,
    else TILE_PX). Prints where the Stage mosaic came from."""
    path, questions, where = find_stage(tsv, state_path)
    shape = (TILE_PX, TILE_PX)
    if path is None:
        print(f"Stage mosaic: {where}")
        return None, shape
    import pair_rounds
    if questions:
        try:
            shape = pair_rounds.tile_shape(questions, sorted(tiles))
        except (SystemExit, KeyError, OSError):
            pass
    print(f"Stage mosaic: {path} (from {where}); tile {shape[0]:.0f} x {shape[1]:.0f} px")
    return pair_rounds.load_boxes(path, shape), shape


def load_section(tsv: str, state_path: str, need_stage: bool
                 ) -> tuple[list[dict], Calibration, dict[int, Box] | None, tuple[float, float]]:
    """The crosscheck rows, the trust rule, and (when needed, or to fill stage_dist into a TSV older than the column,
    as pair_rounds does) the Stage boxes and tile shape."""
    import calibrate
    joins = read_joins(tsv)
    lacks = any("stage_dist" not in j for j in joins)
    stage, shape = None, (TILE_PX, TILE_PX)
    if need_stage or lacks:
        stage, shape = stage_boxes(tsv, state_path, {j["A"] for j in joins} | {j["B"] for j in joins})
        if stage is not None and lacks:
            calibrate.add_stage_dist(joins, {t: (b[0], b[1]) for t, b in stage.items()})
            print("stage_dist filled from the Stage mosaic")
    return joins, calibration(joins), stage, shape


def fragment_links(tiles: list[int], joins: list[dict], stage: dict[int, Box] | None,
                   shape: tuple[float, float]) -> set[tuple[int, int]]:
    """A fragment's links: its tile pairs that are neighbours (overlapping, not diagonal: pair_rounds.adjacent_pairs)
    in the layout (the TSV's layout offsets) or in the Stage capture grid; smaller id first."""
    import pair_rounds
    inside = set(tiles)
    h, w = shape
    links = set(pair_rounds.adjacent_pairs(stage, inside)) if stage else set()
    for j in joins:
        a, b = int(j["A"]), int(j["B"])
        if a in inside and b in inside and (min(a, b), max(a, b)) not in links:
            dy, dx = j["layout_dy"], j["layout_dx"]
            if math.isfinite(dy) and math.isfinite(dx) and \
                    pair_rounds.adjacent_pairs({a: (0.0, 0.0, h, w), b: (dy, dx, dy + h, dx + w)}, {a, b}):
                links.add((min(a, b), max(a, b)))
    return links


def cut_links(tiles: list[int], links: set[tuple[int, int]], marked: set[int],
              pairs: set[tuple[int, int]]) -> list[list[int]]:
    """A fragment's parts once the links touching *marked* tiles and the *pairs* are removed; largest first."""
    return components(set(tiles), [(a, b) for a, b in links
                                   if a not in marked and b not in marked and (a, b) not in pairs])


def load_state(path: str) -> dict:
    """fragments.json, with what another script may leave out filled in: "next" (highest fragment number + 1), each
    fragment's "status" (open) and "parent" (None); a bare tile list becomes {"tiles": [...]}."""
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    frags = state.get("fragments") if isinstance(state, dict) else None
    if not isinstance(frags, dict):
        raise SystemExit(f'{path}: no "fragments" object (name -> {{"tiles": [...]}})')
    for name, frag in frags.items():
        if isinstance(frag, list):
            frag = frags[name] = {"tiles": frag}
        if not isinstance(frag, dict) or not isinstance(frag.get("tiles"), list):
            raise SystemExit(f'{path}: fragment {name} has no "tiles" list')
        frag["tiles"] = sorted(int(t) for t in frag["tiles"])
        frag.setdefault("parent", None)
        frag.setdefault("status", "open")
    if not isinstance(state.get("next"), int):
        nums = [int(m.group(1)) for m in (re.search(r"(\d+)$", k) for k in frags) if m]
        state["next"] = max(nums, default=0) + 1
    return state


def add_fragment(state: dict, tiles: list[int], parent: str | None) -> str:
    """Add an open fragment under the next free name f<NNN>; returns the name."""
    while (name := f"f{state['next']:03d}") in state["fragments"]:
        state["next"] += 1
    state["next"] += 1
    state["fragments"][name] = {"tiles": tiles, "parent": parent, "status": "open"}
    return name


def parse_target(arg: str) -> tuple[str, set[int] | None, set[tuple[int, int]]]:
    """'f002' -> ('f002', None, set()); 'f002:55,56,87' -> ('f002', {55, 56, 87}, set());
    'f002:55-56,87' -> ('f002', {87}, {(55, 56)})."""
    name, sep, rest = arg.partition(":")
    if not sep:
        return name, None, set()
    marked: set[int] = set()
    pairs: set[tuple[int, int]] = set()
    try:
        for item in (t.strip() for t in rest.split(",")):
            if "-" in item:
                a, b = (int(v) for v in item.split("-"))
                pairs.add((min(a, b), max(a, b)))
            elif item:
                marked.add(int(item))
    except ValueError:
        raise SystemExit(f"{arg}: after ':' come tile numbers or joins a-b, separated by commas") from None
    if not marked and not pairs:
        raise SystemExit(f"{arg}: no tiles after ':'")
    return name, marked, pairs


def split(tsv: str, state_path: str, names: list[str]) -> None:
    """Create fragments.json, or re-cut the named fragments James answered "not aligned" (at his tiles, if given)."""
    targets = [parse_target(arg) for arg in names]
    joins, cal, stage, shape = load_section(tsv, state_path, any(m is not None for _, m, _ in targets))
    placed = load_placed(tsv, state_path, joins)
    if not os.path.exists(state_path):
        if names:
            raise SystemExit(f"{state_path} does not exist yet; run split without fragment names first")
        tiles = {j["A"] for j in joins} | {j["B"] for j in joins}
        state = {"next": 1, "fragments": {}}
        for g in components(tiles, [(j["A"], j["B"]) for j in link_edges(joins, cal, placed)]):
            add_fragment(state, g, None)
    else:
        state = load_state(state_path)
        for name, marked, pairs in targets:
            frag = state["fragments"].get(name)
            if frag is None or frag["status"] != "open":
                raise SystemExit(f"{name} is not an open fragment in {state_path}")
            if len(frag["tiles"]) == 1:
                raise SystemExit(f"{name} is a single tile; it cannot be misjoined. Ask where it goes instead.")
            if marked is None:
                parts = cut(frag["tiles"], joins, cal, placed)
                frag["status"] = "split (not aligned)"
            else:
                outside = sorted((marked | {t for p in pairs for t in p}) - set(frag["tiles"]))
                if outside:
                    raise SystemExit(f"{name} does not hold tiles {outside}")
                links = fragment_links(frag["tiles"], joins, stage, shape)
                whole = components(set(frag["tiles"]), list(links))
                if len(whole) > 1:
                    print(f"{name}: not cut. Its {len(frag['tiles'])} tiles are not all neighbours in the layout"
                          f"{'' if stage else ' (and no Stage mosaic was found)'}: {len(whole)} groups before any cut,"
                          f" largest {[len(g) for g in whole[:5]]}. Give breakdown the Stage mosaic (see the docstring)")
                    continue
                lone = sorted(p for p in pairs if p not in links)
                if lone:
                    print(f"{name}: {[f'{a}-{b}' for a, b in lone]} are not neighbours there; nothing to cut")
                parts = cut_links(frag["tiles"], links, marked, pairs)
                what = " and ".join(x for x in (f"tiles {sorted(marked)}" if marked else "",
                                                f"joins {[f'{a}-{b}' for a, b in sorted(pairs)]}" if pairs else "") if x)
                if len(parts) == 1:
                    print(f"{name}: cutting {what} leaves it connected; it stays one fragment")
                    if pairs:
                        print("  The ManualOffsets rows 'a b nan nan' for those joins still drop their offsets in "
                              "Translate. A real cut needs a cut line across the fragment (data.lines in a seams answer).")
                    continue
                frag["status"] = f"split at {what}"
            for g in parts:
                add_fragment(state, g, name)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    open_frags = {k: v for k, v in state["fragments"].items() if v["status"] == "open"}
    sizes = sorted((len(v["tiles"]) for v in open_frags.values()), reverse=True)
    print(f"{len(open_frags)} open fragments; largest {sizes[:8]}; singletons {sizes.count(1)}")


def _side(a, b, c) -> float:
    """Which side of the directed line a -> b the point c lies on (sign); points are [y, x]."""
    return (b[1] - a[1]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[1] - a[1])


def crosses(p, q, points) -> bool:
    """True when the segment p-q (two tile centres) crosses the polyline: p and q lie strictly on opposite sides of
    one of its segments, and that segment reaches the line through p and q."""
    for r, s in itertools.pairwise(points):
        if _side(r, s, p) * _side(r, s, q) < 0 and _side(p, q, r) * _side(p, q, s) <= 0:
            return True
    return False


def answer_cuts(doc: dict, joins: list[dict]) -> tuple[dict[tuple[int, int], str], list[str]]:
    """The joins James's answer cuts -> why (mark, line, page), and warnings. *doc* is a question with its latest
    answer, or an answers --context line."""
    data = doc.get("data") or (doc.get("latest") or {}).get("data") or {}
    frames = {f["label"]: f for f in (doc.get("payload") or {}).get("frames", [])}
    out: dict[tuple[int, int], str] = {}
    warn: list[str] = []

    def centres(label: str) -> dict[int, np.ndarray] | None:
        f = frames.get(label) or {}
        c = f.get("tile_centres")
        return None if c is None else {int(k): np.asarray(v, dtype=float) for k, v in c.items()}

    def add(a, b, why: str) -> None:
        out.setdefault((min(int(a), int(b)), max(int(a), int(b))), why)

    for c in data.get("cuts", []):
        add(*c["tiles"], f"page cut at {c['point']} on {c['frame']}")
    for k, m in enumerate(data.get("marks", [])):
        if m.get("tiles"):  # resolved by the page
            add(*m["tiles"], f"mark {k + 1} at {m['point']}")
            continue
        cen = centres(m["frame"])
        if not cen or len(cen) < 2:
            raise SystemExit(f"mark {k + 1} on frame {m['frame']!r}: the question has no tile_centres for that frame;"
                             " rebuild the question with frames[].mosaic (build_questions.py)")
        pt = np.asarray(m["point"], dtype=float)
        a, b = sorted(cen, key=lambda t: float(np.linalg.norm(cen[t] - pt)))[:2]
        add(a, b, f"mark {k + 1} at {m['point']}")
    for k, ln in enumerate(data.get("lines", [])):
        found = {(min(int(a), int(b)), max(int(a), int(b))) for a, b in ln.get("joins", [])}
        cen = centres(ln["frame"])
        if cen is not None:
            pts = [np.asarray(p, dtype=float) for p in ln["points"]]
            found |= {(min(a, b), max(a, b)) for a, b in ((int(j["A"]), int(j["B"])) for j in joins)
                      if a in cen and b in cen and crosses(cen[a], cen[b], pts)}
        elif not found:
            warn.append(f"line {k + 1} on {ln['frame']!r}: the question has no tile_centres for that frame; nothing cut")
            continue
        if not found:
            warn.append(f"line {k + 1} on {ln['frame']!r} crosses no join; nothing cut")
        for a, b in sorted(found):
            add(a, b, f"line {k + 1}")
    return out, warn


def seams(tsv: str, state_path: str, answer_path: str) -> dict[str, list[str]]:
    """Cut the fragments at the joins James's answer marks; returns fragment -> join items ('a-b') cut."""
    joins = read_joins(tsv)
    with open(answer_path, encoding="utf-8") as f:
        doc = json.load(f)
    cuts, warn = answer_cuts(doc, joins)
    for w in warn:
        print("WARNING:", w)
    if not cuts:
        print("nothing to cut")
        return {}
    if not os.path.exists(state_path):
        split(tsv, state_path, [])
    state = load_state(state_path)
    owner = {t: k for k, v in state["fragments"].items() if v["status"] == "open" for t in v["tiles"]}
    targets: dict[str, list[str]] = defaultdict(list)
    qid = doc.get("id", "q?")
    print("ManualOffsets rows (no overlap: Translate drops the measured offset):")
    for (a, b), why in sorted(cuts.items()):
        print(f"  {a} {b} nan nan  # cut by James {qid} ({why})")
        fa, fb = owner.get(a), owner.get(b)
        if fa is None or fb is None:
            print(f"  note: {a}-{b}: tile {a if fa is None else b} is in no open fragment")
        elif fa != fb:
            print(f"  note: {a}-{b}: already apart ({fa}, {fb})")
        elif len(state["fragments"][fa]["tiles"]) > 1:
            targets[fa].append(f"{a}-{b}")
    items = [f"{k}:{','.join(v)}" for k, v in sorted(targets.items())]
    print("split targets:", " ".join(items) if items else "(none: every cut is already between fragments)")
    if items:
        split(tsv, state_path, items)
    return dict(targets)


def tile_pitch(joins: list[dict]) -> float:
    """The section's tile pitch: median over tiles of the distance to its nearest partner in the layout.

    Not the median over all joins: crosscheck pairs reach RADIUS 4.5 pitches, so that median is several pitches
    (RC3 1619, 2026-12-02: it let 4,100 and 7,500 px moves through on two joins). On a compressed layout this
    comes out below the capture pitch, which only makes more moves count as long, so it errs towards asking."""
    nearest: dict[int, float] = {}
    for j in joins:
        d = float(np.hypot(j["layout_dy"], j["layout_dx"]))
        for t in (j["A"], j["B"]):
            nearest[t] = min(nearest.get(t, d), d)
    return float(np.median(list(nearest.values())))


def propose(tsv: str, state_path: str, out: str) -> None:
    """Merges of two fragments that at least MIN_AGREEING strong joins agree on, and none contradicts."""
    joins, cal, _, _ = load_section(tsv, state_path, False)
    state = load_state(state_path)
    owner = {t: k for k, v in state["fragments"].items() if v["status"] == "open" for t in v["tiles"]}
    between = defaultdict(list)  # (fixed, moving) -> (implied move of `moving`, tile in fixed, tile in moving)
    pitch = tile_pitch(joins)
    for j in joins:
        fa, fb = owner.get(j["A"]), owner.get(j["B"])
        if fa is None or fb is None or fa == fb or j["best_ncc"] < min_peak_ncc(j, cal):
            continue
        move = peak_shift(j)  # moves B's fragment relative to A's
        if fa < fb:
            between[(fa, fb)].append((move, j["A"], j["B"]))
        else:
            between[(fb, fa)].append((-move, j["B"], j["A"]))
    proposals = []
    for (fa, fb), found in sorted(between.items()):
        moves = np.array([m for m, _, _ in found])
        med = np.median(moves, axis=0)
        if not (np.linalg.norm(moves - med, axis=1) <= MAX_PEAK_SHIFT).all():
            continue  # a strong join contradicts the others
        independent = min(len({a for _, a, _ in found}), len({b for _, _, b in found}))
        needed = MIN_AGREEING + (LONG_MOVE_EXTRA if float(np.linalg.norm(med)) > pitch else 0)
        if independent >= needed:
            proposals.append({"fixed": fa, "moving": fb, "move": [round(float(v), 1) for v in med],
                              "joins": len(found), "independent": independent})
    with open(out, "w", encoding="utf-8") as f:
        json.dump(proposals, f, indent=1)
    print(f"{len(proposals)} merges proposed of {len(between)} fragment pairs with a strong join -> {out}")


def main() -> None:
    """Dispatch the subcommand."""
    if len(sys.argv) < 4 or sys.argv[1] not in ("split", "seams", "propose"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "split":
        split(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif sys.argv[1] == "seams":
        if len(sys.argv) != 5:
            raise SystemExit(__doc__)
        seams(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        propose(sys.argv[2], sys.argv[3], sys.argv[4])


if __name__ == "__main__":
    main()
