"""Nudge James's image_overlap placement to the best-scoring placement within a few pixels.

usage: nudge_placement.py <question id> [--radius PX] [--translate DY DX]

James (2026-12-01): "If I choose a translation, it needs to be treated as approximate. The AI can nudge my placement
if it provides a higher score within a few pixels."

- Reads the question and its latest `placed` answer from the review service (REVIEW_KIT_URL, as review_client.py),
  or scores --translate instead.
- Scores B on A with masked NCC over their overlap, on the question's own images (the "hires" copies when present).
- Searches a square of +-radius full-res px around the placement. The default radius is 3 x the answer's
  data.precision (full-res px per screen px when he saved), at least 2 image px.
- Moves only when the NCC gain is at least min_gain = max(MIN_NCC_GAIN, GAIN_FRACTION x (1 - NCC at his placement)):
  NCC noise shrinks as the match improves. Smaller gains are noise: on RC3 #203 (Quantized ds64, NCC ~0.24) gains of
  0.002-0.004 had moved placements 264-680 full-res px (floor now 0.038); an RC2 tile pair at NCC 0.90 gaining 0.010
  still moves (floor 0.005). The move is at most the radius (3 screen px).
- Prints one JSON line: placed and nudged [dy, dx] (full-res px), how far it moved, both scores, the gain, the gain
  floor, the largest move allowed (max_move_px, full-res px) and "advice". The nudged placement is the agent's to use;
  report the move ("nudged 4 px, NCC 0.41 -> 0.47").
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys
import urllib.request

import numpy as np
from PIL import Image
from scipy import fft

# The review site's client is installed once per host (review-service-questions skill, "Scripts"), not kept here.
sys.path.insert(0, os.environ.get("REVIEW_CLIENT") or os.path.expanduser("~/.review-kit"))
from review_client import SERVER, USER_AGENT, bearer, call  # noqa: E402

MIN_OVERLAP_FRACTION = 0.02  # of the smaller image's area; smaller overlaps are noise
MIN_NCC_GAIN = 0.005  # absolute floor on the NCC gain over James's placement
GAIN_FRACTION = 0.05  # the gain must also close this fraction of the gap between his placement's NCC and 1


def load_frame(q: dict, frame: dict) -> tuple[np.ndarray, float]:
    """Return (grey float32 image, ds) for a payload frame, using its hires copy when there is one."""
    use = frame.get("hires") or frame
    ref = q["images"][use["image"]]
    url = ref["url"] if "url" in ref else f"{SERVER}/blobs/{ref['blob']}"
    headers = {"User-Agent": USER_AGENT, **(bearer() if url.startswith(SERVER + "/") else {})}  # the site's token stays there
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        im = Image.open(io.BytesIO(r.read())).convert("L")
    return np.asarray(im, dtype=np.float32), float(use["ds"])


def rotate_b(b: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate B about its centre, counter-clockwise on screen, keeping its frame (corners outside become 0)."""
    if not degrees:
        return b
    im = Image.fromarray(b).rotate(degrees, resample=Image.BILINEAR, expand=False, fillcolor=0)
    return np.asarray(im, dtype=np.float32)


def masked_ncc_map(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, int, int]:
    """NCC of every placement of B on A (masked to pixels > 2); [s] means B's origin at +s in A's image frame.

    Returns (ncc map, NY, NX); index shifts modulo (NY, NX).
    """
    ny, nx = a.shape[0] + b.shape[0], a.shape[1] + b.shape[1]
    ma, mb = (a > 2).astype(np.float32), (b > 2).astype(np.float32)
    a, b = a * ma, b * mb
    f = lambda x: fft.rfft2(x, (ny, nx))
    inv = lambda x: fft.irfft2(x, (ny, nx))
    fa, fa2, fma = f(a), f(a * a), f(ma)
    fb, fb2, fmb = np.conj(f(b)), np.conj(f(b * b)), np.conj(f(mb))
    n = np.maximum(inv(fma * fmb), 0)
    sa, sb, sab = inv(fa * fmb), inv(fma * fb), inv(fa * fb)
    saa, sbb = inv(fa2 * fmb), inv(fma * fb2)
    min_n = MIN_OVERLAP_FRACTION * min(a.size, b.size)
    safe = np.where(n >= min_n, n, np.inf)
    num = sab - sa * sb / safe
    var_a, var_b = saa - sa * sa / safe, sbb - sb * sb / safe
    ok = (n >= min_n) & (var_a > 4.0 * safe) & (var_b > 4.0 * safe)
    ncc = np.where(ok, num / np.sqrt(np.where(ok, var_a * var_b, 1.0)), -np.inf)
    return np.where(ncc > 1.0001, -np.inf, ncc), ny, nx


