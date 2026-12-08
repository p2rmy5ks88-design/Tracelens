# SPDX-License-Identifier: GPL-3.0-or-later
"""Small numeric image helpers (no SciPy dependency)."""
from __future__ import annotations

import numpy as np
from PIL import Image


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
