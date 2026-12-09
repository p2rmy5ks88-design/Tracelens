# SPDX-License-Identifier: GPL-3.0-or-later
"""Timeline explanation: transparent rules that propose possible causes for timestamp conflicts.

Each hypothesis lists the evidence for and against it and has a strength. Nothing here states a cause as fact.
Thresholds: sources "agree" within 5 s; a "whole offset" is within 120 s of a multiple of 15 minutes;
a stale GPS fix is 2 minutes to 6 hours older than the capture.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..checks.timestamps import human_delta, parse_exif_datetime, parse_offset
from ..core.models import Finding, Status, Strength

AGREE_S = 5
WHOLE_STEP_S = 900
WHOLE_TOL_S = 120
STALE_MIN_S, STALE_MAX_S = AGREE_S, 6 * 3600
TITLES = {
    "date_edited": "Possible explanation: capture date edited after capture",
    "clock_wrong": "Possible explanation: camera clock or time-zone setting wrong",
    "tz_wrong_for_location": "Possible explanation: recorded time zone does not match the location",
    "stale_gps": "Possible explanation: GPS position was older than the photo",
    "gps_added": "Possible explanation: location added or copied later",
    "transferred": "Possible explanation: file was copied or re-saved (file dates only)",
}
RANK = {Strength.STRONG: 3, Strength.MODERATE: 2, Strength.WEAK: 1}


@dataclass
class Hypothesis:
    key: str
    title: str
    strength: Strength
    support: list[str] = field(default_factory=list)
    against: list[str] = field(default_factory=list)


def _whole_offset(delta_s: float) -> bool:
    if abs(delta_s) < WHOLE_STEP_S - WHOLE_TOL_S or abs(delta_s) > 14 * 3600 + WHOLE_TOL_S:
        return False
    r = abs(delta_s) % WHOLE_STEP_S
    return min(r, WHOLE_STEP_S - r) <= WHOLE_TOL_S


def _utc(dt: datetime | None, assume: timezone | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        if assume is None:
            return None
        dt = dt.replace(tzinfo=assume)
    return dt.astimezone(timezone.utc)


def _fmt(dt: datetime) -> str:
    return dt.strftime("%H:%M:%SZ") if dt.tzinfo else dt.strftime("%H:%M:%S")


_tzf = None


def _zone_offset(lat: float, lon: float, when: datetime) -> tuple[str, timedelta] | None:
    global _tzf
    try:
        from zoneinfo import ZoneInfo
        if _tzf is None:
            from timezonefinder import TimezoneFinder
            _tzf = TimezoneFinder()
        name = _tzf.timezone_at(lng=float(lon), lat=float(lat))
        if not name:
            return None
        return name, when.astimezone(ZoneInfo(name)).utcoffset()
    except Exception:
        return None


def explain(meta, findings: list[Finding], asset=None, fs_times: dict[str, datetime] | None = None) -> list[Hypothesis]:
    m = meta
    off = parse_offset(m.get("ExifIFD:OffsetTimeOriginal"))
    if off is None and asset is not None and asset.tz_offset_s is not None:
        off = timezone(timedelta(seconds=int(asset.tz_offset_s)))
    exif_raw = parse_exif_datetime(m.get("Composite:SubSecDateTimeOriginal", "ExifIFD:DateTimeOriginal"))
    exif = _utc(exif_raw, off)
    gps = _utc(parse_exif_datetime(m.get("Composite:GPSDateTime")), None)
    # camera-side copies of the creation time written alongside DateTimeOriginal (XMP/IPTC)
    side = []
    for k, v in m.raw.items():
        if k.startswith(("XMP", "IPTC")) and k.split(":", 1)[1] in ("CreateDate", "DateCreated", "DateTimeOriginal"):
            dt = _utc(parse_exif_datetime(v), off)
            if dt:
                side.append((k, dt))
    db = asset.date_created if asset is not None else None
    out: list[Hypothesis] = []

    if exif is not None:
        independent = ([("GPS time", gps)] if gps else []) + [(k, d) for k, d in side] + \
            ([("Photos database creation date", db)] if db else [])
        differs = [(n, d) for n, d in independent if abs((exif - d).total_seconds()) > AGREE_S]
        agree_side = [(n, d) for n, d in side if abs((exif - d).total_seconds()) <= AGREE_S]
        # A GPS fix that is only somewhat older than the photo is a cached position, not evidence of an edited
        # date: an edit needs a second disagreeing source, or a disagreeing Photos database / XMP date.
        gps_only = len(differs) == 1 and differs[0][0] == "GPS time"
        if gps_only:
            d = (exif - gps).total_seconds()
            if 0 < d < STALE_MAX_S and not _whole_offset(d):
                differs = []
        # ---- date edited
        if differs:
            groups = []
            for n, d in differs:
                mates = [n2 for n2, d2 in differs if abs((d - d2).total_seconds()) <= AGREE_S]
                groups.append((len(mates), d, mates))
            groups.sort(key=lambda g: -g[0])
            n_agree, ref_dt, mates = groups[0]
            h = Hypothesis("date_edited", TITLES["date_edited"], Strength.WEAK)
            gap = human_delta(exif - ref_dt)
            if n_agree >= 2:
                h.support.append(f"{_join(mates)} agree with each other (about "
                                 f"{_fmt(ref_dt)}) but DateTimeOriginal ({_fmt(exif)}) is {gap} "
                                 f"{'later' if exif > ref_dt else 'earlier'}.")
            else:
                h.support.append(f"{_short(mates[0])} ({_fmt(ref_dt)}) differs from DateTimeOriginal "
                                 f"({_fmt(exif)}) by {gap}.")
            secs_zero = exif_raw is not None and exif_raw.second == 0 and exif_raw.microsecond == 0
            if secs_zero:
                h.support.append("DateTimeOriginal ends in :00 seconds, typical of a date and time chosen in a "
                                 "date picker rather than recorded by a camera.")
            adjusted = asset is not None and getattr(asset, "adjusted", False)
            if adjusted:
                h.support.append("The Photos database records an adjustment of this asset.")
            if any(f.check_id == "software" and f.status.severity >= 2 for f in findings):
                h.support.append("The file was saved by editing software.")
            if agree_side:
                h.against.append(f"{_join([n for n, _ in agree_side])} {_verb(agree_side)} with DateTimeOriginal, so the "
                                 "camera-written dates were consistent with each other.")
            if n_agree >= 2 and (secs_zero or adjusted):
                h.strength = Strength.STRONG
            elif n_agree >= 2 or secs_zero or adjusted:
                h.strength = Strength.MODERATE
            out.append(h)
        # ---- camera clock wrong
        if gps is not None:
            delta = (exif - gps).total_seconds()
            if _whole_offset(delta):
                h = Hypothesis("clock_wrong", TITLES["clock_wrong"], Strength.WEAK)
                h.support.append(f"Camera time differs from GPS time by {human_delta(timedelta(seconds=delta))}, close "
                                 "to a whole time-zone step.")
                if agree_side:
                    h.support.append(f"{_join([n for n, _ in agree_side])} shifted by the same amount, as "
                                     "they would with a wrong camera clock.")
                    h.strength = Strength.MODERATE
                gps_side = [n for n, d in side if abs((d - gps).total_seconds()) <= AGREE_S]
                if gps_side:
                    h.against.append(f"{_join(gps_side)} {_verb(gps_side)} with GPS time, not with "
                                     "DateTimeOriginal, so only DateTimeOriginal moved.")
                    h.strength = Strength.WEAK
                out.append(h)
            elif STALE_MIN_S < delta < STALE_MAX_S and all(abs((exif - d).total_seconds()) <= AGREE_S for _, d in side):
                h = Hypothesis("stale_gps", TITLES["stale_gps"],
                               Strength.MODERATE if delta < 3600 else Strength.WEAK)
                h.support.append(f"GPS time is {human_delta(timedelta(seconds=delta))} earlier than the capture time.")
                if side:
                    h.support.append("The camera-written dates agree with each other, so the camera clock looks "
                                     "consistent.")
                h.support.append("Phones can store a cached location fix when no new fix is available.")
                out.append(h)
        # ---- time zone wrong for location
        lat, lon = m.get("Composite:GPSLatitude"), m.get("Composite:GPSLongitude")
        rec_off = parse_offset(m.get("ExifIFD:OffsetTimeOriginal"))
        if lat is not None and lon is not None and rec_off is not None:
            z = _zone_offset(lat, lon, exif)
            if z and z[1] != rec_off.utcoffset(None):
                h = Hypothesis("tz_wrong_for_location", TITLES["tz_wrong_for_location"], Strength.MODERATE)
                h.support.append(f"The recorded offset is {m.get('ExifIFD:OffsetTimeOriginal')}, but the legal time at "
                                 f"the GPS position ({z[0]}) on that date was UTC{_off(z[1])}.")
                h.support.append("This happens when the device's time zone was set manually or not updated after "
                                 "travel, or when the location was added from elsewhere.")
                out.append(h)
    # ---- GPS added later
    has_xmp_gps = m.get("XMP-exif:GPSLatitude") is not None
    has_gps_group = m.has_group("GPS")
    if m.get("Composite:GPSLatitude") is not None or has_xmp_gps:
        h = Hypothesis("gps_added", TITLES["gps_added"], Strength.WEAK)
        if has_xmp_gps and not has_gps_group:
            h.support.append("The location exists only in XMP metadata; cameras and phones write it in the EXIF GPS "
                             "block.")
            h.strength = Strength.MODERATE
        if has_gps_group and m.get("GPS:GPSTimeStamp") is None and m.get("GPS:GPSHPositioningError") is None:
            h.support.append("The GPS block lacks the time stamp and accuracy fields that phones write together "
                             "with the position.")
        if any(f.check_id == "photos_db" and f.title.startswith("Location differs") for f in findings):
            h.support.append("The position differs from the one in the Photos database.")
            h.strength = Strength.MODERATE
        if h.support:
            out.append(h)
    # ---- transferred / re-saved (file dates only)
    cap = exif or db
    if cap is not None:
        h = Hypothesis("transferred", TITLES["transferred"], Strength.WEAK)
        for label, dt in (fs_times or {}).items():
            if dt is not None and dt.tzinfo is not None and (dt - cap).total_seconds() > 60:
                h.support.append(f"{label} ({dt.isoformat()}) is {human_delta(dt - cap)} after the capture time; copying "
                                 "a file sets new file-system dates.")
        if any(f.check_id == "quantization" and f.status.severity >= 2 for f in findings):
            h.support.append("The compression tables come from software, so the image was re-saved.")
        if h.support:
            h.against.append("This explains different file dates only, not disagreements inside the metadata.")
            out.append(h)
    out.sort(key=lambda h: (-RANK[h.strength], -(len(h.support) - len(h.against))))
    return out


def _join(names: list[str]) -> str:
    names = [_short(n) for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _verb(names: list) -> str:
    return "agrees" if len(names) == 1 else "agree"


def _short(name: str) -> str:
    return {"XMP-xmp:CreateDate": "XMP CreateDate", "XMP-photoshop:DateCreated": "XMP DateCreated",
            "XMP-exif:DateTimeOriginal": "XMP DateTimeOriginal"}.get(name, name.replace(":", " "))


def _off(td: timedelta) -> str:
    s = int(td.total_seconds())
    return f"{'+' if s >= 0 else '-'}{abs(s) // 3600:02d}:{abs(s) % 3600 // 60:02d}"


def as_findings(hs: list[Hypothesis]) -> list[Finding]:
    out = []
    for h in hs:
        details = "Supports:\n- " + "\n- ".join(h.support)
        if h.against:
            details += "\nAgainst:\n- " + "\n- ".join(h.against)
        out.append(Finding("time_explain", h.title, Status.NOTE, h.strength,
                           h.title.replace("Possible explanation: ", "").capitalize() + ".", details,
                           {"hypothesis": h.key, "support": h.support, "against": h.against}))
    return out
