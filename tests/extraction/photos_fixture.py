"""iOS-17-shaped Photos.sqlite fixture. Table/column names follow iLEAPP's Ph097 iOS 17 reference query."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE ZASSET (Z_PK INTEGER PRIMARY KEY, ZUUID TEXT, ZDIRECTORY TEXT, ZFILENAME TEXT, ZKIND INTEGER,
  ZKINDSUBTYPE INTEGER, ZDATECREATED REAL, ZADDEDDATE REAL, ZMODIFICATIONDATE REAL, ZLATITUDE REAL, ZLONGITUDE REAL,
  ZWIDTH INTEGER, ZHEIGHT INTEGER, ZHIDDEN INTEGER, ZFAVORITE INTEGER, ZTRASHEDSTATE INTEGER, ZTRASHEDDATE REAL,
  ZSAVEDASSETTYPE INTEGER, ZSYNDICATIONSTATE INTEGER, ZADJUSTMENTTIMESTAMP REAL, ZADDITIONALATTRIBUTES INTEGER,
  ZEXTENDEDATTRIBUTES INTEGER);
CREATE TABLE ZADDITIONALASSETATTRIBUTES (Z_PK INTEGER PRIMARY KEY, ZASSET INTEGER, ZORIGINALFILENAME TEXT,
  ZTIMEZONENAME TEXT, ZTIMEZONEOFFSET INTEGER, ZEXIFTIMESTAMPSTRING TEXT, ZORIGINALFILESIZE INTEGER,
  ZIMPORTEDBY INTEGER, ZIMPORTEDBYBUNDLEIDENTIFIER TEXT, ZIMPORTEDBYDISPLAYNAME TEXT, ZUNMANAGEDADJUSTMENT INTEGER,
  ZEDITORBUNDLEID TEXT);
CREATE TABLE ZUNMANAGEDADJUSTMENT (Z_PK INTEGER PRIMARY KEY, ZADJUSTMENTFORMATIDENTIFIER TEXT, ZADJUSTMENTTIMESTAMP REAL);
CREATE TABLE ZEXTENDEDATTRIBUTES (Z_PK INTEGER PRIMARY KEY, ZCAMERAMAKE TEXT, ZCAMERAMODEL TEXT);
"""

# Core Data seconds since 2001-01-01: 2026-03-12 13:03:11 UTC
T_CAPTURE = 795013391.0


def make_photos_db(path: Path, assets: list[dict], wal_assets: list[dict] | None = None) -> Path:
    """Create Photos.sqlite; rows in wal_assets are committed in WAL mode and left un-checkpointed."""
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    _insert(con, assets)
    con.commit()
    if wal_assets:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        _insert(con, wal_assets)
        con.commit()
        # keep the connection open while the caller copies db + wal (simulates a live phone)
        return con
    con.close()
    return None


def _insert(con, assets):
    for a in assets:
        pk = a["pk"]
        con.execute("INSERT INTO ZASSET VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            pk, a.get("uuid", f"UUID-{pk}"), a.get("dir", "DCIM/100APPLE"), a.get("file"), a.get("kind", 0),
            a.get("subtype", 0), a.get("created", T_CAPTURE), a.get("added", T_CAPTURE + 5), a.get("modified"),
            a.get("lat", -180.0), a.get("lon", -180.0), 4032, 3024, a.get("hidden", 0), 0, a.get("trashed", 0),
            None, a.get("saved", 3), a.get("synd", 0), a.get("adjusted_at"), pk, None))
        con.execute("INSERT INTO ZADDITIONALASSETATTRIBUTES VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            pk, pk, a.get("orig_name", a.get("file")), a.get("tz", "Europe/Stockholm"), a.get("tzoff", 3600),
            a.get("exif_ts"), a.get("orig_size"), a.get("imported_by", 1), a.get("bundle"), a.get("bundle_name"),
            pk if a.get("editor") else None, a.get("editor")))
        if a.get("editor"):
            con.execute("INSERT INTO ZUNMANAGEDADJUSTMENT VALUES (?,?,?)", (pk, "com.apple.photo", a.get("adjusted_at")))
