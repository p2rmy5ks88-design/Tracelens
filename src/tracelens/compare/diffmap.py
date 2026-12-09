# SPDX-License-Identifier: GPL-3.0-or-later
"""Difference map between two aligned images of the same size, and the regions that changed."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

BLUR = 2.0
THRESHOLD = 30      # per-pixel max-channel difference after blurring
BLOCK = 8           # region detection works on 8x8 blocks
MIN_SHARE = 0.0005  # ignore specks smaller than 0.05 % of the picture


@dataclass
class Region:
    x: int
    y: int
    w: int
    h: int
    share: float


def diff_array(a: Image.Image, b: Image.Image) -> np.ndarray:
    """Blurred per-pixel max channel difference, uint8, shape (H, W)."""
    a_arr = np.asarray(a.convert("RGB"), dtype=np.int16)
    b_arr = np.asarray(b.convert("RGB").resize(a.size, Image.Resampling.BILINEAR), dtype=np.int16)
    d = np.abs(a_arr - b_arr).max(axis=2).astype(np.uint8)
    return np.asarray(Image.fromarray(d).filter(ImageFilter.GaussianBlur(BLUR)))


def diff_regions(a: Image.Image, b_aligned: Image.Image) -> tuple[np.ndarray, list[Region]]:
    d = diff_array(a, b_aligned)
    H, W = d.shape
    gh, gw = H // BLOCK, W // BLOCK
    if gh == 0 or gw == 0:
        return d, []
    blocks = d[:gh * BLOCK, :gw * BLOCK].reshape(gh, BLOCK, gw, BLOCK).mean(axis=(1, 3)) > THRESHOLD
    seen = np.zeros_like(blocks, dtype=bool)
    regions = []
    for sy, sx in zip(*np.nonzero(blocks)):
        if seen[sy, sx]:
            continue
        q = deque([(sy, sx)])
        seen[sy, sx] = True
        ys, xs = [], []
        while q:
            y, x = q.popleft()
            ys.append(y)
            xs.append(x)
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < gh and 0 <= nx < gw and blocks[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((ny, nx))
        share = len(ys) / (gh * gw)
        if share >= MIN_SHARE:
            regions.append(Region(min(xs) * BLOCK, min(ys) * BLOCK, (max(xs) - min(xs) + 1) * BLOCK,
                                  (max(ys) - min(ys) + 1) * BLOCK, round(share, 4)))
    regions.sort(key=lambda r: -r.share)
    return d, regions


def heatmap_image(d: np.ndarray, regions: list[Region]) -> Image.Image:
    from PIL import ImageDraw
    p99 = float(np.percentile(d[::4, ::4], 99.5)) or 1.0
    lut = np.clip(np.arange(256) * (255.0 / max(p99, THRESHOLD)), 0, 255).astype(np.uint8)
    v = lut[d]
    rgb = np.stack([v, (v * 0.35).astype(np.uint8), (255 - v) // 3], axis=2)
    im = Image.fromarray(rgb, "RGB")
    dr = ImageDraw.Draw(im)
    for r in regions:
        dr.rectangle([r.x, r.y, r.x + r.w, r.y + r.h], outline=(255, 255, 0), width=max(2, im.width // 400))
    return im
