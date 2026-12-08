from tracelens.core.models import Status, Strength
from tracelens.checks.timestamps import parse_exif_datetime
from .helpers import run


def _titles(fs):
    return [f.title for f in fs]


def test_parse_variants():
    assert parse_exif_datetime("2026:03:12 14:03:11").hour == 14
    d = parse_exif_datetime("2026:03:12 14:03:11.25+01:00")
    assert d.utcoffset().total_seconds() == 3600 and d.microsecond == 250000
    assert parse_exif_datetime("2026:03:12 13:03:11Z").utcoffset().total_seconds() == 0
    assert parse_exif_datetime("0000:00:00 00:00:00") is None
    assert parse_exif_datetime("garbage") is None


def test_timestamps_camera_consistent(exiftool, corpus, tmp_path):
    fs = run("timestamps", corpus["camera_jpeg"], exiftool, tmp_path)
    assert fs[0].title.startswith("Original capture time")
    assert "2026-03-12T14:03:11+01:00" in fs[0].summary
    assert all(f.status.severity < 2 for f in fs), _titles(fs)
    assert len(fs[0].evidence["timeline"]) >= 4


def test_timestamps_edited_modified_after(exiftool, corpus, tmp_path):
    fs = run("timestamps", corpus["edited_jpeg"], exiftool, tmp_path)
    hit = [f for f in fs if f.title.startswith("Modified")]
    assert hit and hit[0].status == Status.SUSPICIOUS and hit[0].strength == Strength.MODERATE
    assert "1 day" in hit[0].title


def test_gps_time_mismatch(exiftool, corpus, tmp_path):
    fs = run("timestamps", corpus["gpsshift_jpeg"], exiftool, tmp_path)
    assert any(f.title == "GPS time disagrees with camera time" and f.status == Status.SUSPICIOUS for f in fs)


def test_no_dates_stripped(exiftool, corpus, tmp_path):
    fs = run("timestamps", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.NO_DATA


def test_software_photoshop(exiftool, corpus, tmp_path):
    fs = run("software", corpus["edited_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.SUSPICIOUS and fs[0].strength == Strength.STRONG
    assert "Adobe Photoshop" in fs[0].title


def test_software_camera_clean(exiftool, corpus, tmp_path):
    fs = run("software", corpus["camera_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.CONSISTENT and fs[0].strength == Strength.WEAK


def test_gps_present(exiftool, corpus, tmp_path):
    (f,) = run("gps", corpus["camera_jpeg"], exiftool, tmp_path)
    assert f.status == Status.CONSISTENT
    assert abs(f.evidence["lat"] - 59.3293) < 1e-4 and abs(f.evidence["lon"] - 18.0686) < 1e-4
    assert "openstreetmap.org" in f.evidence["osm_url"]


def test_gps_absent(exiftool, corpus, tmp_path):
    (f,) = run("gps", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert f.status == Status.NO_DATA


def test_stripped_note(exiftool, corpus, tmp_path):
    fs = run("stripping", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.NOTE and fs[0].strength == Strength.WEAK


def test_camera_not_stripped(exiftool, corpus, tmp_path):
    fs = run("stripping", corpus["camera_jpeg"], exiftool, tmp_path)
    assert all(f.status == Status.CONSISTENT for f in fs)
