import json
import plistlib
import sqlite3
import subprocess
import sys
from pathlib import Path
import pytest
from tracelens.extraction.container import open_container
from tracelens.extraction.locate import find_libraries, ios_version
from tracelens.extraction import photos_schema as ps
from .fixtures import FILES, make_zip

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def ext(tmp_path):
    files = dict(FILES)
    files["System/Library/CoreServices/SystemVersion.plist"] = plistlib.dumps(
        {"ProductVersion": "17.5.1", "ProductName": "iPhone OS"}, fmt=plistlib.FMT_BINARY)
    files["private/var/mobile/Media/PhotoData/Photos.sqlite-wal"] = b"w"
    return open_container(make_zip(tmp_path / "e.zip", files), tmp_path / "idx")


def test_find_libraries(ext):
    libs = {l.kind: l for l in find_libraries(ext)}
    assert set(libs) == {"main", "syndication"}
    assert libs["main"].media_root == "filesystem1/private/var/mobile/Media/"
    assert libs["main"].wal is not None and libs["main"].shm is None
    assert libs["syndication"].name == "Syndication"
    assert libs["syndication"].media_root.endswith("Syndication.photoslibrary/")


def test_ios_version(ext):
    assert ios_version(ext) == "17.5.1"


def test_codes_json_generated(tmp_path):
    out = tmp_path / "c.json"
    subprocess.run([sys.executable, str(ROOT / "scripts/build_photos_codes.py"), str(ROOT / "vendor/ileapp-ref"),
                    str(out)], check=True)
    db = json.loads(out.read_text())
    assert {"14", "15", "16", "17", "18", "26"} <= set(db) and "iLEAPP" in db["_source"]
    assert db["17"]["ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY"]["1"] == "Native back camera"


def test_decode():
    col = "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY"
    assert ps.decode(17, col, 1) == "Native back camera"
    assert ps.decode(17, col, 4) == "unrecognised value 4"      # StillTesting in the reference
    assert ps.decode(17, col, 99) == "unrecognised value 99"
    assert ps.decode(17, col, None) == "not recorded"


def test_schema_family_and_major(tmp_path):
    old = sqlite3.connect(tmp_path / "old.sqlite")
    old.execute("CREATE TABLE ZGENERICASSET(Z_PK INTEGER)")
    assert ps.schema_family(old) == "pre14"
    new = sqlite3.connect(tmp_path / "new.sqlite")
    new.execute("CREATE TABLE ZASSET(Z_PK INTEGER, ZSYNDICATIONSTATE INTEGER)")
    assert ps.schema_family(new) == "ios14plus"
    assert ps.map_major("17.5.1", new) == (17, "SystemVersion.plist")
    assert ps.map_major("19.1", new) == (18, "SystemVersion.plist")
    assert ps.map_major(None, new) == (15, "inferred from columns")
    plain = sqlite3.connect(tmp_path / "p.sqlite")
    plain.execute("CREATE TABLE ZASSET(Z_PK INTEGER)")
    assert ps.map_major(None, plain) == (14, "inferred from columns")
