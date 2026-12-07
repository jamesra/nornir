"""Score a section-to-section registration: masked, contrasted NCC of control vs mapped warped by the .stos.

usage: score_stos.py <pair.stos> <control.png> <control_mask.png> <mapped.png> <mapped_mask.png> [overlay.png]

The control comes first. Pair names are <mapped>-<control>, so 850-849 takes 849's image and mask, then 850's.
Swapped inputs scored about 0 at about 0.25 overlap with no error (RC2 850-849, 2026-12-03), so the script now
refuses images whose names or sizes match the .stos's other side, or whose sizes are not the .stos's ImageDim at
any role (another downsample: use the stos's own downsample, or STOS_IMAGE_SHRINK).

Follows the Stos-overlay-contrast rule: Leveled (not Blob) images at the stos's downsample with their Assemble
masks (STOS_IMAGE_SHRINK=2 scores a ds64 brute on ds32 images); each image is high-passed (image minus a Gaussian, sigma 25 px) and stretched over its masked tissue
(1-99 percentile) before the NCC, which counts only pixels inside both masks. Prints the NCC and the overlap
fraction; with an overlay path, writes a magenta (mapped) / green (control) overlay of the contrasted images."""
# The scoring is nornir_imageregistration.stos_quality.score_stos_contrasted, which SelectBestRegistrationChain also
# uses; this script only reads the command line and words the errors.
import os
import sys

import numpy as np
from PIL import Image

import nornir_imageregistration
from nornir_imageregistration import stos_quality


SHRINK = int(os.environ.get("STOS_IMAGE_SHRINK", "1"))  # e.g. 2: score a ds64 .stos on ds32 images


def load(path: str) -> np.ndarray:
    """Greyscale image as float32, shrunk by STOS_IMAGE_SHRINK."""
    return stos_quality.load_grey_image(path, SHRINK)


def contrast(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """High-pass, then stretch to 0..1 over the masked tissue."""
    return stos_quality.contrast_over_mask(img, mask)


def _refusal(stos: nornir_imageregistration.StosFile, error: stos_quality.StosInputMismatch) -> SystemExit:
    """The script's wording of a refused input: what is wrong and what to pass instead."""
    if error.swapped:
        return SystemExit(
            "score_stos: control and mapped are swapped: the control image (the .stos's first image line, "
            f"{stos.ControlImageName}) comes first, then its mask, then the mapped image ({stos.MappedImageName}) "
            "and its mask. Pair names are <mapped>-<control>.")
    control_shape, mapped_shape = error.control_shape, error.mapped_shape
    want_control, want_mapped = error.want_control, error.want_mapped
    assert want_control is not None and want_mapped is not None
    ratio = want_control[0] / max(control_shape[1], 1)
    return SystemExit(
        f"score_stos: the images are not the size the .stos was computed on (after STOS_IMAGE_SHRINK={SHRINK}): "
        f"control {control_shape[1]}x{control_shape[0]}, .stos {want_control[0]:.0f}x{want_control[1]:.0f}; "
        f"mapped {mapped_shape[1]}x{mapped_shape[0]}, .stos {want_mapped[0]:.0f}x{want_mapped[1]:.0f} "
        f"(stos/image width {ratio:.3f}). Use the images at the .stos's downsample, set STOS_IMAGE_SHRINK=n for "
        "images n times larger, or check the images are the mosaics the .stos was registered on.")


def check_inputs(stos: nornir_imageregistration.StosFile, control_path: str, mapped_path: str,
                 control_shape: tuple[int, ...], mapped_shape: tuple[int, ...]) -> None:
    """Refuse images the .stos was not computed on: control and mapped swapped, or at another downsample.

    Raises:
        SystemExit: The inputs do not fit the .stos; the message says which and what to pass instead.
    """
    try:
        stos_quality.check_stos_inputs(stos, control_path, mapped_path, control_shape, mapped_shape)
    except stos_quality.StosInputMismatch as error:
        raise _refusal(stos, error) from None


def score(stos_path: str, control_path: str, control_mask_path: str, mapped_path: str,
          mapped_mask_path: str) -> tuple[float, float, np.ndarray, np.ndarray]:
    """(NCC, overlap fraction of the control mask, contrasted control, contrasted warped mapped)."""
    try:
        result = stos_quality.score_stos_contrasted(stos_path, control_path, control_mask_path, mapped_path,
                                                    mapped_mask_path, shrink=SHRINK)
    except stos_quality.StosInputMismatch as error:
        raise _refusal(nornir_imageregistration.StosFile.Load(stos_path), error) from None
    return result.ncc, result.overlap, result.control, result.warped


def main() -> None:
    """Warp mapped image and mask into control space and score."""
    if len(sys.argv) < 6:
        raise SystemExit(__doc__)
    ncc, overlap, c, w = score(*sys.argv[1:6])
    print(f"ncc {ncc:.3f} overlap {overlap:.3f}")
    if len(sys.argv) > 6:
        rgb = np.stack([w, c, w], -1) * 255
        Image.fromarray(rgb.astype(np.uint8)).save(sys.argv[6])


if __name__ == "__main__":
    main()
