# SPDX-License-Identifier: GPL-3.0-or-later
"""Double JPEG compression detection (DCT histogram periodicity).

Method: the decoded luminance is re-transformed with an 8x8 DCT on the JPEG grid and divided by the
file's own luminance quantisation table. For a single-compressed image the histogram of each
low-frequency coefficient decays smoothly. If the image was compressed before with a coarser table
(lower quality), the histogram shows periodic dips. The score is the mean normalised "dip mass".

Calibration on textured test scenes (q1 -> q2): single-compressed 0.02-0.07; double (60->90, 70->95,
75->90, 50->85, 80->92) 0.40-0.66. DOUBLE_JPEG_THRESHOLD = 0.15. Limitation: re-saving at a LOWER
quality than before (e.g. 92 -> 75) is not detectable with this method; images with little texture
(screenshots, graphics) are reported as not assessable.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from ..core.models import Finding, Status, Strength
from .base import register, no_data

DOUBLE_JPEG_THRESHOLD = 0.15
CROP = 2048
POSITIONS = [(0, 1), (1, 0), (1, 1), (0, 2), (2, 0), (1, 2), (2, 1), (2, 2), (0, 3), (3, 0)]
_D = np.array([[(np.sqrt(1 / 8) if k == 0 else np.sqrt(2 / 8)) * np.cos(np.pi * (2 * i + 1) * k / 16)
                for i in range(8)] for k in range(8)])


def _coefficients(im: Image.Image) -> tuple[np.ndarray, np.ndarray] | None:
    q = getattr(im, "quantization", None)
    if not q:
        return None
    qt = np.array(q[0], dtype=float).reshape(8, 8)  # Pillow gives natural (row-major) order
    w, h = im.size
    x0 = ((w - CROP) // 2) // 8 * 8 if w > CROP else 0
    y0 = ((h - CROP) // 2) // 8 * 8 if h > CROP else 0
    crop = im.crop((x0, y0, min(w, x0 + CROP), min(h, y0 + CROP)))
    y = (np.asarray(crop if crop.mode == "L" else crop.convert("YCbCr").getchannel(0), dtype=np.float32)
         .astype(float) - 128)
    h, w = (y.shape[0] // 8) * 8, (y.shape[1] // 8) * 8
    if h < 64 or w < 64:
        return None
    b = y[:h, :w].reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3)
    return _D @ b @ _D.T, qt


def double_compression_score(im: Image.Image) -> float | None:
    """Mean dip mass of low-frequency DCT histograms; None if the image cannot be assessed."""
    r = _coefficients(im)
    if r is None:
        return None
    c, qt = r
    vals = []
    for (u, v) in POSITIONS:
        x = np.abs(np.round(c[..., u, v] / qt[u, v])).astype(np.int64).ravel()
        hist = np.bincount(x, minlength=24)[:24].astype(float)
        hh = hist[1:22]
        if hh.sum() < 500 or hh[0] < 100:
            continue
        nb = (hh[:-2] + hh[2:]) / 2
        vals.append(float(np.clip(nb - hh[1:-1], 0, None).sum() / hh.sum()))
    return float(np.mean(vals)) if len(vals) >= 3 else None


@register
class DoubleJpegCheck:
    id = "double_jpeg"
    title = "Double JPEG compression"
    applies_to = {"jpeg"}

    def run(self, ctx):
        im = None
        try:
            import io
            from .imaging import pil_limit
            with pil_limit():
                im = Image.open(io.BytesIO(ctx.data()))
                if im.mode in ("RGB", "YCbCr", "CMYK", "L"):
                    im.draft("L", im.size)  # decode luminance only, at full resolution
                im.load()
        except Exception:
            return [no_data(self, "The image could not be decoded.", "Image unreadable")]
        score = double_compression_score(im)
        if score is None:
            return [no_data(self, "The image has too little texture to assess double compression.",
                            "Not assessable")]
        ev = {"score": round(score, 3), "threshold": DOUBLE_JPEG_THRESHOLD}
        expl = ("When a JPEG is opened and saved again, the earlier compression leaves a periodic "
                "pattern in the image's frequency statistics. Cameras compress once. Re-saving at a "
                "lower quality than before cannot be detected this way.")
        if score > DOUBLE_JPEG_THRESHOLD:
            return [Finding(self.id, "Signs of double JPEG compression", Status.SUSPICIOUS, Strength.MODERATE,
                            f"The image appears to have been JPEG-compressed at least twice (score {score:.2f}).",
                            expl, ev)]
        return [Finding(self.id, "No sign of double compression", Status.CONSISTENT, Strength.WEAK,
                        f"No double-compression pattern found (score {score:.2f}).", expl, ev)]
