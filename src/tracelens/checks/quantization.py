# SPDX-License-Identifier: GPL-3.0-or-later
"""JPEG quantisation-table fingerprint (database derived from ExifTool's JPEGDigest)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from ..core.models import Finding, Status, Strength
from .base import register
from .software import EDITOR_PATTERNS

SOFTWARE_SOURCES = EDITOR_PATTERNS + [
    "Independent JPEG Group", "Nikon Capture", "StereoPhoto Maker", "FixFoto", "Aperture",
    "Digital Photo Professional", "ZoomBrowser", "PHOTO Laboratory", "Image Data Suite",
    "FinePixViewer", "Paint Shop", "ACD Systems", "QuickTime"]
_SW = re.compile("|".join(re.escape(p) for p in SOFTWARE_SOURCES), re.I)


@lru_cache(maxsize=1)
def qtable_db() -> dict[str, str]:
    p = Path(__file__).with_name("data") / "qtables.json"
    return json.loads(p.read_text(encoding="utf-8"))


def lookup(digest: str) -> str | None:
    db = qtable_db()
    if digest in db:
        return db[digest]
    for k, v in db.items():
        if k.split(":", 1)[0] == digest:
            return v
    return None


@register
class QuantizationCheck:
    id = "quantization"
    title = "Compression fingerprint"
    applies_to = {"jpeg"}

    def run(self, ctx):
        m = ctx.meta
        digest = m.get("File:JPEGDigest", "*:JPEGDigest")
        q = m.get("File:JPEGQualityEstimate", "*:JPEGQualityEstimate")
        make = str(m.get("IFD0:Make", default="") or "")
        desc = lookup(str(digest)) if digest else None
        ev = {"digest": digest, "quality": q, "match": desc, "make": make or None}
        qtxt = f" Estimated quality {q}." if q is not None else ""
        if not desc:
            return [Finding(self.id, "Compression fingerprint not in database", Status.NOTE, Strength.WEAK,
                            "The JPEG quantisation tables do not match any known camera or program." + qtxt,
                            "Many modern cameras and phones use adaptive tables that are not in the "
                            "database; an unknown fingerprint is not suspicious on its own.", ev)]
        vendor = desc.split(",")[0]
        if make and vendor.lower().startswith(make.lower().split()[0]) and not _SW.search(desc):
            return [Finding(self.id, f"Compression matches {vendor}", Status.CONSISTENT, Strength.MODERATE,
                            f"The quantisation tables match {desc}, consistent with the claimed camera.{qtxt}",
                            evidence=ev)]
        if make and "QuickTime" in desc and make.lower().startswith("apple"):
            return [Finding(self.id, "Compression matches an Apple encoder", Status.NOTE, Strength.WEAK,
                            f"The tables match {desc}. Apple devices and Apple software share encoders, "
                            f"so this neither confirms nor contradicts capture on the device.{qtxt}",
                            evidence=ev)]
        if make:
            return [Finding(self.id, f"Compression tables match {vendor}, not a camera", Status.SUSPICIOUS,
                            Strength.MODERATE,
                            f"The file claims a {make} camera, but its compression tables match {desc}.{qtxt}",
                            "Each camera model compresses with its own tables. Tables from a software "
                            "library mean the image was re-encoded after capture.", ev)]
        return [Finding(self.id, f"Compression tables match {vendor}", Status.NOTE, Strength.WEAK,
                        f"The compression tables match {desc}.{qtxt}",
                        "No camera is claimed in the metadata, so there is nothing to contradict.", ev)]
