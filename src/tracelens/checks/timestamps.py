# SPDX-License-Identifier: GPL-3.0-or-later
"""Timestamp consistency: build a timeline from every date source and compare them."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from ..core.models import Finding, Status, Strength
from .base import register, no_data

_RX = re.compile(r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:[.,](\d+))?"
                 r"\s*(Z|[+-]\d{2}:?\d{2})?")
_OFF = re.compile(r"^([+-])(\d{2}):?(\d{2})$")

# tags considered for the timeline (tag name -> label)
DATE_TAGS = {
    "DateTimeOriginal": "Original capture", "CreateDate": "Created", "ModifyDate": "Modified",
    "DateCreated": "Created (XMP/IPTC)", "MetadataDate": "Metadata changed", "DateTimeDigitized":
    "Digitised", "GPSDateTime": "GPS time (UTC)", "SubSecDateTimeOriginal": "Original capture",
    "FileModifyDate": "File system modified", "FileCreateDate": "File system created",
    "TrackCreateDate": "Track created", "MediaCreateDate": "Media created",
    "DigitalCreationDateTime": "Digital creation (IPTC)", "DateTimeCreated": "Created (IPTC)",
    "SonyDateTime": "Maker-note date", "TimeStamp": "Maker-note time stamp",
    "CreationDate": "Created (QuickTime Keys)", "TrackModifyDate": "Track modified",
    "MediaModifyDate": "Media modified",
}
UTC_GROUPS = ("QuickTime", "Track", "Media")
ORIGINAL_KEYS = ("Composite:SubSecDateTimeOriginal", "ExifIFD:DateTimeOriginal", "*:DateTimeOriginal",
                 "Keys:CreationDate", "ExifIFD:CreateDate", "QuickTime:CreateDate", "*:CreateDate")


def date_value(meta, key: str) -> datetime | None:
    """Parse a date from metadata; QuickTime/Track/Media dates without a zone are UTC by definition."""
    keys = list(meta.find(key[2:])) if key.startswith("*:") else [key]
    for k in keys:
        dt = parse_exif_datetime(meta.raw.get(k))
        if dt is None:
            continue
        if dt.tzinfo is None and k.split(":", 1)[0].startswith(UTC_GROUPS):
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    return None
SKIP_GROUPS = {"Composite"}


def parse_exif_datetime(v) -> datetime | None:
    if v is None:
        return None
    m = _RX.match(str(v).strip())
    if not m:
        return None
    y, mo, d, h, mi, s, frac, tz = m.groups()
    if y == "0000" or mo == "00" or d == "00":
        return None
    try:
        dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s),
                      int((frac or "0")[:6].ljust(6, "0")))
    except ValueError:
        return None
    if tz:
        dt = dt.replace(tzinfo=parse_offset(tz))
    return dt


def parse_offset(v) -> timezone | None:
    if v in (None, ""):
        return None
    v = str(v).strip()
    if v == "Z":
        return timezone.utc
    m = _OFF.match(v)
    if not m:
        return None
    sign = -1 if m.group(1) == "-" else 1
    return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))


def human_delta(td: timedelta) -> str:
    s = int(abs(td.total_seconds()))
    days, rem = divmod(s, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} day" + ("s" if days != 1 else ""))
    if hours:
        parts.append(f"{hours} h")
    if mins and not days:
        parts.append(f"{mins} min")
    if not parts:
        parts.append(f"{secs} s")
    return " ".join(parts)


def _diff(a: datetime, b: datetime) -> timedelta:
    """a - b; compares aware when both are aware, otherwise wall-clock."""
    if (a.tzinfo is None) != (b.tzinfo is None):
        a, b = a.replace(tzinfo=None), b.replace(tzinfo=None)
    return a - b


@register
class TimestampCheck:
    id = "timestamps"
    title = "Timestamp consistency"
    applies_to = None

    def timeline(self, meta) -> list[dict]:
        rows = []
        for key, val in meta.raw.items():
            if ":" not in key:
                continue
            g, tag = key.split(":", 1)
            if tag not in DATE_TAGS or (g in SKIP_GROUPS and tag not in ("GPSDateTime", "SubSecDateTimeOriginal")):
                continue
            dt = parse_exif_datetime(val)
            if dt is None:
                continue
            if dt.tzinfo is None and g.startswith(UTC_GROUPS):
                dt = dt.replace(tzinfo=timezone.utc)
            rows.append({"source": DATE_TAGS[tag], "tag": key, "value_iso": dt.isoformat(),
                         "_dt": dt})
        rows.sort(key=lambda r: (r["_dt"].replace(tzinfo=None) if r["_dt"].tzinfo is None
                                 else r["_dt"].astimezone(timezone.utc).replace(tzinfo=None)))
        return rows

    def run(self, ctx):
        m = ctx.meta
        rows = self.timeline(m)
        timeline = [{k: v for k, v in r.items() if k != "_dt"} for r in rows]
        orig = next((d for d in (date_value(m, k) for k in ORIGINAL_KEYS) if d), None)
        if orig is None:
            f = no_data(self, "No capture date is recorded in the file metadata.", "No capture date")
            f.evidence = {"timeline": timeline}
            return [f]
        off = parse_offset(m.get("ExifIFD:OffsetTimeOriginal", "*:OffsetTimeOriginal"))
        if orig.tzinfo is None and off:
            orig = orig.replace(tzinfo=off)
        out = [Finding(self.id, f"Original capture time {orig.isoformat()}", Status.CONSISTENT,
                       Strength.MODERATE, f"Original capture time {orig.isoformat()}"
                       + ("" if orig.tzinfo else " (camera local time, time zone not recorded)") + ".",
                       "Taken from DateTimeOriginal. All other date sources are compared against it.",
                       {"original": orig.isoformat(), "timeline": timeline})]
        mod = date_value(m, "IFD0:ModifyDate") or date_value(m, "QuickTime:ModifyDate")
        if mod:
            moff = parse_offset(m.get("ExifIFD:OffsetTime"))
            if mod.tzinfo is None and moff:
                mod = mod.replace(tzinfo=moff)
            d = _diff(mod, orig)
            if d.total_seconds() > 60:
                out.append(Finding(self.id, f"Modified {human_delta(d)} after capture", Status.SUSPICIOUS,
                                   Strength.MODERATE,
                                   f"ModifyDate ({mod.isoformat()}) is {human_delta(d)} after capture.",
                                   "Cameras set ModifyDate equal to the capture time. A later date means "
                                   "software rewrote the file after it was taken.",
                                   {"modify_date": mod.isoformat(), "delta_seconds": d.total_seconds()}))
            elif d.total_seconds() < -60:
                out.append(Finding(self.id, "Modify date earlier than capture", Status.SUSPICIOUS,
                                   Strength.STRONG,
                                   f"ModifyDate ({mod.isoformat()}) is {human_delta(d)} before the capture time.",
                                   "A file cannot be modified before it was created; one of the dates "
                                   "has been altered or the device clock was changed.",
                                   {"modify_date": mod.isoformat(), "delta_seconds": d.total_seconds()}))
        gps = parse_exif_datetime(m.get("Composite:GPSDateTime"))
        if gps and gps.tzinfo is not None:
            mismatch = False
            if orig.tzinfo is not None:
                delta = abs((orig - gps).total_seconds())
                mismatch = delta > 120
                expl = f"Camera time is {orig.isoformat()}, GPS (UTC) is {gps.isoformat()}."
            else:
                delta_s = (orig - gps.replace(tzinfo=None)).total_seconds()
                rem = abs(delta_s) % 900
                mismatch = abs(delta_s) > 14 * 3600 or min(rem, 900 - rem) > 120
                expl = (f"Camera local time {orig.isoformat()} vs GPS UTC {gps.isoformat()}: "
                        f"the difference is not a valid time-zone offset.")
            if mismatch:
                out.append(Finding(self.id, "GPS time disagrees with camera time", Status.SUSPICIOUS,
                                   Strength.MODERATE, expl,
                                   "GPS time comes from satellites and is hard to fake by accident. A "
                                   "difference that is not a whole time-zone offset suggests edited dates, "
                                   "a stale GPS fix or copied GPS data.", {"gps_utc": gps.isoformat()}))
        for r in rows:
            if r["tag"].startswith(("XMP", "IPTC")) and r["tag"].endswith(("DateCreated", "CreateDate")):
                d = _diff(r["_dt"], orig)
                if abs(d.total_seconds()) > 2:
                    out.append(Finding(self.id, f"{r['tag']} differs from capture time", Status.NOTE,
                                       Strength.WEAK, f"{r['tag']} is {r['value_iso']}, "
                                       f"{human_delta(d)} {'after' if d.total_seconds() > 0 else 'before'} capture.",
                                       "XMP/IPTC dates are often set by catalogue software and can differ "
                                       "legitimately.", {"tag": r["tag"], "value": r["value_iso"]}))
        return out
