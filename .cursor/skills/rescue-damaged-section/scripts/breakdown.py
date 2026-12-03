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
thin strips. Both subcommands print which rule they used.

split, no fragments.json yet: fragments = connected groups of trusted joins over every tile (singletons included).
split <names>: those fragments were answered "not aligned". Each is cut at its weakest trusted joins (lowest
  ncc_at_layout) until no part holds more than half its tiles: a binary search for the bad seams. Repeating this on every "not aligned" answer always terminates: a single tile cannot be
  misjoined.
split <name>:<tiles>: James showed where it is wrong (the tiles of the region the question showed, or the two
  nearest tiles of each bad-seam mark, data.marks[].tiles). Only the trusted joins touching those tiles are cut: each
  listed tile becomes its own fragment and the rest of the fragment stays whole (it splits only where a listed tile
  was its one link). James, 2026-12-03 (Pending 108): "cut only the joins touching those tiles, leaving the rest of
  the body whole".
split <name>:<a>-<b>,...: cut only those joins (tile pairs) inside the fragment; it splits where they were its only
  links. Tile and join items can be mixed.
seams: apply James's "where to cut" answer (approve_images "cut" or "needs work", James 2026-12-03, q000702; see the
  type's cut_convention). <answer.json> is the question as GET /api/questions/<id> returns it (latest answer) or one
  line of review_client.py answers --context. Joins cut: data.cuts (the page's resolution of his marks and lines),
  else each mark's two nearest tiles in its frame's tile_centres; plus every crosscheck join whose centre-to-centre
  segment crosses one of his lines (crosscheck pairs reach several tile pitches, past the neighbours the page sees).
  A line that crosses no join cuts nothing and is reported. Creates fragments.json first if missing, prints the
  equivalent split targets and the ManualOffsets rows ("a b nan nan", cut by James qNNN) that drop those offsets in
  Translate, then splits.
propose: for each pair of fragments, the joins between them whose peak is strong (best_ncc >= MIN_NCC, or the
  calibrated threshold) each imply a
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
import itertools
import json
import os
import sys
from collections import defaultdict
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from calibrate import Calibration

MIN_NCC = 0.5          # RC3 1619 (2026-12-02): joins at or above this with the peak on the layout were consistent
MAX_PEAK_SHIFT = 96.0  # full-res px; peak and layout (or two joins' implied moves) agree within this
MIN_AGREEING = 2       # independent joins that must agree before a merge is proposed
MAX_OVERLAP = 0.5      # overlap_frac (overlap px / a 255x255 ds16 tile) above this contradicts the capture
LONG_MOVE_EXTRA = 1    # extra independent joins needed when the move is longer than a tile pitch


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
    """The NCC a strong join needs: the calibrated threshold for its overlap, else MIN_NCC."""
    return MIN_NCC if cal is None else cal.threshold(j["overlap_frac"])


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


def cut(tiles: list[int], joins: list[dict], cal: Calibration | None = None) -> list[list[int]]:
    """Halve a fragment answered "not aligned": drop its weakest trusted joins until no part keeps over half its tiles.

    Stopping at the first split shed one tile from RC3 1619's 41-tile body while James saw it wrong "deeper than a
    tile or two past the edge" (q000547, 2026-12-02). Halving at the weakest joins is a binary search for the bad
    seams: every "not aligned" at least halves the largest part, so a fragment of n tiles needs at most log2(n)
    rounds.
    """
    inside = set(tiles)
    half = len(tiles) // 2
    mine = sorted((j for j in joins if j["A"] in inside and j["B"] in inside and trusted(j, cal)),
                  key=lambda j: j["ncc_at_layout"])
    for k in range(len(mine) + 1):
        groups = components(inside, [(j["A"], j["B"]) for j in mine[k:]])
        if len(groups[0]) <= half:
            return groups
    return [[t] for t in tiles]


def cut_at(tiles: list[int], joins: list[dict], marked: set[int], cal: Calibration | None = None) -> list[list[int]]:
    """Cut a fragment only at the trusted joins touching the *marked* tiles; largest part first."""
    inside = set(tiles)
    return components(inside, [(j["A"], j["B"]) for j in joins if j["A"] in inside and j["B"] in inside
                               and trusted(j, cal) and j["A"] not in marked and j["B"] not in marked])


def cut_joins(tiles: list[int], joins: list[dict], pairs: set[tuple[int, int]],
              cal: Calibration | None = None) -> list[list[int]]:
    """Cut a fragment only at the given joins (tile pairs, smaller id first); largest part first."""
    inside = set(tiles)
    return components(inside, [(j["A"], j["B"]) for j in joins if j["A"] in inside and j["B"] in inside
                               and trusted(j, cal) and (min(j["A"], j["B"]), max(j["A"], j["B"])) not in pairs])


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
    joins = read_joins(tsv)
    cal = calibration(joins)
    if not os.path.exists(state_path):
        if names:
            raise SystemExit(f"{state_path} does not exist yet; run split without fragment names first")
        tiles = {j["A"] for j in joins} | {j["B"] for j in joins}
        groups = components(tiles, [(j["A"], j["B"]) for j in joins if trusted(j, cal)])
        state = {"next": 1, "fragments": {}}
        for g in groups:
            name = f"f{state['next']:03d}"
            state["next"] += 1
            state["fragments"][name] = {"tiles": g, "parent": None, "status": "open"}
    else:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
        for arg in names:
            name, marked, pairs = parse_target(arg)
            frag = state["fragments"].get(name)
            if frag is None or frag["status"] != "open":
                raise SystemExit(f"{name} is not an open fragment in {state_path}")
            if len(frag["tiles"]) == 1:
                raise SystemExit(f"{name} is a single tile; it cannot be misjoined. Ask where it goes instead.")
            if marked is None:
                parts = cut(frag["tiles"], joins, cal)
                frag["status"] = "split (not aligned)"
            else:
                outside = sorted((marked | {t for p in pairs for t in p}) - set(frag["tiles"]))
                if outside:
                    raise SystemExit(f"{name} does not hold tiles {outside}")
                parts = cut_at(frag["tiles"], joins, marked, cal)
                if pairs:
                    parts = [p for part in parts for p in cut_joins(part, joins, pairs, cal)]
                    parts.sort(key=lambda g: (-len(g), g[0]))
                what = " and ".join(x for x in (f"tiles {sorted(marked)}" if marked else "",
                                                f"joins {[f'{a}-{b}' for a, b in sorted(pairs)]}" if pairs else "") if x)
                if len(parts) == 1:
                    print(f"{name}: cutting {what} leaves it connected; it stays one fragment")
                    continue
                frag["status"] = f"split at {what}"
            for g in parts:
                child = f"f{state['next']:03d}"
                state["next"] += 1
                state["fragments"][child] = {"tiles": g, "parent": name, "status": "open"}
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
    with open(state_path, encoding="utf-8") as f:
        state = json.load(f)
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
    joins = read_joins(tsv)
    cal = calibration(joins)
    with open(state_path, encoding="utf-8") as f:
        state = json.load(f)
    owner = {t: k for k, v in state["fragments"].items() if v["status"] == "open" for t in v["tiles"]}
    between = defaultdict(list)  # (fixed, moving) -> (implied move of `moving`, tile in fixed, tile in moving)
    pitch = tile_pitch(joins)
    for j in joins:
        fa, fb = owner.get(j["A"]), owner.get(j["B"])
        if fa is None or fb is None or fa == fb or j["best_ncc"] < min_ncc(j, cal):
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
