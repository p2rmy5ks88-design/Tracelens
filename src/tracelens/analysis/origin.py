# SPDX-License-Identifier: GPL-3.0-or-later
"""Origin evidence: indicators of how a file arrived (camera, AirDrop, app, download, conversion).

Every indicator names its source and is an indication only. Markers held outside the file (macOS extended
attributes, the Windows Zone.Identifier stream) are read without modifying anything and are usually lost when
files are exported through ZIP or forensic tools, so their absence is not evidence.
"""
from __future__ import annotations

import os
import plistlib
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from ..core.models import Finding, Status, Strength

MAC_ATTRS = ("com.apple.quarantine", "com.apple.metadata:kMDItemWhereFroms",
             "com.apple.metadata:kMDItemUserSharedReceivedTransport", "com.apple.metadata:kMDItemUserSharedReceivedSender",
             "com.apple.metadata:kMDItemUserSharedReceivedSenderHandle")
NAME_PATTERNS = [
    (re.compile(r"^IMG_E\d{4}", re.I), "edited export from Apple Photos"),
    (re.compile(r"^IMG_\d{4} \(\d+\)", re.I), "duplicate copy name"),
    (re.compile(r"^IMG-\d{8}-WA\d{4}", re.I), "WhatsApp naming"),
    (re.compile(r"-WA\d{4}", re.I), "WhatsApp naming"),
    (re.compile(r"^Screenshot", re.I), "screenshot naming"),
]
ABSENCE = "Copies exported through ZIP or forensic tools usually lose these markers; absence is not evidence."


def parse_quarantine(value: bytes | str) -> dict:
    s = value.decode("utf-8", "replace") if isinstance(value, bytes) else value
    parts = (s.split(";") + ["", "", "", ""])[:4]
    out = {"flags": parts[0], "agent": parts[2], "uuid": parts[3]}
    try:
        out["time"] = datetime.fromtimestamp(int(parts[1], 16), tz=timezone.utc)
    except ValueError:
        out["time"] = None
    return out


