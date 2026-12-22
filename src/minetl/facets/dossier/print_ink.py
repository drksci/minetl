"""Ink mask of a scanned line drawing at native resolution: faint thin lines kept at their true width.

1. Paper tone and mottle divided out (background = grey closing at two scales).
2. Grain smoothed; each pixel compared with the local peak darkness (half-maximum rule), so a faint line and a strong
   line both come out at the width they were drawn, instead of the strong one bleeding into its halo.
3. Hysteresis on the peak: a stroke must somewhere be properly dark; isolated mottle is dropped.
4. Thresholded on an upsampled map, so edges are sub-pixel smooth; specks removed, pinholes filled.
"""

# numpy, scipy and scikit-image ship partial types
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage
from skimage import morphology

ndi: Any = ndimage  # its stubs do not type what these calls return


def ink_mask(
    g: NDArray[np.float32], up: float = 1.5, lo: float = 0.09, hi: float = 0.20, half: float = 0.5, speck: int = 40,
    klo: float = 3.0, khi: float = 5.5,
) -> NDArray[Any]:  # fmt: skip
    """The ink of grey levels `g` (0..1), upsampled by `up`."""
    height, width = g.shape
    k = 4
    small = g[::k, ::k]
    bg = ndi.gaussian_filter(ndi.grey_closing(small, size=(9, 9)), 2)  # ~36 px: line-free paper tone
    bg = np.asarray(Image.fromarray(bg).resize((width, height), Image.Resampling.BILINEAR))
    dark = 1 - np.clip(g / np.maximum(bg, 0.05), 0, 1)
    dark = ndi.gaussian_filter(dark, 1.0)
    noise = float(np.median(dark)) + 1e-3  # the grain floor of this scan
    lo, hi = max(lo, klo * noise), max(hi, khi * noise)
    if up != 1:
        size = (round(width * up), round(height * up))
        dark = np.asarray(Image.fromarray(dark).resize(size, Image.Resampling.BICUBIC))
    r = max(3, round(4 * up))
    peak = ndi.maximum_filter(dark, size=2 * r + 1)
    cand = (dark >= half * peak) & (dark >= lo)
    lab, n = ndi.label(cand, structure=np.ones((3, 3)))
    if n:
        mx = ndi.maximum(dark, lab, index=np.arange(1, n + 1))
        area = ndi.sum(cand, lab, index=np.arange(1, n + 1))
        keep = (np.asarray(mx) >= hi) & (np.asarray(area) >= speck * up * up)
        cand = np.concatenate(([False], keep))[lab]
    cand = ndi.binary_closing(cand, structure=np.ones((3, 3), bool)) | cand
    return morphology.remove_small_holes(cand, max_size=int(12 * up * up))
