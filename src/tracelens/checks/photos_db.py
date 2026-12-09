# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-check a file against its iPhone Photos.sqlite record (runs only when the file is linked to an asset)."""
from __future__ import annotations

import math
from datetime import timedelta, timezone

from ..core.models import Finding, Status, Strength
from .base import register
from .timestamps import parse_exif_datetime, parse_offset

DATE_TOLERANCE_S = 2
LOCATION_TOLERANCE_M = 50


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@register
class PhotosDbCheck:
    id = "photos_db"
    title = "Photos database cross-check"
    applies_to = None

    def run(self, ctx):
        a = getattr(ctx, "asset", None)
        if a is None:
            return []
        m = ctx.meta
        out = []
        ev_link = {"library": a.library, "asset_id": a.pk, "uuid": a.uuid, "method": ctx.link_method or "device_path",
                   "imported_by": a.imported_by, "importing_app": a.imported_by_bundle,
                   "saved_type": a.saved_type, "db_created_utc": a.date_created.isoformat() if a.date_created else None,
                   "db_time_zone": a.tz_name}
        # capture date
        exif = parse_exif_datetime(m.get("Composite:SubSecDateTimeOriginal", "ExifIFD:DateTimeOriginal"))
        off = parse_offset(m.get("ExifIFD:OffsetTimeOriginal"))
        if exif is not None and a.date_created is not None:
            if exif.tzinfo is None:
                if off is not None:
                    exif = exif.replace(tzinfo=off)
                elif a.tz_offset_s is not None:
                    exif = exif.replace(tzinfo=timezone(timedelta(seconds=int(a.tz_offset_s))))
            if exif.tzinfo is not None:
                delta = (exif - a.date_created).total_seconds()
                if abs(delta) > DATE_TOLERANCE_S:
                    from .timestamps import human_delta
                    summary = (f"The file's capture time {exif.isoformat()} differs by {human_delta(timedelta(seconds=delta))} "
                               f"from the Photos database ({a.date_created.isoformat()}).")
                    if a.adjusted:
                        summary += " The Photos database records an adjustment of this asset" + (
                            f" at {a.adjustment_time.isoformat()}" if a.adjustment_time else "") + (
                            f" by {a.editor_bundle}" if a.editor_bundle else "") + "."
                    out.append(Finding(self.id, "Capture date differs from the Photos database", Status.SUSPICIOUS,
                                       Strength.MODERATE, summary,
                                       "The Photos database keeps its own creation date. A difference usually means "
                                       "the date was adjusted in Photos or the file was replaced after import.",
                                       {"exif": exif.isoformat(), "database": a.date_created.isoformat(),
                                        "delta_seconds": delta, "adjusted": a.adjusted}))
        # time zone
        if off is not None and a.tz_offset_s is not None:
            exif_off = off.utcoffset(None).total_seconds()
            if int(exif_off) != int(a.tz_offset_s):
                out.append(Finding(self.id, "Time zone differs from the Photos database", Status.NOTE, Strength.WEAK,
                                   f"The file records offset {m.get('ExifIFD:OffsetTimeOriginal')}, the database "
                                   f"{int(a.tz_offset_s) // 3600:+d} h ({a.tz_name or 'no zone name'}).",
                                   evidence={"exif": m.get("ExifIFD:OffsetTimeOriginal"), "database_s": a.tz_offset_s}))
        # location
        lat, lon = m.get("Composite:GPSLatitude"), m.get("Composite:GPSLongitude")
        if a.lat is not None and a.lon is not None:
            if lat is None or lon is None:
                out.append(Finding(self.id, "Location recorded only in the Photos database", Status.NOTE, Strength.WEAK,
                                   f"The database records {a.lat:.6f}, {a.lon:.6f} but the file has no GPS data.",
                                   "Sharing often strips GPS from the file while the library keeps it.",
                                   {"database": f"{a.lat:.6f}, {a.lon:.6f}"}))
            else:
                d = haversine_m(float(lat), float(lon), a.lat, a.lon)
                if d > LOCATION_TOLERANCE_M:
                    out.append(Finding(self.id, "Location differs from the Photos database", Status.SUSPICIOUS,
                                       Strength.MODERATE,
                                       f"The file's GPS position is {d:,.0f} m from the position in the Photos database.",
                                       "Locations can be edited in Photos or in the file; the two should agree.",
                                       {"file": f"{float(lat):.6f}, {float(lon):.6f}",
                                        "database": f"{a.lat:.6f}, {a.lon:.6f}", "distance_m": round(d)}))
        # name and size
        if a.original_filename and a.original_filename.lower() != ctx.item.path.name.lower() and \
                (not ctx.item.origin or not ctx.item.origin.get("member", "").endswith(a.original_filename)):
            out.append(Finding(self.id, "File name differs from the original name", Status.NOTE, Strength.WEAK,
                               f"The Photos database records the original name {a.original_filename}.",
                               evidence={"original_name": a.original_filename, "current_name": ctx.item.path.name}))
        if a.original_size and a.original_size != ctx.item.size:
            out.append(Finding(self.id, "File size differs from the original size", Status.NOTE, Strength.WEAK,
                               f"The database records {a.original_size:,} bytes; this file has {ctx.item.size:,}.",
                               "Edited, converted or re-saved files change size.",
                               {"original_size": a.original_size, "size": ctx.item.size}))
        out.append(Finding(self.id, "Linked to Photos database asset", Status.CONSISTENT, Strength.WEAK,
                           f"Asset {a.pk} in the {a.library} ({a.imported_by}).",
                           "How the link was made is recorded as 'method'.", ev_link))
        return out
