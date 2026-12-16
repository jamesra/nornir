"""Build image_overlap questions that place a rigid piece (one tile or a fragment of tiles) on the main body of a mosaic.

usage: piece_overlap_batch.py <spec.json>
spec: {"out": folder, "batch", "volume", "section", "project": {name, title, goal}, "owner", "dispatcher_item",
       "layout": "<mosaic in RESCUE_SECTION_DIR>", "margin": 5000, "hires_max_tiles": 20,
       "pieces": [{"name": "frag_1021", "tiles": [1021], "supersedes": "q000123", "description": "..."}]}

For each piece: A = the other tiles of the layout in a window around the piece (piece bounding box + margin,
full-res px) at ds8, with a ds4 "hires" copy when the piece has at most hires_max_tiles tiles; B = the piece's tiles
alone, cropped to their bounding box, as a PNG that is transparent where no tile covers it. `start` = B's origin in
A's frame where the layout has it now (full-res px [dy, dx]). A `placed` answer's translate minus `start` is the rigid
move for all the piece's tiles (written to <out>/pieces.json). Writes <out>/batch.json for review_client.py submit.
RESCUE_SECTION_DIR as for the other scripts.

Disconnected parts are always movable on their own (James, 2026-12-02, q000562: "Break each disconnected fragment of
the magenta mosaic into a separate movable part"). image_overlap moves only B, as one image, so a piece whose B has
several connected parts, or whose A window shows more than one part of the rest of the layout, is not asked here: it
goes to <out>/layout_merge_spec.json (the largest part of the rest fixed, every other part movable) for
layout_merge_batch.py, and the script says so.
"""
import json
import os
import sys

import numpy as np
from nornir_imageregistration import Mosaic
from PIL import Image

import mosaic_parts as mp
import place_tiles as pt
import render_context as rc
import rescue_images
from review_kit import envelope as env

SECTION = rescue_images.section_dir()


def render_subset(layout: str, keep: set[str], centre: np.ndarray, half: float, ds: int) -> tuple[np.ndarray, np.ndarray]:
    """Assemble only the named tiles in a square window; return the grey image and the window origin (Y, X)."""
    m = Mosaic.LoadFromMosaicFile(os.path.join(SECTION, layout))
    sub = Mosaic({k: v for k, v in m.ImageToTransform.items() if k in keep})
    tmp = os.path.join(SECTION, "_subset.mosaic")
    sub.SaveToMosaicFile(tmp)
    try:
        im, origin = rc.render(os.path.basename(tmp), centre[0], centre[1], half, ds)
    finally:
        os.remove(tmp)
    return np.asarray(im)[..., 0], origin


