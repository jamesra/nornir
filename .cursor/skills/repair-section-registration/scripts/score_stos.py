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
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

import nornir_imageregistration
import nornir_imageregistration.assemble


SHRINK = int(os.environ.get("STOS_IMAGE_SHRINK", "1"))  # e.g. 2: score a ds64 .stos on ds32 images
SIZE_TOLERANCE = 0.01  # relative; STOS_IMAGE_SHRINK's integer division and pyramid rounding move sizes by a pixel or two


def load(path: str) -> np.ndarray:
    """Greyscale image as float32, shrunk by STOS_IMAGE_SHRINK."""
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(path).convert("L")
    if SHRINK > 1:
        im = im.resize((im.width // SHRINK, im.height // SHRINK), Image.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def contrast(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """High-pass, then stretch to 0..1 over the masked tissue."""
    hp = img - ndimage.gaussian_filter(img, 25)
    vals = hp[mask]
    if vals.size == 0:
        return np.zeros_like(hp)
    lo, hi = np.percentile(vals, [1, 99])
    return np.clip((hp - lo) / max(hi - lo, 1e-6), 0, 1)


def stos_size(dim: list[float] | None) -> tuple[float, float] | None:
    """(width, height) of a .stos ImageDim line (x, y, width, height); None when the file has none."""
    if dim is None or len(dim) != 4 or dim[2] <= 0 or dim[3] <= 0:
        return None
    return float(dim[2]), float(dim[3])


def size_matches(shape: tuple[int, ...], size: tuple[float, float]) -> bool:
    """True when an image of shape (height, width) is the ImageDim size, within rounding."""
    return all(abs(got - want) <= max(2.0, SIZE_TOLERANCE * want) for got, want in zip((shape[1], shape[0]), size))


def check_inputs(stos: nornir_imageregistration.StosFile, control_path: str, mapped_path: str,
                 control_shape: tuple[int, ...], mapped_shape: tuple[int, ...]) -> None:
    """Refuse images the .stos was not computed on: control and mapped swapped, or at another downsample.

    Raises:
        SystemExit: The inputs do not fit the .stos; the message says which and what to pass instead.
    """
    swapped = ("control and mapped are swapped: the control image (the .stos's first image line, "
               f"{stos.ControlImageName}) comes first, then its mask, then the mapped image ({stos.MappedImageName}) "
               "and its mask. Pair names are <mapped>-<control>.")
    given = (os.path.basename(control_path).lower(), os.path.basename(mapped_path).lower())
    named = ((stos.ControlImageName or "").lower(), (stos.MappedImageName or "").lower())
    if given[0] != given[1] and given == named[::-1]:
        raise SystemExit(f"score_stos: {swapped}")
    want_control, want_mapped = stos_size(stos.ControlImageDim), stos_size(stos.MappedImageDim)
    if want_control is None or want_mapped is None:
        return
    if size_matches(control_shape, want_control) and size_matches(mapped_shape, want_mapped):
        return
    if size_matches(control_shape, want_mapped) and size_matches(mapped_shape, want_control):
        raise SystemExit(f"score_stos: {swapped}")
    ratio = want_control[0] / max(control_shape[1], 1)
    raise SystemExit(
        f"score_stos: the images are not the size the .stos was computed on (after STOS_IMAGE_SHRINK={SHRINK}): "
        f"control {control_shape[1]}x{control_shape[0]}, .stos {want_control[0]:.0f}x{want_control[1]:.0f}; "
        f"mapped {mapped_shape[1]}x{mapped_shape[0]}, .stos {want_mapped[0]:.0f}x{want_mapped[1]:.0f} "
        f"(stos/image width {ratio:.3f}). Use the images at the .stos's downsample, set STOS_IMAGE_SHRINK=n for "
        "images n times larger, or check the images are the mosaics the .stos was registered on.")


def score(stos_path: str, control_path: str, control_mask_path: str, mapped_path: str,
          mapped_mask_path: str) -> tuple[float, float, np.ndarray, np.ndarray]:
    """(NCC, overlap fraction of the control mask, contrasted control, contrasted warped mapped)."""
    stos = nornir_imageregistration.StosFile.Load(stos_path)
    transform = nornir_imageregistration.transforms.factory.LoadTransform(stos.Transform, pixelSpacing=1.0)
    ctrl, cmask = load(control_path), load(control_mask_path) > 0
    mapped, mmask = load(mapped_path), load(mapped_mask_path) > 0
    check_inputs(stos, control_path, mapped_path, ctrl.shape, mapped.shape)
    warped = nornir_imageregistration.assemble.TransformStos(transform, fixedImage=ctrl, warpedImage=mapped)
    warped_mask = nornir_imageregistration.assemble.TransformStos(transform, fixedImage=ctrl,
                                                                  warpedImage=mmask.astype(np.float32))
    warped = np.asarray(nornir_imageregistration.EnsureNumpyArray(warped), dtype=np.float32)
    wmask = np.asarray(nornir_imageregistration.EnsureNumpyArray(warped_mask)) > 0.5
    both = cmask & wmask & (warped > 0)
    c, w = contrast(ctrl, cmask), contrast(warped, wmask)
    ncc = float(np.corrcoef(c[both], w[both])[0, 1]) if both.sum() > 100 else float("nan")
    return ncc, float(both.sum() / max(cmask.sum(), 1)), c, w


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
