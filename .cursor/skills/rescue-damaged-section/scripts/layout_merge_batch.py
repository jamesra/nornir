"""Build layout_merge questions: James drags a region's rigid fragments relative to each other (review-kit layout_merge).

usage: layout_merge_batch.py <spec.json>
spec: {"out": folder, "batch", "volume", "section", "project": {name, title, goal}, "owner", "dispatcher_item",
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
translated layout, then refine. Writes <out>/batch.json for review_client.py submit, and <out>/pieces.json.
RESCUE_SECTION_DIR and RESCUE_FILTER as for the other scripts.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

import mosaic_parts as mp
import piece_overlap_batch as pob
import place_tiles as pt
from review_kit import envelope as env

# The review service takes blobs up to 64 MB; above about that the upload dies with a broken pipe (RC2 825/850,
# 2026-12-02: 203-247 MB fixed bodies). A piece image over this is rendered coarser (ds doubled) until it fits, and a
# hires copy over it is dropped.
MAX_IMAGE_BYTES = 48 * 1024 * 1024
MAX_PIECES = 400  # schema/types/layout_merge.json payload.pieces maxItems
MAX_MOVABLE_PIECES = 8  # what James is shown: more than this goes to pair_rounds.py (James, 2026-12-03)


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


def main() -> None:
    """Render every region's pieces and write batch.json and pieces.json."""
    spec = json.load(open(sys.argv[1]))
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
            piece = {"label": p["name"], "image": f"{p['name']}{piece_ds}", "ds": piece_ds, "start": start, "tiles": tiles,
                     "layout_origin": layout_origin}
            # tile centres (full-res offsets from the piece origin): a click picks the nearest tile's piece
            piece["tile_centres"] = [[round((ts[t].TargetSpaceBoundingBox.MinY + ts[t].TargetSpaceBoundingBox.MaxY) / 2 - origin[0], 1),
                                      round((ts[t].TargetSpaceBoundingBox.MinX + ts[t].TargetSpaceBoundingBox.MaxX) / 2 - origin[1], 1)]
                                     for t in tiles
                                     if not p.get("fixed") or (np.all([ts[t].TargetSpaceBoundingBox.MaxY, ts[t].TargetSpaceBoundingBox.MaxX] >= lo)
                                                               and np.all([ts[t].TargetSpaceBoundingBox.MinY, ts[t].TargetSpaceBoundingBox.MinX] <= hi))]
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
        print(reg["name"], len(pieces), "pieces,", n_tiles, "tiles, levels", levels, flush=True)
    with open(os.path.join(out, "batch.json"), "w") as f:
        json.dump(env.batch_file(spec, questions), f, indent=1)
    json.dump(record, open(os.path.join(out, "pieces.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
