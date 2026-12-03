"""score_stos.py scores a known shift near 1, a wrong pose near 0, and refuses swapped or mis-sized inputs."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nornir_imageregistration
import score_stos
from nornir_imageregistration.transforms.rigid import RigidNoRotation

SIZE = 320
SHIFT = (12, -7)  # (dy, dx): mapped pixel (y, x) shows the source at (y + 12, x - 7) relative to the control's


@pytest.fixture(scope="module")
def pair(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Control and mapped crops of one textured source, the mapped one offset by SHIFT, with full masks."""
    folder = tmp_path_factory.mktemp("score_stos")
    rng = np.random.default_rng(7)
    source = ndimage.gaussian_filter(rng.normal(size=(SIZE + 80, SIZE + 80)), 2.0)
    source = (255 * (source - source.min()) / np.ptp(source)).astype(np.uint8)
    y0, x0 = 40, 40
    dy, dx = SHIFT
    paths = {"control": str(folder / "0849_ctrl.png"), "mapped": str(folder / "0850_map.png"),
             "control_mask": str(folder / "0849_mask.png"), "mapped_mask": str(folder / "0850_mask.png")}
    Image.fromarray(source[y0:y0 + SIZE, x0:x0 + SIZE]).save(paths["control"])
    Image.fromarray(source[y0 + dy:y0 + dy + SIZE, x0 + dx:x0 + dx + SIZE]).save(paths["mapped"])
    mask = np.full((SIZE, SIZE), 255, np.uint8)
    Image.fromarray(mask).save(paths["control_mask"])
    Image.fromarray(mask).save(paths["mapped_mask"])
    return paths


def write_stos(folder: str, name: str, pair: dict[str, str], offset: tuple[float, float],
               dims: tuple[int, int] = (SIZE, SIZE)) -> str:
    """A .stos with a translation of offset (dy, dx) from mapped to control space."""
    stos = nornir_imageregistration.StosFile.Create(pair["control"], pair["mapped"], RigidNoRotation(offset),
                                                    pair["control_mask"], pair["mapped_mask"])
    stos.ControlImageDim = [1.0, 1.0, dims[1], dims[0]]
    stos.MappedImageDim = [1.0, 1.0, dims[1], dims[0]]
    path = os.path.join(folder, name)
    stos.Save(path)
    return path


def test_known_shift_scores_near_one(pair: dict[str, str], tmp_path) -> None:
    """A mapped pixel (y, x) is control pixel (y + dy, x + dx), so mapped -> control adds SHIFT."""
    stos = write_stos(str(tmp_path), "850-849.stos", pair, SHIFT)
    ncc, overlap, _, _ = score_stos.score(stos, pair["control"], pair["control_mask"], pair["mapped"],
                                          pair["mapped_mask"])
    assert ncc > 0.9
    assert overlap > 0.8


def test_wrong_pose_scores_low(pair: dict[str, str], tmp_path) -> None:
    """The same images with the shift's opposite: the texture no longer lines up."""
    stos = write_stos(str(tmp_path), "850-849.stos", pair, (-SHIFT[0], -SHIFT[1]))
    ncc, _, _, _ = score_stos.score(stos, pair["control"], pair["control_mask"], pair["mapped"],
                                    pair["mapped_mask"])
    assert abs(ncc) < 0.2


def test_swapped_inputs_are_refused(pair: dict[str, str], tmp_path) -> None:
    """Mapped first (the pair name's order) used to score about 0 with no error; now it names the mistake."""
    stos = write_stos(str(tmp_path), "850-849.stos", pair, SHIFT)
    with pytest.raises(SystemExit, match="swapped"):
        score_stos.score(stos, pair["mapped"], pair["mapped_mask"], pair["control"], pair["control_mask"])


def test_swapped_sizes_are_refused() -> None:
    """Renamed images still give the swap away by size."""
    stos = nornir_imageregistration.StosFile()
    stos.ControlImageName, stos.MappedImageName = "a.png", "b.png"
    stos.ControlImageDim, stos.MappedImageDim = [1.0, 1.0, 7212, 6990], [1.0, 1.0, 9529, 10816]
    score_stos.check_inputs(stos, "x.png", "y.png", (6990, 7212), (10816, 9529))
    with pytest.raises(SystemExit, match="swapped"):
        score_stos.check_inputs(stos, "x.png", "y.png", (10816, 9529), (6990, 7212))


def test_other_downsample_is_refused(pair: dict[str, str], tmp_path) -> None:
    """Images at half the .stos's downsample (twice its ImageDim) are refused, not scored."""
    stos = write_stos(str(tmp_path), "850-849.stos", pair, SHIFT, dims=(SIZE // 2, SIZE // 2))
    with pytest.raises(SystemExit, match="STOS_IMAGE_SHRINK"):
        score_stos.score(stos, pair["control"], pair["control_mask"], pair["mapped"], pair["mapped_mask"])
