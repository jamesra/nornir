"""Connected parts of a mosaic layout: tiles joined by overlapping in the layout.

James (2026-12-02, q000562/q000563): "disconnected portions of a .mosaic (not overlapping layouts) are always movable
independently in the views". The question builders split every piece, and the fixed body, into these parts; only one
part per question is fixed (the largest), every other part is its own movable piece.
"""
import numpy as np


def tile_boxes(ts: dict, tiles: list[int]) -> np.ndarray:
    """Full-res target boxes [minY, minX, maxY, maxX] of the tiles, one row per tile."""
    return np.array([[ts[t].TargetSpaceBoundingBox.MinY, ts[t].TargetSpaceBoundingBox.MinX,
                      ts[t].TargetSpaceBoundingBox.MaxY, ts[t].TargetSpaceBoundingBox.MaxX] for t in tiles], dtype=float)


def connected_parts(ts: dict, tiles: list[int]) -> list[list[int]]:
    """The tiles grouped into parts whose tiles overlap (positive area) a tile of the same part; largest part first.

    Tiles that only touch or sit apart are different parts."""
    tiles = sorted({int(t) for t in tiles})  # a tile listed twice is one tile (RC2 850: 2454 entries, 1369 tiles)
    if len(tiles) < 2:
        return [tiles] if tiles else []
    b = tile_boxes(ts, tiles)
    parent = list(range(len(tiles)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(tiles) - 1):
        r = b[i + 1:]
        hit = np.nonzero((np.minimum(b[i, 2], r[:, 2]) > np.maximum(b[i, 0], r[:, 0]))
                         & (np.minimum(b[i, 3], r[:, 3]) > np.maximum(b[i, 1], r[:, 1])))[0] + i + 1
        for j in hit:
            parent[find(int(j))] = find(i)
    groups: dict[int, list[int]] = {}
    for i, t in enumerate(tiles):
        groups.setdefault(find(i), []).append(t)
    return sorted(groups.values(), key=lambda g: (-len(g), g[0]))


def touches(ts: dict, tiles: list[int], lo: np.ndarray, hi: np.ndarray) -> bool:
    """Whether any of the tiles overlaps the full-res box lo..hi ([y, x] corners)."""
    b = tile_boxes(ts, tiles)
    return bool(np.any((b[:, 2] > lo[0]) & (b[:, 0] < hi[0]) & (b[:, 3] > lo[1]) & (b[:, 1] < hi[1])))
