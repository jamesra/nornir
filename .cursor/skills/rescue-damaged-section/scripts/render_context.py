"""Render a tile's neighbourhood in one layout at full detail, for "where does this tile go?" questions.

usage: render_context.py <layout.mosaic> <centre y> <centre x> <half width px> <ds> <out.jpg> [--box Y0 X0 Y1 X1 COLOUR] ...

Assembles only the tiles whose target boxes meet the window (centre +- half width, full-res mosaic px) from the
copy's RESCUE_FILTER pyramid at <ds> (4 = the 004 level), shifted so the window starts at (0, 0), and crops the window.
Each --box draws a rectangle in full-res mosaic coordinates (e.g. the tile's outline here, and dashed-style a second
colour for where the same tile sits in another layout). Run with RESCUE_SECTION_DIR as for the other scripts.
Assemble draws from mosaic (0, 0), which is why the subset is shifted first.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

import nornir_imageregistration
import nornir_imageregistration.mosaic_tileset
from nornir_imageregistration import Mosaic

import rescue_images

SECTION = rescue_images.section_dir()


def render(layout: str, cy: float, cx: float, half: float, ds: int) -> tuple[Image.Image, np.ndarray]:
    """Assemble the tiles meeting the window; return the RGB crop and the window's full-res origin (Y, X)."""
    mosaic = Mosaic.LoadFromMosaicFile(os.path.join(SECTION, layout))
    folder = rescue_images.level_dir(SECTION, ds)
    # A missing level or tile used to render as blank tissue without a word: the tileset drops tiles it cannot find
    # (RC3-v2 1506, 2026-12-06: QuantMean has no 008 level, and a layout_merge question was built from empty images).
    missing = [name for name in mosaic.ImageToTransform if not os.path.exists(os.path.join(folder, name))]
    if missing:
        raise SystemExit(f"render: {len(missing)} of {len(mosaic.ImageToTransform)} tile images missing in {folder} "
                         f"(e.g. {missing[0]}); choose a filter (RESCUE_FILTER) or ds that has them")
    ts =nornir_imageregistration.mosaic_tileset.CreateFromMosaic(mosaic, image_folder=folder, image_to_source_space_scale=ds)
    y0, x0, y1, x1 = cy - half, cx - half, cy + half, cx + half
    keep = {}
    for tid, tile in ts.items():
        b = tile.TargetSpaceBoundingBox
        if b.MaxY > y0 and b.MinY < y1 and b.MaxX > x0 and b.MinX < x1:
            name = "%03d.png" % int(tid)
            keep[name] = mosaic.ImageToTransform[name]
    origin = np.array([y0, x0])
    shift = -origin + 0.0
    for t in keep.values():
        t.TranslateFixed(shift)
    size = int(np.ceil(2 * half / ds))
    if keep:
        sub = nornir_imageregistration.mosaic_tileset.CreateFromMosaic(Mosaic(keep), image_folder=folder,
                                                                       image_to_source_space_scale=ds)
        img, _ = sub.AssembleImage(target_space_scale=1.0 / ds)
        a = np.nan_to_num(np.asarray(img).astype(np.float32))
        if a.max() <= 1.0:
            a *= 255.0
        canvas = np.zeros((size, size), np.uint8)
        h, w = min(a.shape[0], size), min(a.shape[1], size)
        canvas[:h, :w] = rescue_images.display_u8(a[:h, :w], None, rescue_images.crush(SECTION))
    else:
        canvas = np.zeros((size, size), np.uint8)
    return Image.fromarray(canvas).convert("RGB"), origin


def main() -> None:
    """Render the window and draw the requested boxes."""
    layout, cy, cx, half, ds, out = sys.argv[1], *map(float, sys.argv[2:5]), int(sys.argv[5]), sys.argv[6]
    im, origin = render(layout, cy, cx, half, ds)
    d = ImageDraw.Draw(im)
    args = sys.argv[7:]
    while args and args[0] == "--box":
        y0, x0, y1, x1 = (float(v) for v in args[1:5])
        colour = args[5]
        r = [(x0 - origin[1]) / ds, (y0 - origin[0]) / ds, (x1 - origin[1]) / ds, (y1 - origin[0]) / ds]
        d.rectangle(r, outline=colour, width=max(3, im.width // 300))
        args = args[6:]
    im.save(out, quality=88)
    print("wrote", out, im.size)


if __name__ == "__main__":
    main()
