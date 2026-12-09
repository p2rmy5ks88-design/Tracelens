# SPDX-License-Identifier: GPL-3.0-or-later
"""Write-protected access to an iPhone Photos.sqlite.

The database and its -wal/-shm journals are copied out of the extraction (hashed), and SQLite only ever opens the
copy, so the WAL is applied to the copy and the evidence is never touched.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .container import Container, copy_out
from .locate import LibraryRef
from . import photos_schema as ps

EPOCH_2001 = datetime(2001, 1, 1, tzinfo=timezone.utc)


def coredata_to_utc(v) -> datetime | None:
    if v in (None, 0, 0.0, ""):
        return None
    try:
        return EPOCH_2001 + timedelta(seconds=float(v))
    except (TypeError, ValueError, OverflowError):
        return None


def display(v) -> str:
    if v is None or v == "":
        return "not recorded"
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)


@dataclass
class Asset:
    pk: int
    uuid: str | None
    directory: str | None
    filename: str | None
    original_filename: str | None
    kind: str
    subtype: str
    date_created: datetime | None
    date_added: datetime | None
    date_modified: datetime | None
    tz_name: str | None
    tz_offset_s: int | None
    exif_timestamp: str | None
    lat: float | None
    lon: float | None
    width: int | None
    height: int | None
    original_size: int | None
    hidden: bool | None
    favorite: bool | None
    trashed: str
    trashed_date: datetime | None
    imported_by: str
    imported_by_bundle: str | None
    imported_by_name: str | None
    saved_type: str
    syndication: str | None
    adjusted: bool
    adjustment_time: datetime | None
    editor_bundle: str | None
    library: str
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def device_path(self) -> str | None:
        if not self.filename:
            return None
        return f"{self.directory}/{self.filename}" if self.directory else self.filename


class PhotosLibrary:
    def __init__(self, ref: LibraryRef, copy: Path | None, status: str, message: str = "",
                 major: int = 0, version_method: str = "", schema: str = "unknown"):
        self.ref, self.copy, self.status, self.message = ref, copy, status, message
        self.major, self.version_method, self.schema = major, version_method, schema
        self._con: sqlite3.Connection | None = None
        self._cols: dict[str, set[str]] = {}

    # ---- query building
    def _select(self) -> tuple[str, list[str]]:
        exprs, names = [], []
        alias = {"ZASSET": "a", "ZADDITIONALASSETATTRIBUTES": "aa", "ZUNMANAGEDADJUSTMENT": "ua"}
        for _, tc in ps.FIELDS:
            t, c = tc.split(".")
            if c in self._cols.get(t, set()):
                exprs.append(f"{alias[t]}.{c}")
            else:
                exprs.append("NULL")
            names.append(tc)
        join = " LEFT JOIN ZADDITIONALASSETATTRIBUTES aa ON aa.ZASSET = a.Z_PK" \
            if self._cols.get("ZADDITIONALASSETATTRIBUTES") else ""
        if self._cols.get("ZUNMANAGEDADJUSTMENT") and "ZUNMANAGEDADJUSTMENT" in self._cols.get(
                "ZADDITIONALASSETATTRIBUTES", set()):
            join += " LEFT JOIN ZUNMANAGEDADJUSTMENT ua ON ua.Z_PK = aa.ZUNMANAGEDADJUSTMENT"
        else:
            exprs = [("NULL" if e.startswith("ua.") else e) for e in exprs]
        return f"SELECT {', '.join(exprs)} FROM ZASSET a{join}", names

    def _where(self, where: dict | None) -> tuple[str, list]:
        if not where:
            return "", []
        clauses, args = [], []
        if "kind" in where:
            clauses.append("a.ZKIND = ?")
            args.append(0 if str(where["kind"]).lower() == "photo" else 1)
        if "trashed" in where:
            clauses.append("COALESCE(a.ZTRASHEDSTATE,0) = ?")
            args.append(1 if where["trashed"] else 0)
        if "hidden" in where:
            clauses.append("COALESCE(a.ZHIDDEN,0) = ?")
            args.append(1 if where["hidden"] else 0)
        if where.get("has_location"):
            clauses.append("a.ZLATITUDE IS NOT NULL AND a.ZLATITUDE != -180.0")
        if "imported_by" in where:
            codes = [k for k, v in ps.codes().get(str(self.major), {}).get(
                "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY", {}).items() if v == where["imported_by"]]
            clauses.append(f"aa.ZIMPORTEDBY IN ({','.join('?' * len(codes)) or 'NULL'})")
            args += [int(c) for c in codes]
        if "date_from" in where:
            clauses.append("a.ZDATECREATED >= ?")
            args.append((where["date_from"] - EPOCH_2001).total_seconds())
        if "date_to" in where:
            clauses.append("a.ZDATECREATED <= ?")
            args.append((where["date_to"] - EPOCH_2001).total_seconds())
        if where.get("text"):
            clauses.append("(LOWER(a.ZFILENAME) LIKE ? OR LOWER(aa.ZORIGINALFILENAME) LIKE ?)")
            t = f"%{str(where['text']).lower()}%"
            args += [t, t]
        return " WHERE " + " AND ".join(clauses), args

    def _asset(self, row, names) -> Asset:
        r = dict(zip(names, row))
        g = lambda k: r.get(k)  # noqa: E731
        lat, lon = g("ZASSET.ZLATITUDE"), g("ZASSET.ZLONGITUDE")
        if lat is None or lon is None or lat == -180.0 or lon == -180.0 or (lat == 0 and lon == 0):
            lat = lon = None
        dec = lambda col: ps.decode(self.major, col, g(col))  # noqa: E731
        adj_t = coredata_to_utc(g("ZASSET.ZADJUSTMENTTIMESTAMP"))
        editor = g("ZUNMANAGEDADJUSTMENT.ZEDITORBUNDLEID")
        return Asset(
            pk=g("ZASSET.Z_PK"), uuid=g("ZASSET.ZUUID"), directory=g("ZASSET.ZDIRECTORY"),
            filename=g("ZASSET.ZFILENAME"), original_filename=g("ZADDITIONALASSETATTRIBUTES.ZORIGINALFILENAME"),
            kind=dec("ZASSET.ZKIND"), subtype=dec("ZASSET.ZKINDSUBTYPE"),
            date_created=coredata_to_utc(g("ZASSET.ZDATECREATED")), date_added=coredata_to_utc(g("ZASSET.ZADDEDDATE")),
            date_modified=coredata_to_utc(g("ZASSET.ZMODIFICATIONDATE")),
            tz_name=g("ZADDITIONALASSETATTRIBUTES.ZTIMEZONENAME"),
            tz_offset_s=g("ZADDITIONALASSETATTRIBUTES.ZTIMEZONEOFFSET"),
            exif_timestamp=g("ZADDITIONALASSETATTRIBUTES.ZEXIFTIMESTAMPSTRING"), lat=lat, lon=lon,
            width=g("ZASSET.ZWIDTH"), height=g("ZASSET.ZHEIGHT"),
            original_size=g("ZADDITIONALASSETATTRIBUTES.ZORIGINALFILESIZE"),
            hidden=None if g("ZASSET.ZHIDDEN") is None else bool(g("ZASSET.ZHIDDEN")),
            favorite=None if g("ZASSET.ZFAVORITE") is None else bool(g("ZASSET.ZFAVORITE")),
            trashed=dec("ZASSET.ZTRASHEDSTATE"), trashed_date=coredata_to_utc(g("ZASSET.ZTRASHEDDATE")),
            imported_by=dec("ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY"),
            imported_by_bundle=g("ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBYBUNDLEIDENTIFIER"),
            imported_by_name=g("ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBYDISPLAYNAME"),
            saved_type=dec("ZASSET.ZSAVEDASSETTYPE"),
            syndication=dec("ZASSET.ZSYNDICATIONSTATE") if "ZSYNDICATIONSTATE" in self._cols.get("ZASSET", ()) else None,
            adjusted=bool(adj_t or editor), adjustment_time=adj_t, editor_bundle=editor, library=self.ref.name, raw=r)

    # ---- public
    def count(self, where: dict | None = None) -> int:
        if self.status != "ok":
            return 0
        w, args = self._where(where)
        join = " LEFT JOIN ZADDITIONALASSETATTRIBUTES aa ON aa.ZASSET = a.Z_PK" if w else ""
        return self._con.execute(f"SELECT COUNT(*) FROM ZASSET a{join}{w}", args).fetchone()[0]

    def assets(self, offset: int = 0, limit: int | None = None, where: dict | None = None) -> list[Asset]:
        if self.status != "ok":
            return []
        sql, names = self._select()
        w, args = self._where(where)
        sql += w + " ORDER BY a.Z_PK"
        if limit is not None:
            sql += f" LIMIT {int(limit)} OFFSET {int(offset)}"
        return [self._asset(row, names) for row in self._con.execute(sql, args)]

    def asset_by_pk(self, pk: int) -> Asset | None:
        sql, names = self._select()
        row = self._con.execute(sql + " WHERE a.Z_PK = ?", (pk,)).fetchone()
        return self._asset(row, names) if row else None

    def close(self):
        if self._con:
            self._con.close()


def open_library(c: Container, ref: LibraryRef, case_dir: Path, audit=None, ios: str | None = None) -> PhotosLibrary:
    from .tar_index import container_key
    try:
        key = container_key(c.source)[:12] if Path(c.source).is_file() else "folder"
    except OSError:
        key = "unknown"
    dest = Path(case_dir) / "extractions" / key / ref.name.replace("/", "_")
    try:
        db = copy_out(c, ref.db, dest, audit)
        for side in (ref.wal, ref.shm):
            if side is not None:
                copy_out(c, side, dest, audit)
    except Exception as e:
        return PhotosLibrary(ref, None, "damaged", f"The database could not be copied out: {e}")
    lib = PhotosLibrary(ref, db.local, "ok")
    if db.local.stat().st_size == 0:
        lib.status, lib.message = "damaged", "The database file is empty in this extraction and could not be read."
        return lib
    try:
        con = sqlite3.connect(db.local, check_same_thread=False)
        con.execute("PRAGMA query_only=ON")
        lib.schema = ps.schema_family(con)
        if lib.schema == "pre14":
            con.close()
            lib.status, lib.message = "unsupported_schema", ps.UNSUPPORTED_MESSAGE
            return lib
        if lib.schema != "ios14plus":
            con.close()
            lib.status, lib.message = "damaged", "The database could not be read as a Photos library (no asset table)."
            return lib
        for t in ("ZASSET", "ZADDITIONALASSETATTRIBUTES", "ZUNMANAGEDADJUSTMENT"):
            lib._cols[t] = ps.columns(con, t) if t in ps.tables(con) else set()
        lib.major, lib.version_method = ps.map_major(ios, con)
        lib._con = con
        con.execute("SELECT COUNT(*) FROM ZASSET").fetchone()
    except sqlite3.DatabaseError as e:
        lib.status, lib.message = "damaged", f"The database could not be read ({e})."
    if audit:
        audit.write("library_opened", library=ref.name, member=ref.db.path, status=lib.status,
                    ios_code_table=lib.major, version_method=lib.version_method, copy=str(db.local))
    return lib
