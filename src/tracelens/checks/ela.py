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
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=ELA_QUALITY)
        buf.seek(0)
        from .imaging import pil_limit
        with pil_limit():
            again = Image.open(buf)
            again.load()
        diff = np.empty((rgb.height, rgb.width), dtype=np.uint8)
        band = 512  # compare in horizontal bands to bound memory
        for y in range(0, rgb.height, band):
            box = (0, y, rgb.width, min(rgb.height, y + band))
            a = np.asarray(rgb.crop(box), dtype=np.int16)
            b = np.asarray(again.crop(box), dtype=np.int16)
            diff[y:box[3]] = np.abs(a - b).max(axis=2).astype(np.uint8)
        del again
        p99 = float(np.percentile(diff[::4, ::4], 99)) or 1.0
        scaled = np.clip(diff * (255.0 / p99), 0, 255).astype(np.uint8)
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
