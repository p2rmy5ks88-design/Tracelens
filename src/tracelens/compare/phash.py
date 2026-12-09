# SPDX-License-Identifier: GPL-3.0-or-later
"""64-bit perceptual hashes (dHash, pHash) and Hamming distance."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

_N = 32
_D = np.array([[np.cos(np.pi * (2 * i + 1) * k / (2 * _N)) for i in range(_N)] for k in range(_N)])


def _bits_to_int(bits: np.ndarray) -> int:
    v = 0
    for b in bits.ravel():
        v = (v << 1) | int(bool(b))
    return v


def dhash(im: Image.Image) -> int:
    g = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.LANCZOS), dtype=np.float64)
    return _bits_to_int(g[:, 1:] > g[:, :-1])


def phash(im: Image.Image) -> int:
    g = np.asarray(im.convert("L").resize((_N, _N), Image.Resampling.LANCZOS), dtype=np.float64)
    c = _D @ g @ _D.T
    low = c[:8, :8].ravel()[1:]  # 63 coefficients without DC
    bits = np.concatenate([[False], low > np.median(low)])
    return _bits_to_int(bits)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def image_hashes(path: Path) -> tuple[int, int]:
    from ..checks.imaging import open_working_image, pil_limit
    with open(path, "rb") as f:
        data = f.read()
    with pil_limit():
        im, _ = open_working_image(data)
        im = ImageOps.exif_transpose(im)
        return dhash(im), phash(im)
