# SPDX-License-Identifier: GPL-3.0-or-later
"""Metadata completeness: camera files missing tags their makers always write."""
from ..core.models import Finding, Status, Strength
from .base import register

CAMERA_MAKES = ("apple", "samsung", "google", "canon", "nikon", "sony", "fujifilm", "olympus",
                "om digital", "panasonic", "huawei", "xiaomi", "oneplus", "leica", "pentax", "ricoh")
EXPECTED = ("ExifIFD:ExposureTime", "ExifIFD:FNumber", "ExifIFD:ISO", "ExifIFD:FocalLength",
            "ExifIFD:DateTimeOriginal")


@register
class StrippingCheck:
    id = "stripping"
    title = "Metadata completeness"
    applies_to = None

    def run(self, ctx):
        m = ctx.meta
        make = str(m.get("IFD0:Make", default="")).lower()
        has_exif = any(k.startswith(("IFD0:", "ExifIFD:")) for k in m.raw)
        if not has_exif:
            if ctx.item.detected_type in ("jpeg", "heic", "tiff"):
                return [Finding(self.id, "No camera metadata", Status.NOTE, Strength.WEAK,
                                "No camera metadata — typical of screenshots, social media or messaging apps.",
                                "Platforms such as Facebook, WhatsApp and Instagram remove EXIF when files "
                                "are shared. Absence is not evidence of editing on its own.")]
            return [Finding(self.id, "No EXIF metadata", Status.NO_DATA, Strength.WEAK,
                            "The file has no EXIF metadata.")]
        if make.startswith(CAMERA_MAKES):
            missing = [k for k in EXPECTED if m.get(k) is None]
            if len(missing) >= 2:
                return [Finding(self.id, "Camera metadata incomplete", Status.NOTE, Strength.MODERATE,
                                f"The file claims a {m.get('IFD0:Make')} camera but lacks "
                                f"{len(missing)} tags that camera always writes.",
                                "Missing exposure data suggests the metadata was partly rewritten or "
                                "copied from another file.", {"missing": missing})]
        if make.startswith(CAMERA_MAKES):
            return [Finding(self.id, "Metadata appears complete", Status.CONSISTENT, Strength.WEAK,
                            "The exposure tags this camera always writes are present.")]
        return [Finding(self.id, "Completeness not assessed", Status.NO_DATA, Strength.WEAK,
                        "No known camera make is claimed, so there is no expected set of tags to compare with.")]
