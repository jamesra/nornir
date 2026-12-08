"""Assemble a mosaic of the isolated copy at a downsample from its RESCUE_FILTER tile pyramid and save an 8-bit PNG.

usage: assemble_mosaic.py <mosaic name> <downsample> [output folder, default the section folder]
Writes <output folder>/<mosaic name without extension>_ds<N>.png. Assemble translated or grid mosaics, not Stage
(stage mosaics have negative Y and render as a sliver).

Run with RESCUE_SECTION_DIR set to the channel folder of the isolated copy (<copy>/TEM/<section>/TEM). See ../SKILL.md."""
import os
import sys
import time

import numpy as np
from PIL import Image

import nornir_imageregistration
import nornir_imageregistration.mosaic_tileset
from nornir_imageregistration import Mosaic

import rescue_images

SECTION = rescue_images.section_dir()


def assemble(name: str, ds: int, level: int | None = None) -> np.ndarray:
    """The mosaic *name* (in the section folder) assembled at downsample ds from the filter's tiles at pyramid level
    *level* (default ds), as 8-bit for people (rescue_images.display_u8); drawn from the mosaic origin (0, 0)."""
    level = level or ds
    ts = nornir_imageregistration.mosaic_tileset.CreateFromMosaic(
        Mosaic.LoadFromMosaicFile(os.path.join(SECTION, name)),
        image_folder=rescue_images.level_dir(SECTION, level), image_to_source_space_scale=level)
    t0 = time.perf_counter()
    img, mask = ts.AssembleImage(target_space_scale=1.0 / ds)
    img = np.asarray(img)
    print("assembled", img.shape, img.dtype, f"{time.perf_counter() - t0:.0f}s",
          f"coverage {float(np.mean(np.asarray(mask) > 0)):.2f}", flush=True)
    a = np.nan_to_num(img.astype(np.float32, copy=False))
    if a.max() <= 1.0:
        a *= 255.0
    return rescue_images.display_u8(a, np.asarray(mask) > 0, rescue_images.crush(SECTION))


def main() -> None:
    """Assemble one mosaic and write the PNG."""
    name, ds = sys.argv[1], int(sys.argv[2])
    out_dir = sys.argv[3] if len(sys.argv) > 3 else SECTION
    Image.MAX_IMAGE_PIXELS = None
    out = os.path.join(out_dir, f"{os.path.splitext(name)[0]}_ds{ds}.png")
    Image.fromarray(assemble(name, ds)).save(out, compress_level=1)
    print("wrote", out, os.path.getsize(out) // 2**20, "MB")


if __name__ == "__main__":
    main()
