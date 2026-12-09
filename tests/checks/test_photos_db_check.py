from tracelens.core.models import Status, Strength
from tracelens.examine import examine
from tracelens.extraction.container import open_container, copy_out
from tracelens.extraction.locate import find_libraries
from tracelens.extraction.photos_db import open_library
from tests.extraction.iphone_fixture import build_extraction
from tests.extraction.photos_fixture import T_CAPTURE


def _exam(tmp_path, exiftool, corpus, **kw):
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes(), **kw)
    c = open_container(z, tmp_path / "idx")
    ref = [r for r in find_libraries(c) if r.kind == "main"][0]
    lib = open_library(c, ref, tmp_path / "case", ios="17.5.1")
    asset = lib.asset_by_pk(1)
    (m,) = c.find_suffix("DCIM/100APPLE/IMG_0001.JPG")
    cm = copy_out(c, m, tmp_path / "tmp")
    r = examine(cm.local, exiftool, tmp_path, asset=asset, link_method="device_path",
                origin={"container": str(z), "container_key": "k", "member": m.path})
    return r.finding("photos_db")


def test_matching_asset_only_link_finding(tmp_path, exiftool, corpus):
    fs = _exam(tmp_path, exiftool, corpus)
    assert [(f.status, f.strength) for f in fs] == [(Status.CONSISTENT, Strength.WEAK)]
    assert fs[0].title == "Linked to Photos database asset"
    assert fs[0].evidence["imported_by"] == "Native back camera" and fs[0].evidence["method"] == "device_path"


def test_date_differs_with_adjustment(tmp_path, exiftool, corpus):
    fs = _exam(tmp_path, exiftool, corpus, created=T_CAPTURE - 3 * 3600, adjusted=True)
    hit = [f for f in fs if f.title == "Capture date differs from the Photos database"]
    assert hit and hit[0].status == Status.SUSPICIOUS and hit[0].strength == Strength.MODERATE
    assert "records an adjustment" in hit[0].summary


def test_location_differs(tmp_path, exiftool, corpus):
    fs = _exam(tmp_path, exiftool, corpus, lat=59.3473)   # ~2 km north
    hit = [f for f in fs if f.title == "Location differs from the Photos database"]
    assert hit and hit[0].status == Status.SUSPICIOUS and hit[0].evidence["distance_m"] > 1500


def test_no_asset_no_findings(exiftool, corpus, tmp_path):
    assert examine(corpus["camera_jpeg"], exiftool, tmp_path).finding("photos_db") == []
