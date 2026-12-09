import hashlib
import shutil
from datetime import datetime, timezone
import pytest
from tracelens.extraction.container import open_container
from tracelens.extraction.locate import find_libraries
from tracelens.extraction.photos_db import open_library, coredata_to_utc, display
from .fixtures import make_folder
from .photos_fixture import make_photos_db, T_CAPTURE

MAIN = "private/var/mobile/Media/PhotoData/Photos.sqlite"


def _ext(tmp_path, assets, wal_assets=None, extra=None):
    root = tmp_path / "ext"
    db = root / MAIN
    db.parent.mkdir(parents=True)
    con = make_photos_db(db, assets, wal_assets)
    for k, v in (extra or {}).items():
        p = root / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(v)
    return root, con


def _hashes(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (root / MAIN).parent.iterdir()}


def test_wal_rows_visible_and_originals_unchanged(tmp_path):
    root, con = _ext(tmp_path, [{"pk": 1, "file": "IMG_0001.HEIC"}], [{"pk": 2, "file": "IMG_0002.HEIC"}])
    assert (root / (MAIN + "-wal")).exists()
    snapshot = tmp_path / "snap"
    shutil.copytree(root, snapshot)        # freeze db + wal as an extraction would
    con.close()
    before = _hashes(snapshot)
    c = open_container(snapshot, tmp_path / "idx")
    (ref,) = find_libraries(c)
    lib = open_library(c, ref, tmp_path / "case", ios="17.5")
    assert lib.status == "ok" and lib.count() == 2
    assert {a.filename for a in lib.assets()} == {"IMG_0001.HEIC", "IMG_0002.HEIC"}
    assert _hashes(snapshot) == before
    assert lib.major == 17 and lib.version_method == "SystemVersion.plist"


def test_coredata_time():
    assert coredata_to_utc(0) is None and coredata_to_utc(None) is None
    assert coredata_to_utc(6.0e8) == datetime(2020, 1, 6, 10, 40, tzinfo=timezone.utc)


def test_fields_decoded(tmp_path):
    root, _ = _ext(tmp_path, [{"pk": 1, "file": "IMG_0001.HEIC", "lat": 59.3293, "lon": 18.0686,
                               "imported_by": 1, "editor": "com.apple.mobileslideshow", "adjusted_at": T_CAPTURE + 60}])
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case", ios="17.1")
    (a,) = lib.assets()
    assert a.imported_by == "Native back camera" and a.kind == "Photo" and a.trashed == "Asset not in trash recently deleted"
    assert a.date_created == datetime(2026, 3, 12, 13, 3, 11, tzinfo=timezone.utc)
    assert a.tz_offset_s == 3600 and abs(a.lat - 59.3293) < 1e-6
    assert a.adjusted and a.editor_bundle == "com.apple.mobileslideshow"


def test_sentinel_and_nulls(tmp_path):
    root, _ = _ext(tmp_path, [{"pk": 1, "file": None, "dir": None, "created": None}])
    c = open_container(root, None)
    (a,) = open_library(c, find_libraries(c)[0], tmp_path / "case").assets()
    assert a.lat is None and a.lon is None and a.date_created is None and a.filename is None
    assert display(a.filename) == "not recorded" and display(a.date_created) == "not recorded"


def test_pre14_unsupported(tmp_path):
    import sqlite3
    root = tmp_path / "ext"
    db = root / MAIN
    db.parent.mkdir(parents=True)
    sqlite3.connect(db).execute("CREATE TABLE ZGENERICASSET(Z_PK INTEGER)")
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case")
    assert lib.status == "unsupported_schema"
    assert lib.message == "Photos.sqlite schema older than iOS 14 — not supported"


def test_damaged_db(tmp_path):
    root = tmp_path / "ext"
    db = root / MAIN
    db.parent.mkdir(parents=True)
    db.write_bytes(b"SQLite format 3\x00" + b"\xde\xad" * 600)
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case")
    assert lib.status == "damaged" and "could not be read" in lib.message


def test_zero_byte_db(tmp_path):
    root = tmp_path / "ext"
    db = root / MAIN
    db.parent.mkdir(parents=True)
    db.write_bytes(b"")
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case")
    assert lib.status == "damaged"


def test_filter(tmp_path):
    root, _ = _ext(tmp_path, [{"pk": 1, "file": "A.HEIC", "imported_by": 1},
                              {"pk": 2, "file": "B.JPG", "imported_by": 3, "trashed": 1}])
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case", ios="17.0")
    assert [a.filename for a in lib.assets(where={"imported_by": "Native back camera"})] == ["A.HEIC"]
    assert [a.filename for a in lib.assets(where={"trashed": True})] == ["B.JPG"]
    assert [a.filename for a in lib.assets(where={"text": "b.jpg"})] == ["B.JPG"]
    assert lib.asset_by_pk(2).filename == "B.JPG"
