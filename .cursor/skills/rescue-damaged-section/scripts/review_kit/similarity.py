"""Convert between review-kit image_overlap transforms and nornir_imageregistration's CenteredSimilarity2DTransform.

The review page places B (mapped) on A (control) in full-res px: a B point p lands at
``translate + c + scale * R(rotate) (p - c)``, with c B's centre and R counter-clockwise on screen (y down) by
``rotate`` degrees (schema/types/image_overlap.json, transform_convention). nornir_imageregistration's
CenteredSimilarity2DTransform maps ``p -> R_n(angle) s (p - c) + c + t`` with R_n(angle) clockwise on screen, so
the two are the same transform with ``t = translate``, ``angle = -radians(rotate)``, ``s = scale``. Pyre edits that
model (its STOS rigid runtime), so a page answer written through here opens in Pyre unchanged, and a Pyre .stos
(Rigid or CenteredSimilarity2D) gives the page's start pose through :func:`to_review`.

A .stos stores its transform in its images' pixels: pass ``ds`` (full-res px per stos image px) to scale both ways.
"""
from __future__ import annotations

import math

import numpy as np

import nornir_imageregistration
from nornir_imageregistration.transforms.rigid import CenteredSimilarity2DTransform


def from_review(transform: dict, b_size: tuple[float, float], ds: float = 1.0) -> CenteredSimilarity2DTransform:
    """The nornir transform of a page answer's ``transform`` ({translate, rotate?, scale?}).

    Args:
        transform: the answer's data.transform, full-res px.
        b_size: B's full-res (height, width), i.e. its image size times its frame ds.
        ds: full-res px per pixel of the transform's coordinate space (the stos images' downsample); 1 = full res.
    """
    ty, tx = (float(v) / ds for v in transform["translate"])
    centre = (float(b_size[0]) / 2 / ds, float(b_size[1]) / 2 / ds)
    return CenteredSimilarity2DTransform(target_offset=(ty, tx), source_rotation_center=centre,
                                         angle=-math.radians(float(transform.get("rotate", 0) or 0)),
                                         scalar=float(transform.get("scale", 1) or 1))


def to_review(t: nornir_imageregistration.ITransform, b_size: tuple[float, float], ds: float = 1.0) -> dict:
    """The page's {translate, rotate, scale} for a Rigid or CenteredSimilarity2D transform (e.g. a question's start).

    The page turns and scales B about B's centre, so translate is where the transform sends B's centre, minus it.

    Raises:
        ValueError: The transform flips (the page cannot show a flip).
    """
    if getattr(t, "flip_ud", False):
        raise ValueError("the transform flips Y; the review page cannot show a flipped B")
    centre = np.array([float(b_size[0]) / 2 / ds, float(b_size[1]) / 2 / ds])
    moved = np.asarray(t.Transform(centre.reshape(1, 2)), dtype=float).reshape(2)
    translate = (moved - centre) * ds
    return {"translate": [round(float(translate[0]), 2), round(float(translate[1]), 2)],
            "rotate": round(-math.degrees(float(t.angle)), 4),
            "scale": round(float(getattr(t, "scalar", 1.0) or 1.0), 6)}