def parse_zone_identifier(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("["):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def name_pattern(name: str) -> str | None:
    for rx, label in NAME_PATTERNS:
        if rx.search(name):
            return label
    return None


def read_macos_attrs(path: Path) -> dict:
    if sys.platform != "darwin":
        return {}
    out = {}
    for n in MAC_ATTRS:
        raw = _mac_getxattr(path, n)
        if raw is None:
            continue
        try:
            out[n] = plistlib.loads(raw) if raw.startswith(b"bplist") else raw
        except Exception:
            out[n] = raw
    return out


def _mac_getxattr(path: Path, name: str) -> bytes | None:
    """Read one extended attribute on macOS via libc (Python's os.getxattr is Linux-only). Read-only."""
    import ctypes
    import ctypes.util
    libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.dylib", use_errno=True)
    f = libc.getxattr
    f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    f.restype = ctypes.c_ssize_t
    p, n = os.fsencode(str(path)), name.encode()
    size = f(p, n, None, 0, 0, 0)
    if size < 0:
        return None
    buf = ctypes.create_string_buffer(size)
    got = f(p, n, buf, size, 0, 0)
    return buf.raw[:got] if got >= 0 else None


def read_zone_identifier(path: Path) -> dict:
    if os.name != "nt":
        return {}
    try:
        with open(str(path) + ":Zone.Identifier", "r", encoding="utf-8", errors="replace") as f:
            return parse_zone_identifier(f.read())
    except OSError:
        return {}


def _f(title, strength, summary, details="", ev=None) -> Finding:
    return Finding("origin", title, Status.NOTE, strength, summary, details, ev or {})


def origin_findings(path: Path, meta, asset, item) -> list[Finding]:
    out = []
    # Photos.sqlite
    if asset is not None:
        bits = [f"imported by: {asset.imported_by}"]
        if getattr(asset, "imported_by_bundle", None):
            bits.append(f"importing app: {asset.imported_by_bundle}")
        if getattr(asset, "imported_by_name", None):
            bits.append(f"app name: {asset.imported_by_name}")
        if getattr(asset, "saved_type", None):
            bits.append(f"saved asset type: {asset.saved_type}")
        if getattr(asset, "syndication", None):
            bits.append(f"Shared with You state: {asset.syndication}")
        out.append(_f("How the photo entered the library", Strength.MODERATE,
                      "The Photos database records " + "; ".join(bits) + ".",
                      "Code meanings come from published Photos.sqlite research (iLEAPP / Scott Koenig). "
                      "'Unrecognised value' means the code is not yet documented.",
                      {"library": getattr(asset, "library", None)}))
        orig = getattr(asset, "original_filename", None) or ""
        if orig.lower().endswith((".heic", ".heif")) and item.detected_type == "jpeg":
            out.append(_f("Converted from HEIC", Strength.MODERATE,
                          f"The original file was {orig} (HEIC); this copy is JPEG, so it was converted when it was "
                          "shared or exported.", ev={"original_name": orig}))
        if getattr(asset, "lat", None) is not None and meta.get("Composite:GPSLatitude") is None:
            out.append(_f("GPS removed from this copy", Strength.WEAK,
                          "The Photos database has a location for this photo but this file has no GPS data; "
                          "sharing options and many apps remove location."))
    # macOS
    attrs = read_macos_attrs(path)
    if "com.apple.quarantine" in attrs:
        q = parse_quarantine(attrs["com.apple.quarantine"])
        strength = Strength.MODERATE if q["agent"].lower() == "sharingd" else Strength.WEAK
        how = " (sharingd is the AirDrop service)" if q["agent"].lower() == "sharingd" else ""
        out.append(_f("macOS quarantine marker", strength,
                      f"macOS marked this file as received by '{q['agent']}'{how}"
                      + (f" at {q['time'].isoformat()}" if q["time"] else "") + ".", ev={"source": "com.apple.quarantine",
                                                                                       **{k: str(v) for k, v in q.items()}}))
    for key, label in (("com.apple.metadata:kMDItemUserSharedReceivedTransport", "Received via"),
                       ("com.apple.metadata:kMDItemUserSharedReceivedSender", "Received from"),
                       ("com.apple.metadata:kMDItemWhereFroms", "Downloaded from")):
        if key in attrs:
            v = attrs[key]
            v = ", ".join(map(str, v)) if isinstance(v, list) else str(v)
            out.append(_f(f"macOS: {label.lower()}", Strength.MODERATE,
                          f"{label}: {v} (macOS extended attribute {key.split(':')[-1]}).", ev={"source": key}))
    # Windows
    z = read_zone_identifier(path)
    if z:
        zone = {"0": "this computer", "1": "local intranet", "2": "trusted site", "3": "internet",
                "4": "restricted site"}.get(z.get("ZoneId", ""), z.get("ZoneId", "?"))
        out.append(_f("Windows download marker", Strength.MODERATE,
                      f"Windows recorded that this file came from the {zone}"
                      + (f" ({z['HostUrl']})" if z.get("HostUrl") else "") + ".", ev={"source": "Zone.Identifier", **z}))
    # names and software
    pat = name_pattern(item.path.name)
    if pat:
        out.append(_f("File name pattern", Strength.WEAK, f"The file name follows {pat}.",
                      "Names are easy to change; this is a weak indication."))
    sw = str(meta.get("IFD0:Software", default="") or "")
    if item.detected_type == "jpeg" and meta.get("IFD0:Make") == "Apple" and \
            (sw.startswith("Photos") or "QuickTime" in sw or meta.get("XMP-xmp:CreatorTool")):
        out.append(_f("Exported by Apple software", Strength.WEAK,
                      f"The file names Apple software ({sw or meta.get('XMP-xmp:CreatorTool')}) as its creator, typical "
                      "of an export or share rather than the original capture."))
    if not out:
        out.append(Finding("origin", "No transfer markers found", Status.NO_DATA, Strength.WEAK,
                           "No indicators of how this file arrived were found.", ABSENCE))
    return out
