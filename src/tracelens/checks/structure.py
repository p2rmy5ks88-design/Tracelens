# SPDX-License-Identifier: GPL-3.0-or-later
"""File structure: real type vs extension, trailing data, truncation."""
from ..core.evidence import sniff_type
from ..core.models import Finding, Status, Strength
from .base import register
from .jpeg_parse import walk_jpeg

EQUIV = {"jpg": "jpeg", "jpe": "jpeg", "jpeg": "jpeg", "jfif": "jpeg", "tif": "tiff", "tiff": "tiff",
         "heif": "heic", "hif": "heic", "heic": "heic", "m4v": "mp4", "3gp": "mp4"}
# TIFF-based raw formats legitimately sniff as tiff
TIFF_RAW = {"dng", "nef", "nrw", "arw", "srf", "sr2", "pef", "3fr", "erf", "kdc", "dcr", "iiq",
            "mos", "rwl", "srw"}


@register
class StructureCheck:
    id = "structure"
    title = "File structure"
    applies_to = None

    def run(self, ctx):
        out = []
        t, ext = ctx.item.detected_type, ctx.item.extension
        norm = EQUIV.get(ext, ext)
        if t != "unknown" and ext and norm != t and not (t == "tiff" and ext in TIFF_RAW):
            out.append(Finding(self.id, "File extension does not match content", Status.SUSPICIOUS,
                               Strength.STRONG,
                               f"The file is named .{ext} but its content is {t.upper()}.",
                               "Renaming a file does not change its content. A mismatch can be innocent "
                               "(a messaging app re-encoding), or an attempt to hide the real type.",
                               {"extension": ext, "detected_type": t}))
        if ctx.item.size == 0:
            out.append(Finding(self.id, "File is empty", Status.NOTE, Strength.STRONG,
                               "The file contains no data."))
            return out
        if t == "jpeg":
            out.extend(self._jpeg(ctx))
        if not any(f.status.severity for f in out):
            out.append(Finding(self.id, "File structure is well-formed", Status.CONSISTENT,
                               Strength.MODERATE, f"The {t.upper()} structure parsed without errors."))
        return out

    def _jpeg(self, ctx):
        data = ctx.data()
        lay = walk_jpeg(data)
        if lay.end is None:
            return [Finding(self.id, "File is truncated", Status.NOTE, Strength.STRONG,
                            "The JPEG has no end-of-image marker; part of the file is missing.",
                            lay.error, {"parsed_segments": len(lay.segments)})]
        trailing = data[lay.end:]
        if len(trailing) <= 16 or trailing.strip(b"\x00") == b"" or trailing.strip(b"\xff") == b"":
            return []
        ttype = sniff_type(trailing[:32])
        if ttype == "jpeg" and (ctx.meta.has_group("MPF0") or ctx.meta.get("*:NumberOfImages")):
            n = ctx.meta.get("*:NumberOfImages", default="several")
            return [Finding(self.id, "Additional embedded images (MPF)", Status.CONSISTENT,
                            Strength.MODERATE,
                            f"The file stores {n} images in Multi-Picture Format (e.g. previews, depth "
                            "or HDR gain maps), which cameras and phones write normally.",
                            evidence={"offset": lay.end, "length": len(trailing)})]
        return [Finding(self.id, "Data found after end of image", Status.SUSPICIOUS, Strength.STRONG,
                        f"{len(trailing)} bytes follow the end of the image (looks like: {ttype}).",
                        "Image viewers ignore data after the end-of-image marker, so it can be used "
                        "to hide files or messages. Some software also appends harmless data.",
                        {"offset": lay.end, "length": len(trailing), "trailing_type": ttype})]
