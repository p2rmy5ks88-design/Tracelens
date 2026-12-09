import shutil
from tracelens.core.models import Status, Strength
from .helpers import run


def test_integrity_records_hashes(exiftool, corpus, tmp_path):
    (f,) = run("integrity", corpus["camera_jpeg"], exiftool, tmp_path)
    assert f.status == Status.CONSISTENT and f.strength == Strength.STRONG
    assert len(f.evidence["sha256"]) == 64 and f.evidence["size"] > 0


def test_appended_zip_detected(exiftool, corpus, tmp_path):
    fs = run("structure", corpus["appended_jpeg"], exiftool, tmp_path)
    hit = [f for f in fs if f.title == "Data found after end of image"]
    assert hit and hit[0].status == Status.SUSPICIOUS and hit[0].strength == Strength.STRONG
    assert hit[0].evidence["trailing_type"] == "zip"
    assert hit[0].evidence["length"] == 404


def test_camera_structure_ok(exiftool, corpus, tmp_path):
    fs = run("structure", corpus["camera_jpeg"], exiftool, tmp_path)
    assert [f.status for f in fs] == [Status.CONSISTENT]


def test_truncated(exiftool, corpus, tmp_path):
    fs = run("structure", corpus["truncated_jpeg"], exiftool, tmp_path)
    assert any(f.status == Status.NOTE and "truncated" in f.title for f in fs)


def test_extension_mismatch(exiftool, corpus, tmp_path):
    p = tmp_path / "really_png.jpg"
    shutil.copy(corpus["png_file"], p)
    fs = run("structure", p, exiftool, tmp_path)
    assert any(f.title == "File extension does not match content" and f.status == Status.SUSPICIOUS for f in fs)


def test_jpeg_extension_variants_ok(exiftool, corpus, tmp_path):
    p = tmp_path / "x.JPEG"
    shutil.copy(corpus["camera_jpeg"], p)
    fs = run("structure", p, exiftool, tmp_path)
    assert all(f.title != "File extension does not match content" for f in fs)


def test_device_identified(exiftool, corpus, tmp_path):
    fs = run("device", corpus["camera_jpeg"], exiftool, tmp_path)
    main = fs[0]
    assert main.status == Status.CONSISTENT and "Apple iPhone 15 Pro" in main.summary
    assert main.evidence["lens"].startswith("iPhone 15 Pro")


def test_device_maker_notes_missing(exiftool, corpus, tmp_path):
    fs = run("device", corpus["camera_jpeg"], exiftool, tmp_path)
    assert any(f.status == Status.NOTE and "Maker notes missing" in f.title for f in fs)


def test_device_none_for_stripped(exiftool, corpus, tmp_path):
    fs = run("device", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert [f.status for f in fs] == [Status.NO_DATA]
