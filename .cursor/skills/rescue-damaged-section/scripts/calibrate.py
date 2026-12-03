"""Calibrate the "is this join already right?" NCC threshold per section, and check it against James's answers.

James (2026-12-03): "It would be good to check your assumption about what is a good fit during the process. Perhaps
ZNCC or another method to inform what a random placement vs a human validated placement look like in the context of
all scores."

usage:
  calibrate.py <crosscheck.tsv>             null by overlap, near-pair scores, joins trusted by the fixed and new rule
  calibrate.py <pair_rounds config.json>    the same for its crosscheck, plus every answer checked against the null

The null: crosscheck_pairs.py scores every pair within RADIUS 4.5 Stage pitches. Pairs whose Stage corners are more
than NULL_PITCHES pitches apart never overlapped in the capture, so their best_ncc (the highest NCC over every
placement with enough overlap) is what a random match scores on this section's texture. A thin strip has fewer
pixels, so its random best is higher: on RC3 (ds4 QuantMean) far pairs reached p95 0.72 on 1619 and 0.92 on 1666, at
overlap_frac ~0.05, the search's minimum. So the far pairs are binned by overlap_frac (BIN_EDGES); walking from thin
to thick, a bin with fewer than MIN_NULL far pairs is pooled with the next one (a thin last bin with the one before).
Each bin's threshold is its QUANTILE of the null, never below breakdown.MIN_NCC and never below a thicker bin's
threshold (less overlap never needs less evidence). The section is calibrated when the TSV has stage_dist
(crosscheck_pairs.py writes it; pair_rounds fills it from the Stage mosaic for older TSVs) and at least MIN_NULL far
pairs with a finite score; otherwise every bin is the fixed MIN_NCC, and the output says why.

Checking against James (pair_rounds answers): for each placed pair, the NCC at his placement: the crosscheck's
ncc_at_layout when the layout already puts B within MATCH_PX of it; else scored on the ds16 tiles exactly as
crosscheck_pairs.py does, when RESCUE_SECTION_DIR and RESCUE_FILTER are set as for that script; else best_ncc when
the crosscheck peak is within MATCH_PX of it. Its percentile in its bin's null, whether the fixed and calibrated
thresholds pass it, and whether the crosscheck peak was within AGREE_PX of his placement. A "no overlap" answer on a
join the rule trusts is the failure to watch: always listed.
"""
from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breakdown

NULL_PITCHES = 1.5         # Stage corners further apart than this many pitches: never neighbours in the capture
QUANTILE = 99.0            # percentile of the null a trusted join must reach
BIN_EDGES = (0.07, 0.10, 0.15)  # overlap_frac bin edges; minimum overlap is ~0.046, capture neighbours ~0.10-0.12
MIN_NULL = 200             # far pairs a bin (and the section) needs: p99 then lies between the 2nd and 3rd highest
MATCH_PX = 24.0            # full-res px: a layout or peak this close to James's placement scores his placement
AGREE_PX = 150.0           # full-res px: the crosscheck peak agrees with James's placement
TILE_PX = 255 * 255        # overlap_frac's unit: overlap px / a 255 x 255 ds16 tile
MIN_OVERLAP_PX = 3000      # = crosscheck_pairs.MIN_OVERLAP_PX (that module needs RESCUE_SECTION_DIR to import)


@dataclass
class Bin:
    """One overlap_frac bin: [lo, hi), its null and near-pair scores, the null quantile and the threshold."""
    lo: float
    hi: float
    null: np.ndarray
    near: np.ndarray
    quantile: float
    threshold: float

    def label(self) -> str:
        """'<0.07', '0.07-0.15', '>=0.15' or 'all'."""
        if self.lo <= 0 and math.isinf(self.hi):
            return "all"
        if self.lo <= 0:
            return f"<{self.hi:g}"
        return f">={self.lo:g}" if math.isinf(self.hi) else f"{self.lo:g}-{self.hi:g}"


