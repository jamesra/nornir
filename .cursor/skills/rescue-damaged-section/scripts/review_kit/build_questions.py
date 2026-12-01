"""Build a batch of tile-pair questions for the review service (image_overlap; approve_images for loose images).

usage: build_questions.py <spec.json>

Writes <out>/batch.json plus one JPEG per tile. Submit it with review_client.py submit <out> (workstation, RC2
container), or copy the folder to the storage2 relay inbox and write READY last (build2); see the
rescue-damaged-section skill, "Asking James about tile pairs".

spec:
{
  "out": "/tmp/review/rc2_11_placement",          # a new local folder (scratch); created
  "batch": "rc2-11-2026-12-02-placement",         # unique batch name ([A-Za-z0-9_.-])
  "volume": "RC2", "section": 11,
  "project": {"name": "rc2-11", "title": "RC2 section 11 rescue",
              "goal": "What answering achieves, e.g. your placements become the tile moves installed in RC2-mirror"},
  "transform": {"kind": "mosaic", "name": "Translated.mosaic"},  # the transform the answers decide
  "owner": "Nornir GPU Build RC2", "dispatcher_item": 204,      # optional cross-references
  "tile_image": "/storage4/RC2/TEM/0011/Leveled/TilePyramid/004/{tile:03d}.png",  # {tile} = tile id
  "image_ds": 4,                       # downsample of those images (full-res px per image px)
  "max_px": 1024,                      # optional: shrink exported tiles to at most this many px per side
                                       # (a pyramid level's half-downsample level, if present, is exported too at 2x
                                       #  as the "hires" copy the view switches to when there is room)
  "mosaics": {"2015": "/path/Translated_2015.mosaic", "v8": "/path/Translated.mosaic"},  # optional
  "questions": [
    {"a": 115, "b": 116, "start": "v8", "description": "Why this pair is asked"},
    {"a": 51, "b": 69, "versions": ["2015", "v8", {"label": "candidate", "offset": [-61, -132]}], "description": "..."},
    {"frames": [{"label": "before", "src": "/abs/before.jpg"}, {"label": "after", "src": "/abs/after.jpg"}],
     "prompt": "Approve the repaired seam?", "description": "...", "choices": [{"value": "keep", "label": "Keep 2015"}]}
  ]
}
- "start" and each entry of "versions" name a mosaic in "mosaics", or give {"label", "offset": [dy, dx]}: tile b's
  image origin in tile a's image frame, full-res px (Y, X). Mosaic offsets use crosscheck_pairs.expected_offset
  (tile transforms mapped back, right for Grid tiles too).
- Every question needs a "description" (what it asks and why); "prompt" defaults to "How do tiles A and B overlap?".
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

Image.MAX_IMAGE_PIXELS = None
KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,79}$")
LEVEL_RE = re.compile(r"(TilePyramid[/\\])(\d{3})([/\\])")


class Builder:
    """Exports tile JPEGs once each and resolves mosaic offsets for one batch."""
    spec: dict
    out: str
    tiles: dict[int, dict]
    _mosaic_tiles: dict[str, dict]

    def __init__(self, spec: dict) -> None:
        self.spec = spec
        self.out = spec["out"]
        self.tiles = {}
        self._mosaic_tiles = {}

    def _export(self, path: str, ds: float, max_px: int, name: str) -> float:
        """Save the image at path as out/name (8-bit JPEG, at most max_px a side); return its ds (full-res px per px)."""
        im = Image.open(path)
        if im.mode not in ("L", "RGB"):
            arr = np.asarray(im).astype(np.float32)
            im = Image.fromarray(np.clip(arr * (255.0 / max(1.0, float(arr.max()))), 0, 255).astype(np.uint8))
        if max(im.size) > max_px:
            k = max_px / max(im.size)
            im = im.resize((round(im.size[0] * k), round(im.size[1] * k)), Image.LANCZOS)
            ds = ds / k
        im.save(os.path.join(self.out, name), quality=88)
        return ds

    def tile(self, tid: int) -> dict:
        """Export tile tid as a JPEG; return {"key", "file", "ds", "hires"?} (ds = full-res px per exported px).

        When tile_image is a pyramid level (.../TilePyramid/004/...) and the level at half that downsample exists,
        that level is exported too, at twice max_px, as the frame's "hires" copy (James, 2026-12-01: double-resolution
        tiles when there is room).
        """
        if tid not in self.tiles:
            ds = float(self.spec.get("image_ds", 1))
            max_px = int(self.spec.get("max_px", 1024))
            pattern = self.spec["tile_image"]
            name = f"tile_{tid}.jpg"
            info = {"key": f"tile{tid}", "file": name, "ds": self._export(pattern.format(tile=tid), ds, max_px, name)}
            m = LEVEL_RE.search(pattern)
            if m and int(m.group(2)) == ds and ds >= 2:
                fine = m.group(1) + f"{int(ds) // 2:03d}" + m.group(3)
                fine_path = (pattern[:m.start()] + fine + pattern[m.end():]).format(tile=tid)
                if os.path.exists(fine_path):
                    hi_name = f"tile_{tid}_2x.jpg"
                    info["hires"] = {"key": f"tile{tid}_2x", "file": hi_name,
                                     "ds": self._export(fine_path, ds / 2, 2 * max_px, hi_name)}
            self.tiles[tid] = info
        return self.tiles[tid]

    def _tileset(self, label: str) -> dict:
        if label not in self._mosaic_tiles:
            import nornir_imageregistration.mosaic_tileset
            from nornir_imageregistration import Mosaic
            path = self.spec["mosaics"][label]
            # The tileset keeps only tiles whose images exist, so point it at the pyramid level the tiles come from.
            self._mosaic_tiles[label] = nornir_imageregistration.mosaic_tileset.CreateFromMosaic(
                Mosaic.LoadFromMosaicFile(path), image_folder=os.path.dirname(self.spec["tile_image"]),
                image_to_source_space_scale=float(self.spec.get("image_ds", 1)))
        return self._mosaic_tiles[label]

    def version(self, version: str | dict, a: int, b: int) -> dict:
        """Resolve a mosaic label or {"label", "offset"} to {"label", "transform": {"translate": [dy, dx]}}."""
        if isinstance(version, dict):
            return {"label": str(version["label"]), "transform": {"translate": [float(v) for v in version["offset"]]}}
        # crosscheck_pairs reads its section folder at import; expected_offset itself doesn't use it.
        os.environ.setdefault("RESCUE_SECTION_DIR", os.path.dirname(self.spec["mosaics"][version]))
        import crosscheck_pairs
        ts = self._tileset(version)
        if a not in ts or b not in ts:
            raise KeyError(f"mosaic '{version}' lacks tile {a if a not in ts else b}")
        ta, tb = ts[a], ts[b]
        corner = np.array([tb.TargetSpaceBoundingBox.MinY - ta.TargetSpaceBoundingBox.MinY,
                           tb.TargetSpaceBoundingBox.MinX - ta.TargetSpaceBoundingBox.MinX])
        crosscheck_pairs.DS = 1
        dy, dx = crosscheck_pairs.expected_offset(ta, tb, corner)
        return {"label": str(version), "transform": {"translate": [round(float(dy), 1), round(float(dx), 1)]}}

    def common(self, q: dict, items: list[str]) -> dict:
        """Envelope fields shared by every question of the batch."""
        s = self.spec
        if not q.get("description"):
            raise SystemExit(f"question {items}: 'description' is required (what it asks and why)")
        project = s["project"]["name"] if isinstance(s["project"], dict) else s["project"]
        subject = {"volume": s["volume"], "sections": [int(s["section"])], "items": items}
        if s.get("transform"):
            subject["transform"] = s["transform"]
        out = {"schema": "review.question/1", "project": project, "subject": subject, "batch": s["batch"],
               "by": s.get("by", "rescue-damaged-section"), "description": q["description"]}
        for key in ("owner", "dispatcher_item"):
            if q.get(key, s.get(key)) is not None:
                out[key] = q.get(key, s.get(key))
        return out

    def question(self, q: dict) -> dict:
        """One review.question/1 object."""
        if "frames" in q:
            images, frames = {}, []
            for i, f in enumerate(q["frames"]):
                name = f"frame_{len(os.listdir(self.out))}_{i}{os.path.splitext(f['src'])[1].lower()}"
                shutil.copyfile(f["src"], os.path.join(self.out, name))
                images[f"f{i}"] = {"file": name}
                frames.append({"label": f["label"], "image": f"f{i}", "ds": float(f.get("ds", 1))})
            payload = {"frames": frames}
            for key in ("choices", "metrics"):
                if key in q:
                    payload[key] = q[key]
            return {**self.common(q, [f["label"] for f in q["frames"]]), "type": "approve_images",
                    "prompt": q.get("prompt", "Approve this result?"), "images": images, "payload": payload}
        a, b = int(q["a"]), int(q["b"])
        ta, tb = self.tile(a), self.tile(b)
        images = {}
        frames = {}
        for side, t, tid in (("a", ta, a), ("b", tb, b)):
            images[t["key"]] = {"file": t["file"]}
            frames[side] = {"image": t["key"], "ds": t["ds"], "label": f"tile {tid}"}
            if "hires" in t:
                images[t["hires"]["key"]] = {"file": t["hires"]["file"]}
                frames[side]["hires"] = {"image": t["hires"]["key"], "ds": t["hires"]["ds"]}
        payload: dict = {**frames, "allow": ["translate"]}
        if q.get("start") is not None:
            payload["start"] = self.version(q["start"], a, b)["transform"]
        if q.get("versions"):
            payload["versions"] = [self.version(v, a, b) for v in q["versions"]]
        return {**self.common(q, [f"tile {a}", f"tile {b}"]), "type": "image_overlap",
                "prompt": q.get("prompt", f"How do tiles {a} (blue) and {b} (orange) overlap?"),
                "images": images, "payload": payload}


def build(spec: dict) -> str:
    """Write <out>/batch.json and the images; return the folder."""
    out = spec["out"]
    if not KEY_RE.match(spec.get("batch", "")):
        raise SystemExit("spec needs a 'batch' name of [A-Za-z0-9_.-]")
    if os.path.exists(os.path.join(out, "batch.json")):
        raise SystemExit(f"{out} already holds a batch; use a new folder")
    os.makedirs(out, exist_ok=True)
    builder = Builder(spec)
    batch: dict = {"questions": [builder.question(q) for q in spec["questions"]]}
    if isinstance(spec["project"], dict):
        p = spec["project"]
        batch["projects"] = {p["name"]: {"volume": spec["volume"], "title": p["title"], "goal": p["goal"]}}
    if spec.get("volume_info"):
        batch["volumes"] = {spec["volume"]: spec["volume_info"]}
    with open(os.path.join(out, "batch.json"), "w", encoding="utf-8") as f:
        json.dump(batch, f, indent=1)
    return out


def main() -> None:
    """Build the batch named by the spec file."""
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    print(build(spec), len(spec["questions"]), "questions")


if __name__ == "__main__":
    main()
