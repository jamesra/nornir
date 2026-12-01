"""Build a review question set (two-tile placement, flicker, pair views) that James answers in a browser.

usage: build_questions.py <spec.json>

The set is a folder under the web-served volumes root (Y:\\Volumes = /storage4 on Build2 =
http://rogue1.codepharm.net/). It holds index.html + review.js + review.css (copied from this folder),
questions.json, and one JPEG per tile. Answers come back as answers.json in the same folder (see answer_server.py
and the rescue-damaged-section skill).

spec:
{
  "out": "/storage4/MosaicRecovery/RC2/11/questions/2026-12-01",     # created; must not hold another set's files
  "title": "RC2 11: seams", "intro": "optional HTML",
  "tile_image": "/storage4/RC2/TEM/0011/Leveled/TilePyramid/004/{tile:03d}.png",  # {tile} = tile id
  "image_ds": 4,                       # downsample of those images (full-res px per image px)
  "max_px": 1024,                      # optional: shrink exported tiles to at most this many px per side
  "mosaics": {"2015": "/path/Translated_2015.mosaic", "fixed": "/path/Translated_final.mosaic"},  # optional
  "questions": [
    {"type": "placement", "id": "115-116", "a": 115, "b": 116, "start": "fixed", "note": "..."},
    {"type": "flicker", "id": "5-117", "a": 5, "b": 117, "versions": ["2015", "fixed"], "note": "..."},
    {"type": "pair", "id": "7-119", "a": 7, "b": 119, "versions": ["2015", "fixed"], "choices": ["2015", "fixed", "neither"]},
    {"type": "flicker", "id": "crops", "images": [{"label": "before", "src": "/abs/before.jpg"}, ...]}
  ]
}
- "start" (placement) and each entry of "versions" name a mosaic in "mosaics", or give {"label": "...",
  "offset": [dy, dx]}: tile b's image origin in tile a's image frame, full-res px (Y, X).
- Mosaic offsets use crosscheck_pairs.expected_offset (tile transforms mapped back, right for Grid tiles too).
- "choices" defaults to the version labels plus "neither" for pair and flicker questions.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

Image.MAX_IMAGE_PIXELS = None
STATIC = ("index.html", "review.js", "review.css")


class Builder:
    """Exports tile JPEGs once each and resolves mosaic offsets for one question set."""
    spec: dict
    out: str
    tiles: dict[int, dict]
    _mosaic_tiles: dict[str, dict]

    def __init__(self, spec: dict) -> None:
        self.spec = spec
        self.out = spec["out"]
        self.tiles = {}
        self._mosaic_tiles = {}

    def tile(self, tid: int) -> dict:
        """Export tile tid as a JPEG; return {id, src, w, h, ds} (w, h in image px, ds full-res px per image px)."""
        if tid not in self.tiles:
            src_path = self.spec["tile_image"].format(tile=tid)
            im = Image.open(src_path)
            if im.mode not in ("L", "RGB"):
                arr = np.asarray(im).astype(np.float32)
                im = Image.fromarray(np.clip(arr * (255.0 / max(1.0, float(arr.max()))), 0, 255).astype(np.uint8))
            ds = float(self.spec.get("image_ds", 1))
            max_px = int(self.spec.get("max_px", 1024))
            if max(im.size) > max_px:
                k = max_px / max(im.size)
                im = im.resize((round(im.size[0] * k), round(im.size[1] * k)), Image.LANCZOS)
                ds = ds / k
            name = f"tile_{tid}.jpg"
            im.save(os.path.join(self.out, name), quality=88)
            self.tiles[tid] = {"id": tid, "src": name, "w": im.size[0], "h": im.size[1], "ds": ds}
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

    def offset(self, version, a: int, b: int) -> dict:
        """Resolve a version (mosaic label or {"label", "offset"}) to {"label", "offset": [dy, dx] full-res}."""
        if isinstance(version, dict):
            return {"label": str(version["label"]), "offset": [float(v) for v in version["offset"]]}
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
        return {"label": str(version), "offset": [round(float(dy), 1), round(float(dx), 1)]}

    def question(self, q: dict) -> dict:
        """One question for questions.json."""
        kind = q["type"]
        out = {"id": str(q["id"]), "type": kind, "note": q.get("note", "")}
        if kind not in ("placement", "flicker", "pair"):
            raise ValueError(f"unknown question type {kind}")
        if "images" in q:
            if kind != "flicker":
                raise ValueError("'images' is only for flicker questions")
            out["images"] = []
            for i, image in enumerate(q["images"]):
                name = f"img_{out['id']}_{i}{os.path.splitext(image['src'])[1]}".replace("/", "_")
                shutil.copyfile(image["src"], os.path.join(self.out, name))
                out["images"].append({"label": image["label"], "src": name})
            out["choices"] = q.get("choices", [im["label"] for im in q["images"]] + ["neither"])
            return out
        a, b = int(q["a"]), int(q["b"])
        out["a"], out["b"] = self.tile(a), self.tile(b)
        if kind == "placement":
            out["start"] = self.offset(q["start"], a, b)["offset"] if q.get("start") is not None else None
        else:
            out["versions"] = [self.offset(v, a, b) for v in q["versions"]]
            out["choices"] = q.get("choices", [v["label"] for v in out["versions"]] + ["neither"])
        return out


def build(spec: dict) -> str:
    """Write the question set; return its folder."""
    out = spec["out"]
    os.makedirs(out, exist_ok=True)
    if os.path.exists(os.path.join(out, "answers.json")):
        raise SystemExit(f"{out} already has answers.json; use a new folder for a new question set")
    builder = Builder(spec)
    ids = [str(q["id"]) for q in spec["questions"]]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"question ids repeat: {ids}")
    questions = [builder.question(q) for q in spec["questions"]]
    doc = {"title": spec["title"], "intro": spec.get("intro", ""),
           "created": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "questions": questions}
    with open(os.path.join(out, "questions.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    for name in STATIC:
        shutil.copyfile(os.path.join(HERE, name), os.path.join(out, name))
    return out


def main() -> None:
    """Build the set named by the spec file."""
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    out = build(spec)
    print(out, len(spec["questions"]), "questions")


if __name__ == "__main__":
    main()
