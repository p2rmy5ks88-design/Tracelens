from datetime import datetime, timezone, timedelta
from tracelens.analysis.time_explain import explain
from tracelens.core.models import Strength
from tracelens.metadata.meta import Metadata

MOTIVATING = {"ExifIFD:DateTimeOriginal": "2025:10:22 17:54:00", "ExifIFD:OffsetTimeOriginal": "+02:00",
              "Composite:GPSDateTime": "2025:10:22 12:54:44Z", "XMP-xmp:CreateDate": "2025:10:22 14:54:46",
              "XMP-photoshop:DateCreated": "2025:10:22 14:54:46", "GPS:GPSTimeStamp": "12:54:44",
              "GPS:GPSHPositioningError": 5, "Composite:GPSLatitude": 59.33, "Composite:GPSLongitude": 18.07}


def keys(hs):
    return [h.key for h in hs]


def test_motivating_example_date_edited_first():
    hs = explain(Metadata(MOTIVATING), [])
    first = hs[0]
    assert first.key == "date_edited" and first.strength == Strength.STRONG
    text = " ".join(first.support)
    assert "GPS" in text and "XMP" in text and ":00" in text
    assert first.title == "Possible explanation: capture date edited after capture"
    clock = [h for h in hs if h.key == "clock_wrong"]
    assert not clock or any("XMP" in a for a in clock[0].against)


def test_camera_clock_two_hours_off():
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 16:03:11", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "XMP-xmp:CreateDate": "2026:03:12 16:03:11", "Composite:GPSDateTime": "2026:03:12 13:03:11Z",
         "GPS:GPSTimeStamp": "13:03:11"}
    assert explain(Metadata(m), [])[0].key == "clock_wrong"


def test_stale_gps():
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 14:03:11", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "XMP-xmp:CreateDate": "2026:03:12 14:03:11", "Composite:GPSDateTime": "2026:03:12 12:23:11Z",
         "GPS:GPSTimeStamp": "12:23:11"}
    assert explain(Metadata(m), [])[0].key == "stale_gps"


def test_gps_added_later():
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 14:03:11", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "XMP-exif:GPSLatitude": 59.33, "XMP-exif:GPSLongitude": 18.07,
         "Composite:GPSLatitude": 59.33, "Composite:GPSLongitude": 18.07}
    hs = explain(Metadata(m), [])
    assert hs[0].key == "gps_added"


def test_time_zone_wrong_for_location():
    m = {"ExifIFD:DateTimeOriginal": "2026:07:12 14:03:11", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "Composite:GPSLatitude": 59.3293, "Composite:GPSLongitude": 18.0686, "GPS:GPSTimeStamp": "12:03:11",
         "GPS:GPSHPositioningError": 5, "Composite:GPSDateTime": "2026:07:12 12:03:11Z"}
    assert "tz_wrong_for_location" in keys(explain(Metadata(m), []))


def test_transferred_present_but_not_first_with_conflict():
    cap = datetime(2025, 10, 22, 15, 54, tzinfo=timezone.utc)
    hs = explain(Metadata(MOTIVATING), [], fs_times={"File system modified": cap + timedelta(days=3)})
    assert "transferred" in keys(hs) and hs[0].key == "date_edited"


def test_consistent_file_has_no_hypotheses():
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 14:03:11", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "XMP-xmp:CreateDate": "2026:03:12 14:03:11", "Composite:GPSDateTime": "2026:03:12 13:03:12Z",
         "GPS:GPSTimeStamp": "13:03:12", "GPS:GPSHPositioningError": 5,
         "Composite:GPSLatitude": 59.33, "Composite:GPSLongitude": 18.07}
    assert explain(Metadata(m), []) == []


def test_examine_adds_explanation_findings(exiftool, corpus, tmp_path):
    from tracelens.examine import examine
    r = examine(corpus["gpsshift_jpeg"], exiftool, tmp_path)
    fs = r.finding("time_explain")
    assert fs and fs[0].title.startswith("Possible explanation:") and "Supports:" in fs[0].details
