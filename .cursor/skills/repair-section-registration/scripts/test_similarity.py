"""The page's placement formula and nornir's CenteredSimilarity2DTransform agree (review_kit/similarity.py)."""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import similarity  # noqa: E402 - the script folder is not a package

import nornir_imageregistration  # noqa: E402


def page_point(transform: dict, b_size: tuple[float, float], p: np.ndarray) -> np.ndarray:
    """Where the page draws B's full-res point p (y, x) in A's frame (image_overlap.js: CSS rotate(-rot) scale(s))."""
    c = np.array(b_size, dtype=float) / 2
    t = math.radians(transform.get("rotate", 0))
    s = transform.get("scale", 1)
    y, x = p - c
    r = np.array([math.cos(t) * y - math.sin(t) * x, math.sin(t) * y + math.cos(t) * x])  # CCW on a y-down screen
    return np.asarray(transform["translate"], dtype=float) + c + s * r


@pytest.mark.parametrize("ds", [1.0, 64.0])
@pytest.mark.parametrize("transform", [
    {"translate": [5491.9, -1043.9], "rotate": -143.75, "scale": 1.0},
    {"translate": [120.0, 300.0], "rotate": 12.5, "scale": 1.037},
    {"translate": [-40.0, 7.0], "rotate": 0.0, "scale": 0.96},
])
def test_answer_maps_like_the_page(transform: dict, ds: float) -> None:
    b_size = (64000.0, 48000.0)
    t = similarity.from_review(transform, b_size, ds)
    pts = np.array([[0, 0], [0, 48000], [64000, 0], [12345, 6789], [32000, 24000]], dtype=float)
    got = np.asarray(t.Transform(pts / ds), dtype=float) * ds
    want = np.array([page_point(transform, b_size, p) for p in pts])
    np.testing.assert_allclose(got, want, atol=0.05 * ds)


def test_round_trip_and_itk_text() -> None:
    b_size = (6400.0, 4800.0)
    answer = {"translate": [120.0, -30.5], "rotate": 33.25, "scale": 1.012}
    t = similarity.from_review(answer, b_size)
    back = similarity.to_review(t, b_size)
    assert back["translate"] == pytest.approx(answer["translate"], abs=0.02)
    assert back["rotate"] == pytest.approx(answer["rotate"], abs=1e-3)
    assert back["scale"] == pytest.approx(answer["scale"], abs=1e-6)
    # The .stos text Pyre and the pipeline read: written and parsed by nornir itself
    loaded = nornir_imageregistration.transforms.factory.LoadTransform(t.ToITKString())
    assert similarity.to_review(loaded, b_size)["scale"] == pytest.approx(1.012, abs=1e-6)


def test_rigid_start_pose_recentres_on_b() -> None:
    """A Rigid turned about another centre still gives the page pose that draws B the same."""
    b_size = (1000.0, 800.0)
    rigid = nornir_imageregistration.transforms.Rigid(target_offset=(15.0, -20.0), source_rotation_center=(100.0, 50.0),
                                                       angle=math.radians(7.0))
    pose = similarity.to_review(rigid, b_size)
    pts = np.array([[0, 0], [1000, 800], [250, 600]], dtype=float)
    want = np.asarray(rigid.Transform(pts), dtype=float)
    got = np.array([page_point(pose, b_size, p) for p in pts])
    np.testing.assert_allclose(got, want, atol=0.05)
