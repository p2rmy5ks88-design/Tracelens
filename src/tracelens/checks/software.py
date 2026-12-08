# SPDX-License-Identifier: GPL-3.0-or-later
"""Editing-software traces."""
from __future__ import annotations

import re

from ..core.models import Finding, Status, Strength
from .base import register

EDITOR_PATTERNS = [
    "Adobe Photoshop", "Photoshop", "Lightroom", "Adobe Camera Raw", "GIMP", "Affinity", "Pixelmator",
    "Snapseed", "PicsArt", "Facetune", "Paint.NET", "Capture One", "Luminar", "Canva", "Photopea",
    "ACDSee", "darktable", "RawTherapee", "Krita", "Windows Photo Editor", "Picasa", "Adobe",
    "Corel", "PaintShop", "Fotor", "Meitu", "VSCO", "Photoscape", "Inkscape", "ImageMagick",
    "Microsoft Photos", "Photos 1.0", "Topaz", "Remini", "Lensa", "Polarr", "Prisma",
]
_RX = re.compile("|".join(re.escape(p) for p in EDITOR_PATTERNS), re.I)
FIELDS = ("IFD0:Software", "XMP-xmp:CreatorTool", "XMP-tiff:Software", "IPTC:OriginatingProgram",
          "XMP-photoshop:History", "ExifIFD:Software")


def editor_name(text: str) -> str | None:
    m = _RX.search(text or "")
    return m.group(0) if m else None


@register
class SoftwareCheck:
    id = "software"
    title = "Editing software traces"
    applies_to = None

    def run(self, ctx):
        m = ctx.meta
        hits = []
        for k, v in m.raw.items():
            if k in FIELDS or ("History" in k and k.startswith("XMP")):
                vals = v if isinstance(v, list) else [v]
                for x in vals:
                    if isinstance(x, str) and editor_name(x):
                        hits.append({"tag": k, "value": x})
        if hits:
            name = hits[0]["value"]
            return [Finding(self.id, f"Saved by editing software: {name}", Status.SUSPICIOUS,
                            Strength.STRONG, f"The file records that it was saved by {name}.",
                            "Cameras and phones record their own firmware here. An editor's name means "
                            "the file passed through that program — it may have been only cropped, "
                            "rotated or exported, so the other checks show what changed.",
                            {"hits": hits})]
        if m.has_group("Photoshop"):
            return [Finding(self.id, "Photoshop data block present", Status.SUSPICIOUS, Strength.MODERATE,
                            "The file contains an Adobe Photoshop resource block, but no software name.",
                            "Photoshop resource blocks are written by Adobe software; cameras do not "
                            "normally write them.")]
        return [Finding(self.id, "No editing software traces", Status.CONSISTENT, Strength.WEAK,
                        "No editing-software names or edit history were found in the metadata.",
                        "Absence is weak evidence: metadata can be removed or rewritten.")]
