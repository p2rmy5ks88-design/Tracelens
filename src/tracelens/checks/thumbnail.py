# SPDX-License-Identifier: GPL-3.0-or-later
"""Embedded thumbnail vs main image."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ..core.models import Finding, Status, Strength
from .base import register, no_data
from .imaging import side_by_side, ssim

MATCH, PARTIAL = 0.80, 0.55
AREA_MANIP, AREA_PARTIAL = 0.05, 0.03   # share of picture that changed colour clearly
SSIM_WITH_AREA = 0.85                   # area only counts as manipulation when SSIM is also below this
BAR_LUMA = 18
COMPARE_W = 64
PIXEL_DIFF = 40
ASPECT_TOL = 0.03


def trim_bars(im: Image.Image) -> Image.Image:
    """Remove black letter-box / pillar-box bars that cameras add to fit a fixed thumbnail size."""
    g = np.asarray(im.convert("L"), dtype=np.float64)
    rows = np.where(g.mean(axis=1) > BAR_LUMA)[0]
    cols = np.where(g.mean(axis=0) > BAR_LUMA)[0]
    if len(rows) < g.shape[0] * 0.5 or len(cols) < g.shape[1] * 0.5:
        return im
    box = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
    if box == (0, 0, im.width, im.height):
        return im
    # drop one more pixel at each trimmed edge (JPEG ringing on the bar boundary)
    l, t, r, b = box
    l, t = l + (l > 0), t + (t > 0)
    r, b = r - (r < im.width), b - (b < im.height)
    return im.crop((l, t, r, b))


@register
class ThumbnailCheck:
    id = "thumbnail"
    title = "Thumbnail comparison"
    applies_to = {"jpeg", "tiff", "dng", "cr2", "nef", "arw", "orf", "rw2", "raf"}

    def run(self, ctx):
        blob = ctx.exiftool.read_binary(ctx.item.path, "ThumbnailImage")
        source = "ThumbnailImage"
        if not blob:
            blob = ctx.exiftool.read_binary(ctx.item.path, "PreviewImage")
            source = "PreviewImage"
        if not blob:
            return [no_data(self, "The file has no embedded thumbnail to compare.", "No embedded thumbnail")]
        main = ctx.image()
        if main is None:
            return [no_data(self, "The main image could not be decoded.", "Main image unreadable")]
        try:
            thumb = Image.open(io.BytesIO(blob))
            thumb.load()
        except Exception:
            return [Finding(self.id, "Embedded thumbnail is corrupt", Status.NOTE, Strength.WEAK,
                            "An embedded thumbnail exists but cannot be decoded.")]
        # thumbnails are stored unrotated; the main image was exif-transposed, so rotate thumb too
        orient = ctx.meta.get("IFD0:Orientation")
        if orient in (3, 6, 8):
            thumb = thumb.rotate({3: 180, 6: 270, 8: 90}[orient], expand=True)
        thumb = trim_bars(thumb)
        ar_main, ar_th = main.width / main.height, thumb.width / thumb.height
        aspect_diff = abs(ar_main - ar_th) / ar_main
        # thumbnails may be letter-boxed: crop thumb to main aspect before comparing
        th = ImageOps.fit(thumb, (thumb.width, max(1, round(thumb.width / ar_main)))) \
            if aspect_diff <= 0.35 else thumb
        size = (COMPARE_W, max(8, round(COMPARE_W / ar_main)))
        prep = lambda im: np.asarray(im.convert("RGB").resize(size, Image.Resampling.BOX)
                                     .filter(ImageFilter.GaussianBlur(1)), dtype=np.float64)
        a, b = prep(main), prep(th)
        score = float(np.mean([ssim(a[..., c], b[..., c], win=4) for c in range(3)]))
        area = float((np.abs(a - b).max(axis=2) > PIXEL_DIFF).mean())
        fig = ctx.derived_path("thumb_compare.png")
        side_by_side(thumb, main).save(fig)
        ev = {"ssim": round(score, 3), "changed_area": round(area, 3), "aspect_difference": round(aspect_diff, 3), "source": source,
              "threshold_match": MATCH, "threshold_partial": PARTIAL, "figure": str(fig),
              "thumbnail_size": f"{thumb.width}x{thumb.height}"}
        expl = ("Cameras write a small preview when the photo is taken. Many editors change the main "
                "image but leave the old preview, so a different-looking thumbnail shows the picture "
                "was altered after capture.")
        if score < PARTIAL or (area >= AREA_MANIP and score < SSIM_WITH_AREA) \
                or (aspect_diff > ASPECT_TOL and score < MATCH):
            return [Finding(self.id, "Embedded thumbnail shows different content",
                            Status.MANIPULATION_INDICATED, Strength.STRONG,
                            f"The embedded thumbnail differs from the main image: about {area:.0%} of the picture "
                            f"has different content (similarity {score:.2f}).",
                            expl, ev)]
        if score < MATCH or area >= AREA_PARTIAL:
            return [Finding(self.id, "Thumbnail partly differs from main image", Status.SUSPICIOUS,
                            Strength.MODERATE,
                            f"The embedded thumbnail only partly matches the main image (similarity {score:.2f}).",
                            expl, ev)]
        return [Finding(self.id, "Thumbnail matches main image", Status.CONSISTENT, Strength.STRONG,
                        f"The embedded thumbnail matches the main image (similarity {score:.2f}).", expl, ev)]