@dataclass
class Calibration:
    """A section's trust thresholds by overlap_frac; reason says why it fell back to the fixed MIN_NCC."""
    bins: list[Bin]
    far: int
    pitch: float
    reason: str

    @property
    def calibrated(self) -> bool:
        """True when the thresholds come from this section's null."""
        return not self.reason

    def bin_of(self, overlap_frac: float) -> Bin:
        """The bin holding overlap_frac."""
        for b in self.bins:
            if overlap_frac < b.hi:
                return b
        return self.bins[-1]

    def threshold(self, overlap_frac: float) -> float:
        """The NCC a join with this overlap must reach to be trusted."""
        return self.bin_of(overlap_frac).threshold

    def percentile(self, score: float, overlap_frac: float) -> float | None:
        """Percent of the bin's null scoring below score; None without a null."""
        null = self.bin_of(overlap_frac).null
        return float(100.0 * np.mean(null < score)) if null.size else None

    def summary(self) -> str:
        """One line: where the thresholds come from and, when calibrated, null quantile -> threshold per bin."""
        if not self.calibrated:
            return f"trust: fixed MIN_NCC {breakdown.MIN_NCC:g} ({self.reason})"
        parts = ", ".join(f"{b.label()} {b.quantile:.2f}->{b.threshold:.2f} (n={b.null.size})" for b in self.bins)
        return (f"trust: calibrated from {self.far} far Stage pairs; null p{QUANTILE:g} -> threshold by overlap_frac: "
                f"{parts}")


def fixed(reason: str, far: int = 0, pitch: float = float("nan")) -> Calibration:
    """The old rule: one bin at MIN_NCC."""
    empty = np.array([])
    return Calibration([Bin(0.0, math.inf, empty, empty, float("nan"), breakdown.MIN_NCC)], far, pitch, reason)


def stage_pitch(joins: list[dict]) -> float:
    """Median over tiles of the Stage distance to the nearest partner."""
    nearest: dict[int, float] = {}
    for j in joins:
        for t in (j["A"], j["B"]):
            nearest[t] = min(nearest.get(t, j["stage_dist"]), j["stage_dist"])
    return float(np.median(list(nearest.values())))


def from_joins(joins: list[dict]) -> Calibration:
    """The section's calibration from its crosscheck rows (fixed MIN_NCC when the null is unusable)."""
    rows = [j for j in joins if math.isfinite(j.get("stage_dist", math.nan))]
    if not rows:
        return fixed("the crosscheck TSV has no stage_dist column; rerun crosscheck_pairs.py")
    pitch = stage_pitch(rows)
    scored = [j for j in rows if math.isfinite(j["best_ncc"])]
    far_rows = [j for j in scored if j["stage_dist"] > NULL_PITCHES * pitch]
    if len(far_rows) < MIN_NULL:
        return fixed(f"{len(far_rows)} far Stage pairs; a null needs {MIN_NULL}", len(far_rows), pitch)
    near_rows = [j for j in scored if j["stage_dist"] <= NULL_PITCHES * pitch]
    far_of = np.array([j["overlap_frac"] for j in far_rows])
    edges = (0.0, *BIN_EDGES, math.inf)
    spans: list[list[float]] = []
    lo = edges[0]
    for k in range(1, len(edges)):
        hi = edges[k]
        if np.count_nonzero((far_of >= lo) & (far_of < hi)) >= MIN_NULL or k == len(edges) - 1:
            spans.append([lo, hi])
            lo = hi
    last = spans[-1]
    if len(spans) > 1 and np.count_nonzero((far_of >= last[0]) & (far_of < last[1])) < MIN_NULL:
        tail = spans.pop()
        spans[-1][1] = tail[1]

    def scores(sel: list[dict], lo: float, hi: float) -> np.ndarray:
        return np.sort([j["best_ncc"] for j in sel if lo <= j["overlap_frac"] < hi])

    bins = []
    for lo, hi in spans:
        null = scores(far_rows, lo, hi)
        q = float(np.percentile(null, QUANTILE))
        bins.append(Bin(lo, hi, null, scores(near_rows, lo, hi), q, max(breakdown.MIN_NCC, q)))
    for k in range(len(bins) - 2, -1, -1):
        bins[k].threshold = max(bins[k].threshold, bins[k + 1].threshold)
    return Calibration(bins, len(far_rows), pitch, "")


def add_stage_dist(joins: list[dict], stage_corner: dict[int, tuple[float, float]]) -> None:
    """Fill stage_dist (Stage corner distance, full-res px) into rows that lack it, for TSVs older than the column."""
    for j in joins:
        if "stage_dist" not in j and j["A"] in stage_corner and j["B"] in stage_corner:
            (ay, ax), (by, bx) = stage_corner[j["A"]], stage_corner[j["B"]]
            j["stage_dist"] = float(math.hypot(by - ay, bx - ax))