def nudge(q: dict, translate: list[float], rotate: float, radius: float) -> dict:
    """Best NCC placement within radius (full-res px) of translate; both in full-res px [dy, dx]."""
    p = q["payload"]
    a, ds = load_frame(q, p["a"])
    b, ds_b = load_frame(q, p["b"])
    if abs(ds_b - ds) > 1e-6:  # bring B to A's scale
        k = ds_b / ds
        b = np.asarray(Image.fromarray(b).resize((round(b.shape[1] * k), round(b.shape[0] * k)), Image.LANCZOS),
                       dtype=np.float32)
    b = rotate_b(b, rotate)
    ncc, ny, nx = masked_ncc_map(a, b)
    r = max(2, math.ceil(radius / ds))
    cy, cx = round(translate[0] / ds), round(translate[1] / ds)
    ys, xs = np.arange(cy - r, cy + r + 1), np.arange(cx - r, cx + r + 1)
    win = ncc[np.ix_(ys % ny, xs % nx)]
    placed_score = float(ncc[cy % ny, cx % nx])
    iy, ix = np.unravel_index(int(np.argmax(win)), win.shape)
    best = float(win[iy, ix])
    gain = best - placed_score if np.isfinite(best) and np.isfinite(placed_score) else float("nan")
    min_gain = max(MIN_NCC_GAIN, GAIN_FRACTION * (1 - placed_score)) if np.isfinite(placed_score) else MIN_NCC_GAIN
    at_edge = bool(iy in (0, win.shape[0] - 1) or ix in (0, win.shape[1] - 1))
    if not np.isfinite(gain) or gain < min_gain or at_edge:
        dy, dx = float(translate[0]), float(translate[1])
    else:
        def vertex(m1: float, c: float, p1: float) -> float:
            """Parabola vertex offset in (-0.5, 0.5) from three samples, 0 when not a clean peak."""
            d = m1 - 2 * c + p1
            return 0.0 if not np.all(np.isfinite([m1, p1])) or d >= 0 else float(np.clip(0.5 * (m1 - p1) / d, -0.5, 0.5))
        sy = vertex(win[iy - 1, ix], best, win[iy + 1, ix]) if 0 < iy < win.shape[0] - 1 else 0.0
        sx = vertex(win[iy, ix - 1], best, win[iy, ix + 1]) if 0 < ix < win.shape[1] - 1 else 0.0
        dy, dx = (ys[iy] + sy) * ds, (xs[ix] + sx) * ds
    if not np.isfinite(gain):
        advice = "keep James's placement; it could not be scored"
    elif at_edge and gain > 0:
        # The true peak may lie outside the window: James's placement is then not "a few pixels" off.
        advice = "keep James's placement; the best score is at the search edge, so it is not a small nudge"
    elif gain < min_gain:
        advice = f"keep James's placement; the gain {gain:.4f} is below the noise floor {min_gain:.4f}"
    else:
        advice = "use nudged"
    return {"id": q["id"], "placed": [round(float(translate[0]), 1), round(float(translate[1]), 1)],
            "nudged": [round(float(dy), 1), round(float(dx), 1)],
            "moved_px": round(math.hypot(dy - translate[0], dx - translate[1]), 1),
            "ncc_placed": round(placed_score, 4) if np.isfinite(placed_score) else None,
            "ncc_nudged": (round(best, 4) if advice == "use nudged" else
                           round(placed_score, 4) if np.isfinite(placed_score) else None),
            "ncc_best_in_window": round(best, 4) if np.isfinite(best) else None,
            "gain": round(gain, 4) if np.isfinite(gain) else None, "min_gain": round(min_gain, 4),
            "max_move_px": r * ds, "image_ds": ds, "rotate": rotate,
            "best_at_search_edge": at_edge, "advice": advice}


def main() -> None:
    """Nudge the latest placement of one question and print the result as JSON."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("id")
    ap.add_argument("--radius", type=float, help="full-res px (default 3 x the answer's precision)")
    ap.add_argument("--translate", type=float, nargs=2, metavar=("DY", "DX"), help="score this instead of the answer")
    args = ap.parse_args()
    q = call(f"/api/questions/{args.id}")
    placed = next((x for x in reversed(q.get("answers", [])) if x["answer"] == "placed"), None)
    if args.translate:
        transform, precision = {"translate": args.translate}, None
    elif placed:
        transform, precision = placed["data"]["transform"], placed["data"].get("precision")
    else:
        raise SystemExit(f"{args.id} has no 'placed' answer; pass --translate DY DX")
    radius = args.radius if args.radius else 3 * float(precision or 4)
    print(json.dumps(nudge(q, transform["translate"], float(transform.get("rotate", 0) or 0), radius)))


if __name__ == "__main__":
    main()