def main() -> None:
    """Render A/B images for every piece and write batch.json."""
    spec = json.load(open(sys.argv[1]))
    out = spec["out"]
    os.makedirs(out, exist_ok=True)
    layout = spec["layout"]
    ts = pt.tiles_of(layout)
    every = {"%03d.png" % t for t in ts}
    questions, record, regions = [], {}, []
    for p in spec["pieces"]:
        name, tiles = p["name"], [int(t) for t in p["tiles"]]
        keep = {"%03d.png" % t for t in tiles}
        boxes = mp.tile_boxes(ts, tiles)
        lo, hi = boxes[:, :2].min(0), boxes[:, 2:].max(0)
        b_centre, b_half = (lo + hi) / 2, float(np.max(hi - lo) / 2)
        a_half = b_half + spec.get("margin", 5000)
        rest = mp.connected_parts(ts, [t for t in ts if t not in set(tiles)])
        in_a = [g for g in rest if mp.touches(ts, g, b_centre - a_half, b_centre + a_half)]
        if len(mp.connected_parts(ts, tiles)) > 1 or len(in_a) > 1:
            # disconnected parts must each move: a layout_merge question instead (layout_merge_batch splits B's parts)
            body = rest[0]
            pieces = [{"name": "body", "tiles": body, "fixed": True}]
            pieces += [{"name": f"part{k + 2:02d}", "tiles": g} for k, g in enumerate(g for g in in_a if g is not body)]
            pieces.append({"name": name, "tiles": tiles})
            region = {"name": name, "prompt": f"Where does {name} go? Every disconnected part moves on its own.",
                      "description": p["description"], "pieces": pieces}
            if p.get("supersedes"):
                region["supersedes"] = p["supersedes"]
            regions.append(region)
            print(f"{name}: B has {len(mp.connected_parts(ts, tiles))} part(s), A shows {len(in_a)}: "
                  "moved to layout_merge_spec.json", flush=True)
            continue
        images, frames = {}, {}
        levels = [8] + ([4] if len(tiles) <= spec.get("hires_max_tiles", 20) else [])
        for ds in levels:
            a, a_org = render_subset(layout, every - keep, b_centre, a_half, ds)
            b, b_org = render_subset(layout, keep, b_centre, b_half, ds)
            fa, fb = f"{name}_a_ds{ds}.png", f"{name}_b_ds{ds}.png"
            Image.fromarray(a).save(os.path.join(out, fa), optimize=True)
            Image.fromarray(np.dstack([b, b, b, np.where(b > 0, 255, 0).astype(np.uint8)])).save(os.path.join(out, fb), optimize=True)
            images[f"a{ds}"], images[f"b{ds}"] = {"file": fa}, {"file": fb}
            frames[ds] = (a_org, b_org)
        a_org, b_org = frames[8]
        start = (b_org - a_org).round(1).tolist()
        # tiles: each side's tile ids (the type allows a count or a list), so the page offers "not aligned" for a side
        # with several (James, q000414), and pair_rounds' answer-history check knows the piece's edge from the
        # service alone (subject.items is capped); A lists the other tiles that reach its window
        # origin: each image's top-left in full-res mosaic px [y, x] (layout), so an answer's A-frame coordinates map
        # to the mosaic from the service alone (answers --context)
        others = sorted(int(t) for t in ts if int(t) not in set(tiles))
        ob = mp.tile_boxes(ts, others).reshape(-1, 4)
        lo_a, hi_a = b_centre - a_half, b_centre + a_half
        in_window = (ob[:, 2] > lo_a[0]) & (ob[:, 0] < hi_a[0]) & (ob[:, 3] > lo_a[1]) & (ob[:, 1] < hi_a[1])
        fa = {"image": "a8", "ds": 8, "tiles": [t for t, w in zip(others, in_window) if w],
              "origin": [round(float(v), 1) for v in a_org]}
        fb = {"image": "b8", "ds": 8, "tiles": tiles, "origin": [round(float(v), 1) for v in b_org]}
        if 4 in frames:
            fa["hires"], fb["hires"] = {"image": "a4", "ds": 4}, {"image": "b4", "ds": 4}
        q = env.envelope(spec, "image_translation_transform", f"Where does {name} go on the main body?", p["description"],
                         env.subject_items([name], tiles), transform={"kind": "mosaic", "name": layout})
        q |= {"images": images, "payload": {"a": fa, "b": fb, "start": {"translate": start}, "allow": ["translate"]}}
        if p.get("supersedes"):
            q["supersedes"] = p["supersedes"]
        questions.append(q)
        record[name] = {"tiles": tiles, "start": start, "layout": layout}
        print(name, len(tiles), "tiles, start", start, "levels", levels, flush=True)
    with open(os.path.join(out, "batch.json"), "w") as f:
        json.dump(env.batch_file(spec, questions), f, indent=1)
    json.dump(record, open(os.path.join(out, "pieces.json"), "w"), indent=1)
    if regions:
        lm = {k: spec[k] for k in ("batch", "volume", "section", "project", "owner", "dispatcher_item") if k in spec}
        lm |= {"out": os.path.join(out, "layout_merge"), "layout": layout, "regions": regions}
        json.dump(lm, open(os.path.join(out, "layout_merge_spec.json"), "w"), indent=1)
        print(f"{len(regions)} piece(s) need layout_merge: run layout_merge_batch.py {os.path.join(out, 'layout_merge_spec.json')}"
              " and submit its batch.json too")


if __name__ == "__main__":
    main()
