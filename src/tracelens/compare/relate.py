# SPDX-License-Identifier: GPL-3.0-or-later
"""How do two images relate? Identity tiers, alignment, changed regions and derivative indicators."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from ..checks.imaging import open_working_image, pil_limit
from ..core.models import Finding, Status, Strength
from ..metadata.meta import Metadata
from .align import Alignment, align
from .diffmap import Region, diff_regions, heatmap_image
from .phash import dhash, hamming, phash

Tier = Literal["identical_bytes", "identical_pixels", "same_picture", "derived", "different"]
TIER_TEXT = {
    "identical_bytes": "The two files are byte-for-byte identical (same SHA-256).",
    "identical_pixels": "The pictures are pixel-for-pixel identical; only the file container or metadata differs.",
    "same_picture": "The two files show the same picture at the same framing, encoded differently.",
    "derived": "One image is a cropped, resized, rotated or mirrored version of the other.",
    "different": "The images show different pictures.",
}
SAME_HASH_DISTANCE = 10


@dataclass
class Comparison:
    a: Path
    b: Path
    tier: Tier
    alignment: Alignment | None
    regions: list[Region]
    changed_share: float
    heatmap: Path | None
    findings: list[Finding]
    hashes: dict = field(default_factory=dict)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _load(p: Path) -> Image.Image:
    with open(p, "rb") as f:
        data = f.read()
    with pil_limit():
        im, _ = open_working_image(data)
        return ImageOps.exif_transpose(im).convert("RGB")


def _warp_b_into_a(b: Image.Image, al: Alignment) -> Image.Image:
    v = ImageOps.mirror(b) if al.flipped else b
    if al.rotation:
        v = v.rotate(-al.rotation, expand=True)
    return v.resize((al.w, al.h), Image.Resampling.BILINEAR)


def _facts(meta: Metadata, im: Image.Image) -> dict:
    from ..checks.device import MAKER_GROUPS
    from ..checks.quantization import assess, lookup
    from ..checks.timestamps import parse_exif_datetime
    digest = meta.get("File:JPEGDigest")
    desc = lookup(str(digest)) if digest else None
    sw_q = bool(desc) and assess(desc, str(meta.get("IFD0:Make", default="") or "x"))[1].endswith("not a camera")
    return {"pixels": im.width * im.height, "size": f"{im.width}x{im.height}",
            "quality": meta.get("File:JPEGQualityEstimate"), "software_tables": sw_q,
            "maker_notes": any(meta.has_group(g) for g in MAKER_GROUPS),
            "gps": meta.get("Composite:GPSLatitude") is not None,
            "modified": parse_exif_datetime(meta.get("IFD0:ModifyDate"))}


def _derivative_points(x: dict, y: dict) -> list[str]:
    """Reasons why y looks derived from x."""
    out = []
    if y["pixels"] < x["pixels"] * 0.98:
        out.append(f"smaller ({y['size']} vs {x['size']})")
    if x["quality"] and y["quality"] and y["quality"] < x["quality"] - 2:
        out.append(f"lower JPEG quality ({y['quality']} vs {x['quality']})")
    if y["software_tables"] and not x["software_tables"]:
        out.append("software compression tables")
    if x["maker_notes"] and not y["maker_notes"]:
        out.append("maker notes removed")
    if x["gps"] and not y["gps"]:
        out.append("GPS removed")
    if x["modified"] and y["modified"] and y["modified"].replace(tzinfo=None) > x["modified"].replace(tzinfo=None):
        out.append("later modify date")
    return out


def compare_images(a: Path, b: Path, exiftool, workdir: Path) -> Comparison:
    a, b = Path(a), Path(b)
    sa, sb = _sha(a), _sha(b)
    hashes = {"a_sha256": sa, "b_sha256": sb}
    if sa == sb:
        f = Finding("compare", "Files are identical", Status.CONSISTENT, Strength.STRONG, TIER_TEXT["identical_bytes"])
        return Comparison(a, b, "identical_bytes", None, [], 0.0, None, [f], hashes)
    ia, ib = _load(a), _load(b)
    if ia.size == ib.size and np.array_equal(np.asarray(ia), np.asarray(ib)):
        f = Finding("compare", "Identical pictures", Status.CONSISTENT, Strength.STRONG, TIER_TEXT["identical_pixels"])
        return Comparison(a, b, "identical_pixels", None, [], 0.0, None, [f], hashes)
    hashes.update(dhash_distance=hamming(dhash(ia), dhash(ib)), phash_distance=hamming(phash(ia), phash(ib)))
    al = align(ia, ib)
    if al is None:
        f = Finding("compare", "Different pictures", Status.NOTE, Strength.WEAK, TIER_TEXT["different"],
                    "No alignment between the images was found (crop, scale, 90-degree rotation and mirroring "
                    "were tried).", dict(hashes))
        return Comparison(a, b, "different", None, [], 0.0, None, [f], hashes)
    full = (al.rotation == 0 and not al.flipped and al.x <= ia.width * 0.02 and al.y <= ia.height * 0.02
            and al.w >= ia.width * 0.96 and al.h >= ia.height * 0.96)
    tier: Tier = "same_picture" if full else "derived"
    region_a = ia.crop((al.x, al.y, al.x + al.w, al.y + al.h))
    d, regions = diff_regions(region_a, _warp_b_into_a(ib, al))
    share = round(sum(r.share for r in regions), 4)
    heat = Path(workdir) / "derived" / f"{sa[:12]}_{sb[:12]}_diff.png"
    heat.parent.mkdir(parents=True, exist_ok=True)
    heatmap_image(d, regions).save(heat)
    ma, mb = Metadata(exiftool.read(a)), Metadata(exiftool.read(b))
    fa, fb = _facts(ma, ia), _facts(mb, ib)
    b_pts, a_pts = _derivative_points(fa, fb), _derivative_points(fb, fa)
    ops = []
    if not full and (al.w < ia.width * 0.96 or al.h < ia.height * 0.96):
        ops.append("cropped")
    if abs(al.scale - 1) > 0.03:
        ops.append("resized")
    if al.rotation:
        ops.append(f"rotated {al.rotation}°")
    if al.flipped:
        ops.append("mirrored")
    if fa["quality"] != fb["quality"] or tier != "identical_pixels":
        ops.append("re-encoded")
    change = (f" with {len(regions)} region{'s' if len(regions) != 1 else ''} changed ({share:.0%} of the picture)"
              if regions else "")
    if "cropped" in ops or len(b_pts) > len(a_pts):
        # B holds only part of A's picture, or B carries more signs of being derived
        pts = b_pts
        summary = f"B appears to be a {', '.join(ops) or 're-encoded'} copy of A{change}."
    elif len(a_pts) > len(b_pts):
        pts = a_pts
        geo = [o for o in ops if o not in ("re-encoded",)]
        summary = (f"A appears to be a re-encoded copy of B{change}." if not geo else
                   f"The images show the same picture ({', '.join(geo)}){change}; which file is the copy could not "
                   "be determined because the signs point in different directions.")
    else:
        pts = b_pts + a_pts
        summary = (f"The images show the same picture{change}; which file is the copy could not be determined "
                   "(neither file carries more signs of being derived).")
    ev = {"alignment": f"x={al.x} y={al.y} w={al.w} h={al.h} scale={al.scale:.3f} rotation={al.rotation} "
                       f"mirrored={al.flipped} confidence={al.confidence}",
          "reasons": ", ".join(pts) or "none", **hashes}
    findings = [Finding("compare", "How the images relate", Status.NOTE,
                        Strength.MODERATE if tier == "derived" or regions else Strength.WEAK, summary,
                        TIER_TEXT[tier] + " Which file is the copy is inferred from resolution, compression, "
                        "metadata and dates; treat it as an indication.", ev)]
    if regions:
        findings.insert(0, Finding("compare", "Changed regions between the images", Status.SUSPICIOUS,
                                   Strength.MODERATE,
                                   f"{len(regions)} region{'s' if len(regions) != 1 else ''} changed between the "
                                   f"images, covering {share:.1%} of the picture.",
                                   "After aligning the images, these areas differ more than re-compression explains. "
                                   "They may be edits, or differences such as text overlays added by an app.",
                                   {"regions": [f"x={r.x} y={r.y} w={r.w} h={r.h} ({r.share:.1%})" for r in regions],
                                    "figure": str(heat)}))
    return Comparison(a, b, tier, al, regions, share, heat, findings, hashes)
