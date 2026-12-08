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
        rgb = im.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=ELA_QUALITY)
        buf.seek(0)
        diff = np.abs(np.asarray(rgb, dtype=np.int16) - np.asarray(Image.open(buf).convert("RGB"),
                                                                     dtype=np.int16)).max(axis=2)
        p99 = float(np.percentile(diff, 99)) or 1.0
        scaled = np.clip(diff * (255.0 / p99), 0, 255).astype(np.uint8)
        fig = ctx.derived_path("ela.png")
        Image.fromarray(scaled, "L").save(fig)
        return [Finding(self.id, "Error level analysis image generated", Status.NOTE, Strength.WEAK,
                        CAUTION,
                        f"The image was re-saved at quality {ELA_QUALITY} and the difference amplified so "
                        "that the 99th percentile is white. Uniform texture should look uniform; "
                        "edges and fine detail are naturally brighter.",
                        {"figure": str(fig), "quality": ELA_QUALITY, "p99": p99})]
