"""Fill holes inside a layout with tiles that correlation could not place, at their 'plus' position.

usage: fill_gaps.py <layout> <plus layout> <out> [max overlap fraction, default 0.25] [min placed neighbours, default 2]
The plus layout (replace_tiles.py plus) holds every Prune tile at its stage position moved by the local offset. A tile
missing from <layout> is added at that position when at least the given number of its immediate neighbours are already
in the layout (so it sits inside the tissue, not at an isolated edge) and it overlaps no placed tile by more than the
given fraction of a tile. Repeats until nothing changes, so a run of missing tiles fills from its edges inward. Flat
resin and blank-ish tiles are the usual ones: correlation cannot place them, the layout around them is already right, and
a hole would otherwise show as black in the assembled image. Writes <out> and <out>.report.txt.

Run with RESCUE_SECTION_DIR set to the channel folder of the isolated copy. See ../SKILL.md."""
import os
import sys

import numpy as np

import nornir_imageregistration

import rescue_images

SECTION = os.environ["RESCUE_SECTION_DIR"]
TILE = 4080.0


def origins(mosaic: nornir_imageregistration.Mosaic) -> dict[int, np.ndarray]:
    """Tile number to origin (Y, X)."""
    out = {}
    for k, t in mosaic.ImageToTransform.items():
        p = t.Transform(np.array([[0.0, 0.0]]))[0]
        out[int(k[:-4])] = np.asarray(p.get() if hasattr(p, "get") else p, dtype=np.float64)
    return out


def overlap_fraction(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of a tile that two tiles at origins a and b share."""
    dy, dx = np.abs(a - b)
    return max(0.0, TILE - dy) * max(0.0, TILE - dx) / (TILE * TILE)


def main() -> None:
    """Add the fillable tiles and save."""
    layout = nornir_imageregistration.Mosaic.LoadFromMosaicFile(os.path.join(SECTION, sys.argv[1]))
    plus = nornir_imageregistration.Mosaic.LoadFromMosaicFile(os.path.join(SECTION, sys.argv[2]))
    out_name = sys.argv[3]
    max_overlap = float(sys.argv[4]) if len(sys.argv) > 4 else 0.25
    min_neighbours = int(sys.argv[5]) if len(sys.argv) > 5 else 2
    have, want = origins(layout), origins(plus)
    pitch = rescue_images.position_pitch(want)
    added: list[int] = []
    changed = True
    while changed:
        changed = False
        for t in sorted(set(want) - set(have)):
            neighbours = [n for n in have if np.linalg.norm(want[n] - want[t]) < 1.3 * pitch]
            if len(neighbours) < min_neighbours:
                continue
            if any(overlap_fraction(want[t], have[n]) > max_overlap for n in have if np.linalg.norm(have[n] - want[t]) < TILE):
                continue
            key = next(k for k in plus.ImageToTransform if int(k[:-4]) == t)
            layout.ImageToTransform[key] = plus.ImageToTransform[key]
            have[t] = want[t]
            added.append(t)
            changed = True
    left = sorted(set(want) - set(have))
    layout.SaveToMosaicFile(os.path.join(SECTION, out_name))
    text = f"filled {len(added)} tiles: {added}\nstill missing {len(left)} (isolated or would overlap): {left}\n"
    open(os.path.join(SECTION, out_name + ".report.txt"), "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
