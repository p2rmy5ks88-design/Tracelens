from datetime import datetime, timezone
from types import SimpleNamespace
from tracelens.analysis.origin import (parse_quarantine, parse_zone_identifier, name_pattern, origin_findings)
from tracelens.core.models import Status, Strength
from tracelens.metadata.meta import Metadata


def test_parse_quarantine():
    q = parse_quarantine(b"0083;6571a3c0;sharingd;")
    assert q["agent"] == "sharingd" and q["time"] == datetime.fromtimestamp(0x6571a3c0, tz=timezone.utc)


def test_parse_zone_identifier():
    z = parse_zone_identifier("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://x/y.jpg\r\nReferrerUrl=https://x/\r\n")
    assert z == {"ZoneId": "3", "HostUrl": "https://x/y.jpg", "ReferrerUrl": "https://x/"}


def test_name_patterns():
    assert name_pattern("IMG_E1234.JPG") == "edited export from Apple Photos"
    assert name_pattern("IMG_1234 (1).jpg") == "duplicate copy name"
    assert name_pattern("IMG-20240101-WA0005.jpg") == "WhatsApp naming"
    assert name_pattern("Screenshot 2024-01-01 at 10.00.00.png") == "screenshot naming"
    assert name_pattern("IMG_1234.HEIC") is None


def _item(name="IMG_0001.JPG"):
    from pathlib import Path
    return SimpleNamespace(path=Path("/x") / name, detected_type="jpeg", origin=None)


def test_db_import_fields_moderate(tmp_path):
    asset = SimpleNamespace(imported_by="Third party app", imported_by_bundle="net.whatsapp.WhatsApp",
                            imported_by_name="WhatsApp", saved_type="Saved via other source",
                            original_filename="IMG_0001.HEIC", lat=59.3, lon=18.0, syndication=None, library="Photo library")
    fs = origin_findings(tmp_path / "missing.jpg", Metadata({}), asset, _item())
    db = [f for f in fs if "Photos database" in f.summary]
    assert db and db[0].strength == Strength.MODERATE and "net.whatsapp.WhatsApp" in db[0].summary
    conv = [f for f in fs if "converted" in f.title.lower()]
    assert conv and "HEIC" in conv[0].summary
    assert any("GPS" in f.summary for f in fs)   # DB has location, file has none


def test_nothing_found(tmp_path):
    p = tmp_path / "plain.jpg"
    p.write_bytes(b"x")
    fs = origin_findings(p, Metadata({}), None, _item("plain.jpg"))
    assert [f.status for f in fs] == [Status.NO_DATA]
    assert "absence is not evidence" in fs[0].details


def test_examine_has_origin_tab_findings(exiftool, corpus, tmp_path):
    from tracelens.examine import examine
    assert examine(corpus["camera_jpeg"], exiftool, tmp_path).finding("origin")