def score_placement(a: int, b: int, offset: np.ndarray) -> tuple[float, float] | None:
    """crosscheck_pairs.py's masked NCC of tile b at offset (full-res [dy, dx], b's origin in a's frame) and its
    overlap_frac, on the ds16 tiles; None when RESCUE_SECTION_DIR / RESCUE_FILTER are not set or a tile is missing."""
    if not (os.environ.get("RESCUE_SECTION_DIR") and os.environ.get("RESCUE_FILTER")):
        return None
    import crosscheck_pairs as cp
    if not all(os.path.exists(os.path.join(cp.IMG, f"{t:03d}.png")) for t in (a, b)):
        return None
    ta, ma, _ = cp.masked_tile(a)
    tb, mb, _ = cp.masked_tile(b)
    return masked_ncc_at(ta, ma, tb, mb, offset, cp.DS)


def masked_ncc_at(ta: np.ndarray, ma: np.ndarray, tb: np.ndarray, mb: np.ndarray, offset: np.ndarray,
                  ds: float) -> tuple[float, float]:
    """crosscheck_pairs.py's masked NCC of masked tile tb placed at offset (full-res [dy, dx], its origin in ta's
    frame) over masked tile ta, both at downsample ds, and the overlap_frac; -inf when the overlap is too small or
    flat. Host-only (NumPy)."""
    sy, sx = round(float(offset[0]) / ds), round(float(offset[1]) / ds)
    y0, y1 = max(0, sy), min(ta.shape[0], sy + tb.shape[0])
    x0, x1 = max(0, sx), min(ta.shape[1], sx + tb.shape[1])
    if y1 <= y0 or x1 <= x0:
        return -math.inf, 0.0
    pa, wa = ta[y0:y1, x0:x1].astype(np.float64), ma[y0:y1, x0:x1].astype(np.float64)
    pb, wb = tb[y0 - sy:y1 - sy, x0 - sx:x1 - sx].astype(np.float64), mb[y0 - sy:y1 - sy, x0 - sx:x1 - sx].astype(np.float64)
    n = float((wa * wb).sum())
    frac = n / TILE_PX
    if n < MIN_OVERLAP_PX:
        return -math.inf, frac
    sa, sb = float((pa * wb).sum()), float((wa * pb).sum())
    var_a = float((pa * pa * wb).sum()) - sa * sa / n
    var_b = float((wa * pb * pb).sum()) - sb * sb / n
    if var_a <= 4.0 * n or var_b <= 4.0 * n:
        return -math.inf, frac
    ncc = (float((pa * pb).sum()) - sa * sb / n) / math.sqrt(var_a * var_b)
    return (ncc if ncc <= 1.0001 else -math.inf), frac


def check_answers(cal: Calibration, joins: list[dict], pairs: dict) -> tuple[list[dict], list[dict]]:
    """James's placed pairs scored against the null, and his "no overlap" answers on joins either rule trusts."""
    rows = {(min(j["A"], j["B"]), max(j["A"], j["B"])): j for j in joins}
    placed, refuted = [], []
    for p in sorted(pairs.values(), key=lambda p: (min(p["a"], p["b"]), max(p["a"], p["b"]))):
        j = rows.get((min(p["a"], p["b"]), max(p["a"], p["b"])))
        if p["status"] == "no_overlap":
            if j is not None and (breakdown.trusted(j) or breakdown.trusted(j, cal)):
                refuted.append({"a": p["a"], "b": p["b"], "qid": p.get("qid"), "best_ncc": j["best_ncc"],
                                "overlap_frac": j["overlap_frac"], "old": breakdown.trusted(j),
                                "new": breakdown.trusted(j, cal)})
            continue
        if p["status"] != "placed":
            continue
        his = np.asarray(p["offset"], dtype=float)
        rec: dict = {"a": p["a"], "b": p["b"], "qid": p.get("qid"), "score": None, "source": None,
                     "overlap_frac": None, "peak_agrees": None, "peak_ncc": None}
        found = None
        peak_off = math.inf
        if j is not None:
            sign = 1.0 if j["A"] == p["a"] else -1.0
            layout = sign * np.array([j["layout_dy"], j["layout_dx"]])
            peak_off = float(np.linalg.norm(sign * np.array([j["best_dy"], j["best_dx"]]) - his))
            rec["peak_agrees"] = peak_off <= AGREE_PX
            rec["peak_ncc"] = j["best_ncc"]
            if np.linalg.norm(layout - his) <= MATCH_PX:
                found = (j["ncc_at_layout"], j["overlap_frac"], "layout")
        if found is None:
            s = score_placement(p["a"], p["b"], his)
            if s is not None:
                found = (s[0], s[1], "tiles")
        if found is None and j is not None and peak_off <= MATCH_PX:
            found = (j["best_ncc"], j["overlap_frac"], "peak")
        if found is not None:
            score, frac, source = found
            rec |= {"score": score, "overlap_frac": frac, "source": source,
                    "pct": cal.percentile(score, frac), "old": score >= breakdown.MIN_NCC,
                    "new": score >= cal.threshold(frac)}
        placed.append(rec)
    return placed, refuted


