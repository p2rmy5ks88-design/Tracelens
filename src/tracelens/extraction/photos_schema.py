# SPDX-License-Identifier: GPL-3.0-or-later
"""Photos.sqlite schema detection and verified code meanings (generated from iLEAPP reference queries)."""
from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Literal

MAJORS = (14, 15, 16, 17, 18, 26)
UNSUPPORTED_MESSAGE = "Photos.sqlite schema older than iOS 14 — not supported"

# (label, table.column) shown for every asset when the column exists in the database
FIELDS = [
    ("Asset ID", "ZASSET.Z_PK"), ("UUID", "ZASSET.ZUUID"), ("Directory", "ZASSET.ZDIRECTORY"),
    ("File name", "ZASSET.ZFILENAME"), ("Original file name", "ZADDITIONALASSETATTRIBUTES.ZORIGINALFILENAME"),
    ("Kind", "ZASSET.ZKIND"), ("Subtype", "ZASSET.ZKINDSUBTYPE"), ("Date created", "ZASSET.ZDATECREATED"),
    ("Date added", "ZASSET.ZADDEDDATE"), ("Date modified", "ZASSET.ZMODIFICATIONDATE"),
    ("Time zone name", "ZADDITIONALASSETATTRIBUTES.ZTIMEZONENAME"),
    ("Time zone offset", "ZADDITIONALASSETATTRIBUTES.ZTIMEZONEOFFSET"),
    ("EXIF timestamp", "ZADDITIONALASSETATTRIBUTES.ZEXIFTIMESTAMPSTRING"),
    ("Latitude", "ZASSET.ZLATITUDE"), ("Longitude", "ZASSET.ZLONGITUDE"),
    ("Width", "ZASSET.ZWIDTH"), ("Height", "ZASSET.ZHEIGHT"),
    ("Original file size", "ZADDITIONALASSETATTRIBUTES.ZORIGINALFILESIZE"),
    ("Hidden", "ZASSET.ZHIDDEN"), ("Favourite", "ZASSET.ZFAVORITE"), ("Trashed", "ZASSET.ZTRASHEDSTATE"),
    ("Trashed date", "ZASSET.ZTRASHEDDATE"), ("Imported by", "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY"),
    ("Importing app", "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBYBUNDLEIDENTIFIER"),
    ("Importing app name", "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBYDISPLAYNAME"),
    ("Saved asset type", "ZASSET.ZSAVEDASSETTYPE"), ("Syndication state", "ZASSET.ZSYNDICATIONSTATE"),
    ("Adjustment time", "ZASSET.ZADJUSTMENTTIMESTAMP"),
    ("Editing app", "ZADDITIONALASSETATTRIBUTES.ZEDITORBUNDLEID"),
    ("Adjustment format", "ZUNMANAGEDADJUSTMENT.ZADJUSTMENTFORMATIDENTIFIER"),
]


@lru_cache(maxsize=1)
def codes() -> dict:
    return json.loads((Path(__file__).with_name("data") / "photos_codes.json").read_text(encoding="utf-8"))


def decode(major: int, column: str, value) -> str:
    if value is None:
        return "not recorded"
    table = codes().get(str(major), {}).get(column, {})
    try:
        key = str(int(value))
    except (TypeError, ValueError):
        key = str(value)
    return table.get(key) or f"unrecognised value {value}"


def tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def schema_family(con: sqlite3.Connection) -> Literal["ios14plus", "pre14", "unknown"]:
    t = tables(con)
    if "ZASSET" in t:
        return "ios14plus"
    if "ZGENERICASSET" in t:
        return "pre14"
    return "unknown"


def map_major(ios: str | None, con: sqlite3.Connection) -> tuple[int, str]:
    """Code table to use: nearest reference version at or below the device's iOS version."""
    if ios:
        try:
            v = int(str(ios).split(".")[0])
            cands = [m for m in MAJORS if m <= v]
            if cands:
                return max(cands), "SystemVersion.plist"
        except ValueError:
            pass
    has_synd = "ZSYNDICATIONSTATE" in columns(con, "ZASSET")
    return (15 if has_synd else 14), "inferred from columns"
