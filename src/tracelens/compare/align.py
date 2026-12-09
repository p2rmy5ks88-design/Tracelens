# SPDX-License-Identifier: GPL-3.0-or-later
"""Find where image B sits inside image A: 90-degree rotations, mirror, scale and crop.

Method: grayscale, coarse search on A downscaled to <= 512 px over 8 orientations of B and a geometric series of
scales, using FFT normalised cross-correlation (template matching); then refine the best candidate on A at
<= 1024 px with +-3 % scale steps. No arbitrary-angle rotation or perspective.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter, ImageOps

COARSE, FINE = 512, 1024
MIN_CONFIDENCE = 0.5
SCALE_STEPS = 32
COARSE_BLUR = 1.5
ROBUST_MIN = 0.6
EARLY_STOP = 0.85  # median block correlation needed for the same-framing fast path


@dataclass
class Alignment:
    rotation: int      # B == A.rotate(rotation, expand=True) (counter-clockwise degrees), before mirroring
    flipped: bool      # B was mirrored horizontally
    scale: float       # A pixels per B pixel
    x: int
    y: int
    w: int
    h: int
    confidence: float


def _gray(im: Image.Image, side: int, blur: float = 0) -> tuple[np.ndarray, float]:
    f = min(1.0, side / max(im.size))
    g = im.convert("L")
    if f < 1:
        g = g.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.Resampling.BOX)
    if blur:
        g = g.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(g, dtype=np.float64), f


def _ncc(img: np.ndarray, tpl: np.ndarray) -> tuple[float, int, int]:
    H, W = img.shape
    h, w = tpl.shape
    if h > H or w > W or h < 8 or w < 8:
        return -1.0, 0, 0
    t = tpl - tpl.mean()
    tn = np.sqrt((t * t).sum())
    if tn == 0:
        return -1.0, 0, 0
    F = np.fft.rfft2(img)
    T = np.fft.rfft2(t, s=img.shape)
    corr = np.fft.irfft2(F * np.conj(T), s=img.shape)[:H - h + 1, :W - w + 1]
    ii = np.pad(img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    ii2 = np.pad(img * img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    s1 = ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w]
    s2 = ii2[h:, w:] - ii2[:-h, w:] - ii2[h:, :-w] + ii2[:-h, :-w]
    var = np.maximum(s2 - s1 * s1 / (h * w), 1e-6)
    ncc = corr / (np.sqrt(var) * tn)
    k = int(np.argmax(ncc))
    y, x = divmod(k, ncc.shape[1])
    return float(ncc[y, x]), x, y


def _variants(b: Image.Image):
    for flipped in (False, True):
        base = ImageOps.mirror(b) if flipped else b
        for rot in (0, 90, 180, 270):
            # undo B = mirror?(A.rotate(rot)) : first un-mirror, then rotate back
            yield rot, flipped, base.rotate(-rot, expand=True) if rot else base


def _search(a_arr: np.ndarray, b_im: Image.Image, scales, blur: float = 0) -> tuple[float, float, int, int, int, int]:
    best = (-1.0, 0.0, 0, 0, 0, 0)
    for s in scales:
        w, h = max(1, round(b_im.width * s)), max(1, round(b_im.height * s))
        if w > a_arr.shape[1] or h > a_arr.shape[0] or w < 8 or h < 8:
            continue
        tim = (b_im if b_im.mode == "L" else b_im.convert("L")).resize((w, h), Image.Resampling.BOX)
        if blur:
            tim = tim.filter(ImageFilter.GaussianBlur(blur))
        t = np.asarray(tim, dtype=np.float64)
        c, x, y = _ncc(a_arr, t)
        if c > best[0]:
            best = (c, s, x, y, w, h)
    return best


def _block_median_ncc(x: np.ndarray, y: np.ndarray, grid: int = 6) -> float:
    """Median of per-block correlations: robust to a local edit that dominates a global correlation."""
    H, W = x.shape
    vals = []
    for i in range(grid):
        for j in range(grid):
            sl = (slice(i * H // grid, (i + 1) * H // grid), slice(j * W // grid, (j + 1) * W // grid))
            p, q = x[sl] - x[sl].mean(), y[sl] - y[sl].mean()
            d = np.sqrt((p * p).sum() * (q * q).sum())
            if d > 0:
                vals.append((p * q).sum() / d)
    return float(np.median(vals)) if vals else -1.0


def _same_framing(a: Image.Image, b: Image.Image) -> Alignment | None:
    """Fast path: B shows the whole of A (any 90-degree rotation / mirror), possibly with local edits."""
    a_g, _ = _gray(a, FINE // 2)
    best = None
    for rot, flipped, bv in _variants(b):
        if abs(bv.width / bv.height - a.width / a.height) > 0.02 * a.width / a.height:
            continue
        b_g = np.asarray(bv.convert("L").resize((a_g.shape[1], a_g.shape[0]), Image.Resampling.BOX),
                         dtype=np.float64)
        c = _block_median_ncc(a_g, b_g)
        if best is None or c > best[0]:
            best = (c, rot, flipped, bv)
    if best is None or best[0] < ROBUST_MIN:
        return None
    c, rot, flipped, bv = best
    # Verify there is no shift: the centre 90 % of B must sit exactly in the centre of A. A burst neighbour or a
    # slightly re-framed shot also correlates well block by block, but its best position is off-centre.
    b_g = np.asarray(bv.convert("L").resize((a_g.shape[1], a_g.shape[0]), Image.Resampling.BOX), dtype=np.float64)
    H, W = b_g.shape
    my, mx = round(H * 0.05), round(W * 0.05)
    _, x, y = _ncc(a_g, b_g[my:H - my, mx:W - mx])
    if abs(x - mx) > 1 or abs(y - my) > 1:
        return None
    return Alignment(rot, flipped, a.width / bv.width, 0, 0, a.width, a.height, round(c, 3))


def align(a: Image.Image, b: Image.Image) -> Alignment | None:
    quick = _same_framing(a, b)
    if quick is not None:
        return quick
    bw0, bh0 = b.size
    b = b.convert("L")                       # convert and shrink B once; searches only need <= 2x FINE pixels
    if max(b.size) > 2 * FINE:
        f = 2 * FINE / max(b.size)
        b = b.resize((max(1, round(b.width * f)), max(1, round(b.height * f))), Image.Resampling.BOX)
    a_c, fa = _gray(a, COARSE, COARSE_BLUR)
    best = None
    for rot, flipped, bv in _variants(b):   # upright, unmirrored first
        smax = min(a_c.shape[1] / bv.width, a_c.shape[0] / bv.height)
        scales = smax * np.geomspace(0.2, 1.0, SCALE_STEPS)
        c, s, x, y, w, h = _search(a_c, bv, scales, COARSE_BLUR)
        if best is None or c > best[0]:
            best = (c, s, rot, flipped, bv)
        if best[0] >= EARLY_STOP:   # a clear match: the other orientations cannot beat it meaningfully
            break
    if best is None or best[0] < MIN_CONFIDENCE * 0.8:
        return None
    _, s_coarse, rot, flipped, bv = best
    a_f, ff = _gray(a, FINE)
    s0 = s_coarse * ff / fa
    _, s1, *_ = _search(a_f, bv, s0 * np.linspace(0.93, 1.07, 15), 1.0)
    c, s, x, y, w, h = _search(a_f, bv, s1 * np.linspace(0.99, 1.01, 9))
    if c < MIN_CONFIDENCE:
        return None
    k = 1 / ff
    b_orig_w = bw0 if rot in (0, 180) else bh0
    return Alignment(rot, flipped, (w * k) / b_orig_w, round(x * k), round(y * k), round(w * k), round(h * k),
                     round(c, 3))