def answers_line(placed: list[dict], refuted: list[dict]) -> str:
    """One line: James's placed pairs in null-percentile terms, peaks that disagreed, no-overlap on trusted joins."""
    scored = [r for r in placed if r["score"] is not None]
    pct = [r["pct"] for r in scored if r.get("pct") is not None]
    parts = [f"James: {len(placed)} placed ({len(placed) - len(scored)} not scored yet)"]
    if pct:
        parts.append(f"null percentile median {np.median(pct):.1f}, min {min(pct):.1f}")
    if scored:
        parts.append(f"new rule passes {sum(r['new'] for r in scored)}/{len(scored)}, "
                     f"old {sum(r['old'] for r in scored)}/{len(scored)}")
    parts.append(f"crosscheck peak >{AGREE_PX:g} px off his placement: "
                 f"{sum(r['peak_agrees'] is False for r in placed)}")
    bad = [r for r in refuted if r["new"]]
    parts.append(f"'no overlap' on joins the rule trusts: {len(bad)}"
                 + (" " + ", ".join(f"{r['a']}|{r['b']}" for r in bad) if bad else ""))
    return "; ".join(parts)


def report(cal: Calibration, joins: list[dict], pairs: dict | None) -> None:
    """Print the null per bin, near-pair scores, trust counts and (with answers) James's pairs against the null."""
    print(cal.summary())
    if cal.calibrated:
        print(f"Stage pitch {cal.pitch:.0f} px; far = Stage corners > {NULL_PITCHES:g} pitches apart")
        print("bin         far_n  null_p50 p95   p99   thresh | near_n near_p10 p50   p90")
        for b in cal.bins:
            nq = np.percentile(b.null, [50, 95, 99])
            mq = np.percentile(b.near, [10, 50, 90]) if b.near.size else [math.nan] * 3
            print(f"{b.label():<11} {b.null.size:5d}  {nq[0]:.3f}    {nq[1]:.3f} {nq[2]:.3f} {b.threshold:.3f}  | "
                  f"{b.near.size:6d} {mq[0]:.3f}    {mq[1]:.3f} {mq[2]:.3f}")
    old = [breakdown.trusted(j) for j in joins]
    new = [breakdown.trusted(j, cal) for j in joins]
    print(f"trusted joins: fixed rule {sum(old)}, calibrated {sum(new)} "
          f"(fixed only {sum(o and not n for o, n in zip(old, new))}, calibrated only "
          f"{sum(n and not o for o, n in zip(old, new))}) of {len(joins)} pairs")
    if pairs is None:
        return
    placed, refuted = check_answers(cal, joins, pairs)
    print(answers_line(placed, refuted))
    for r in placed:
        if r["score"] is None:
            print(f"  placed {r['a']}|{r['b']} {r['qid']}: not scored (layout and peak off his placement; set "
                  f"RESCUE_SECTION_DIR and RESCUE_FILTER to score it on the tiles)")
            continue
        pct = "n/a" if r["pct"] is None else f"{r['pct']:.1f}"
        print(f"  placed {r['a']}|{r['b']} {r['qid']}: NCC {r['score']:.3f} ({r['source']}) overlap "
              f"{r['overlap_frac']:.3f} null pct {pct}; fixed {'pass' if r['old'] else 'fail'}, calibrated "
              f"{'pass' if r['new'] else 'fail'}; peak {r['peak_ncc']} "
              f"{'agrees' if r['peak_agrees'] else 'disagrees' if r['peak_agrees'] is False else 'n/a'}")
    for r in refuted:
        print(f"  NO OVERLAP {r['a']}|{r['b']} {r['qid']} on a trusted join: best_ncc {r['best_ncc']:.3f} overlap "
              f"{r['overlap_frac']:.3f}; fixed rule trusts {r['old']}, calibrated {r['new']}")


def main() -> None:
    """Report on a crosscheck TSV, or on a pair_rounds config (its crosscheck plus James's answers)."""
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    path = sys.argv[1]
    if path.lower().endswith(".json"):
        import pair_rounds
        cfg = pair_rounds.load_json(path)
        sec, answers, _ = pair_rounds.section_of(cfg)
        report(sec.cal, sec.joins, answers.get("pairs", {}))
    else:
        joins = breakdown.read_joins(path)
        report(from_joins(joins), joins, None)


if __name__ == "__main__":
    main()
