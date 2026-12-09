# SPDX-License-Identifier: GPL-3.0-or-later
"""Error Level Analysis — a visual aid, never a verdict."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

from ..core.models import Finding, Status, Strength
from .base import register, no_data

ELA_QUALITY = 90
CAUTION = ("ELA highlights areas with different compression history. It is a visual aid for the "
           "examiner and is not proof of editing.")


@register
class ElaCheck:
    id = "ela"
    title = "Error level analysis"
    applies_to = {"jpeg"}

    def run(self, ctx):
        im = ctx.image()
        if im is None:
            return [no_data(self, "The image could not be decoded.", "Image unreadable")]
        rgb = im if im.mode == "RGB" else im.convert("RGB")
        diff = np.empty((rgb.height, rgb.width), dtype=np.uint8)
        band = 512  # a multiple of 16, so each band keeps the JPEG 8x8/16x16 block grid of the whole image
        for y in range(0, rgb.height, band):
            box = (0, y, rgb.width, min(rgb.height, y + band))
            piece = rgb.crop(box)
            buf = io.BytesIO()
            piece.save(buf, "JPEG", quality=ELA_QUALITY)
            buf.seek(0)
            again = Image.open(buf).convert("RGB")
            a = np.asarray(piece, dtype=np.int16)
            b = np.asarray(again, dtype=np.int16)
            diff[y:box[3]] = np.abs(a - b).max(axis=2).astype(np.uint8)
        p99 = float(np.percentile(diff[::4, ::4], 99)) or 1.0
        lut = np.clip(np.arange(256) * (255.0 / p99), 0, 255).astype(np.uint8)
        scaled = lut[diff]  # lookup table: no full-size float copies
        fig = ctx.derived_path("ela.png")
        Image.fromarray(scaled, "L").save(fig)
        scale_note = (f" Computed at 1/{ctx.image_scale} resolution because the image is very large."
                      if ctx.image_scale > 1 else "")
        return [Finding(self.id, "Error level analysis image generated", Status.NOTE, Strength.WEAK,
                        CAUTION + scale_note,
                        f"The image was re-saved at quality {ELA_QUALITY} and the difference amplified so "
                        "that the 99th percentile is white. Uniform texture should look uniform; "
                        "edges and fine detail are naturally brighter.",
                        {"figure": str(fig), "quality": ELA_QUALITY, "p99": p99, "scale": ctx.image_scale})]
