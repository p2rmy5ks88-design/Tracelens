# SPDX-License-Identifier: GPL-3.0-or-later
"""Small numeric image helpers (no SciPy dependency)."""
from __future__ import annotations

import contextlib
import io

import numpy as np
from PIL import Image

from ..imaging_formats import register as _register_formats

_register_formats()

MAX_WORK_PIXELS = 24_000_000      # images above this are decoded at reduced scale for whole-image checks
PIXEL_LIMIT = 1_000_000_000       # evidence files are trusted to be images; refuse only absurd sizes


@contextlib.contextmanager
def pil_limit():
    """Raise Pillow's decompression-bomb limit so valid 200 MP photos are not called unreadable."""
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = PIXEL_LIMIT
    try:
        yield
    finally:
        Image.MAX_IMAGE_PIXELS = old


def open_working_image(data: bytes) -> tuple[Image.Image, int]:
    """Decode for whole-image checks, using JPEG DCT scaling to stay under MAX_WORK_PIXELS.
    Returns (image, scale) where scale is the reduction factor (1 = full resolution)."""
    with pil_limit():
        im = Image.open(io.BytesIO(data))
        scale = 1
        w, h = im.size
        while (w // scale) * (h // scale) > MAX_WORK_PIXELS and scale < 8:
            scale *= 2
        if scale > 1 and im.format == "JPEG":
            im.draft(im.mode if im.mode in ("RGB", "L") else "RGB", (w // scale, h // scale))
        elif scale > 1:
            im.load()
            im = im.reduce(scale)
            return im, scale
        im.load()
        actual = max(1, round(w / im.size[0]))
        return im, actual


def to_gray_array(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("L"), dtype=np.float64)


def ssim(a: np.ndarray, b: np.ndarray, win: int = 8) -> float:
    """Mean SSIM over non-overlapping win x win blocks (images must share a shape)."""
    h, w = (min(a.shape[0], b.shape[0]) // win) * win, (min(a.shape[1], b.shape[1]) // win) * win
    if h == 0 or w == 0:
        return 0.0
    a = a[:h, :w].reshape(h // win, win, w // win, win)
    b = b[:h, :w].reshape(h // win, win, w // win, win)
    mu_a, mu_b = a.mean(axis=(1, 3)), b.mean(axis=(1, 3))
    va, vb = a.var(axis=(1, 3)), b.var(axis=(1, 3))
    cov = ((a - mu_a[:, None, :, None]) * (b - mu_b[:, None, :, None])).mean(axis=(1, 3))
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    s = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    return float(s.mean())


def side_by_side(left: Image.Image, right: Image.Image, height: int = 240) -> Image.Image:
    def fit(im):
        im = im.convert("RGB")
        return im.resize((max(1, round(im.width * height / im.height)), height))
    l, r = fit(left), fit(right)
    out = Image.new("RGB", (l.width + r.width + 12, height), (255, 255, 255))
    out.paste(l, (0, 0))
    out.paste(r, (l.width + 12, 0))
    return out
