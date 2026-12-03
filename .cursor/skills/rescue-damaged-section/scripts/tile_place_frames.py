"""Frames and metrics for a "where does this tile go?" question (approve_images, one frame per candidate place).

usage: tile_place_frames.py <layout.mosaic> <tile> <out folder> --candidate LABEL DY DX [--candidate ...]
                            [--ds 4] [--margin 2500]

Each candidate is the tile moved rigidly by (DY, DX) full-res px from where <layout> puts it ("0 0" = as is). Every
frame shows the same window (covering all candidates plus --margin) at the same downsample: the other tiles of the
layout in magenta, the tile at that candidate place in green, added, with the tile's outline in yellow; gaps stay
black and overlaps turn white. For each candidate the tile's seam NCCs are measured (seam_table, ds16) and written
to <out>/metrics.json together with frames.json (label, file). The review-service-questions skill ("Which type for
which question") describes how to post them. RESCUE_SECTION_DIR as for the other scripts.
"""
import argparse
import json
import os

import numpy as np
from nornir_imageregistration import Mosaic
from PIL import Image, ImageDraw

import place_tiles as pt
import render_context as rc
import rescue_images
import seam_table as st

SECTION = os.environ["RESCUE_SECTION_DIR"]


def main() -> None:
    """Render one frame per candidate and score its seams."""
    ap = argparse.ArgumentParser()
    ap.add_argument("layout")
    ap.add_argument("tile", type=int)
    ap.add_argument("out")
    ap.add_argument("--candidate", nargs=3, action="append", metavar=("LABEL", "DY", "DX"), required=True)
    ap.add_argument("--ds", type=int, default=4)
    ap.add_argument("--margin", type=float, default=2500)
    ap.add_argument("--place", action="store_true",
                    help="also write <tile>_neigh.jpg (the window without the tile), <tile>_tile.jpg and place.json "
                         "for the payload `place` {a, b}; a placed answer's translate is the tile's image origin in "
                         "the window frame, so its mosaic move = window origin + translate - tile_origin")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    name = "%03d.png" % args.tile
    ts = pt.tiles_of(args.layout)
    b = ts[args.tile].TargetSpaceBoundingBox
    box = np.array([b.MinY, b.MinX, b.MaxY, b.MaxX])
    cands = [(lab, np.array([float(dy), float(dx)])) for lab, dy, dx in args.candidate]
    boxes = [box + np.r_[s, s] for _, s in cands]
    lo = np.min([bx[:2] for bx in boxes], 0) - args.margin
    hi = np.max([bx[2:] for bx in boxes], 0) + args.margin
    centre, half = (lo + hi) / 2, float(np.max(hi - lo) / 2)
    base = Mosaic.LoadFromMosaicFile(os.path.join(SECTION, args.layout))
    others = Mosaic({k: v for k, v in base.ImageToTransform.items() if k != name})
    others_path = os.path.join(SECTION, "_others.mosaic")
    others.SaveToMosaicFile(others_path)
    neigh, origin = rc.render(os.path.basename(others_path), centre[0], centre[1], half, args.ds)
    neigh = np.asarray(neigh)[..., 0].astype(np.float32)
    if args.place:
        Image.fromarray(neigh.astype(np.uint8)).save(os.path.join(args.out, f"{args.tile}_neigh.jpg"), quality=90)
        tile_png = os.path.join(rescue_images.level_dir(SECTION, args.ds), name)
        crush = rescue_images.crush(SECTION)
        tile = rescue_images.read_tile(tile_png, crush)
        Image.fromarray(rescue_images.display_u8(tile, rescue_images.valid_mask(tile, crush), crush)).save(os.path.join(args.out, f"{args.tile}_tile.jpg"), quality=90)
        tile_origin = np.asarray(base.ImageToTransform[name].Transform(np.array([[0.0, 0.0]])))[0]
        json.dump({"window_origin_yx": origin.tolist(), "ds": args.ds, "tile_origin_yx": tile_origin.tolist(),
                   "a": f"{args.tile}_neigh.jpg", "b": f"{args.tile}_tile.jpg",
                   "current_translate": (tile_origin - origin).tolist()},
                  open(os.path.join(args.out, "place.json"), "w"), indent=1)
    frames, metrics = [], {}
    for (label, shift), bx in zip(cands, boxes):
        m = Mosaic.LoadFromMosaicFile(os.path.join(SECTION, args.layout))
        m.ImageToTransform[name].TranslateFixed(shift)
        variant = os.path.join(SECTION, "_cand.mosaic")
        Mosaic({name: m.ImageToTransform[name]}).SaveToMosaicFile(variant)
        tile_img, _ = rc.render(os.path.basename(variant), centre[0], centre[1], half, args.ds)
        g = np.asarray(tile_img)[..., 0].astype(np.float32)
        rgb = np.clip(np.stack([neigh, g, neigh], -1), 0, 255).astype(np.uint8)
        im = Image.fromarray(rgb)
        d = ImageDraw.Draw(im)
        d.rectangle([(bx[1] - origin[1]) / args.ds, (bx[0] - origin[0]) / args.ds,
                     (bx[3] - origin[1]) / args.ds, (bx[2] - origin[0]) / args.ds],
                    outline=(255, 220, 0), width=max(3, im.width // 250))
        fname = f"{args.tile}_{label.replace(' ', '_')}.jpg"
        im.save(os.path.join(args.out, fname), quality=90)
        m.SaveToMosaicFile(variant)
        seams = st.seam_table(os.path.basename(variant), {args.tile})
        metrics[label] = {f"{k[0]}/{k[1]}": round(v, 2) for k, v in sorted(seams.items()) if np.isfinite(v)}
        frames.append({"label": label, "file": fname, "ds": args.ds})
        os.remove(variant)
    os.remove(others_path)
    json.dump(frames, open(os.path.join(args.out, "frames.json"), "w"), indent=1)
    json.dump(metrics, open(os.path.join(args.out, "metrics.json"), "w"), indent=1)
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
