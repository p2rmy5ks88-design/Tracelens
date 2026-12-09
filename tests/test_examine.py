import hashlib
import os
from tracelens.core.audit import AuditLog
from tracelens.examine import examine, reverify


def test_examine_camera(exiftool, corpus, tmp_path):
    r = examine(corpus["camera_jpeg"], exiftool, tmp_path)
    assert r.findings and r.metadata["IFD0:Make"] == "Apple"
    assert r.tool_versions["ExifTool"] == "13.64"
    assert reverify(r)


def test_original_untouched(exiftool, corpus, tmp_path):
    p = corpus["edited_jpeg"]
    before = (hashlib.sha256(p.read_bytes()).hexdigest(), os.stat(p).st_mtime_ns)
    examine(p, exiftool, tmp_path)
    after = (hashlib.sha256(p.read_bytes()).hexdigest(), os.stat(p).st_mtime_ns)
    assert before == after


def test_examine_empty_file_no_crash(exiftool, corpus, tmp_path):
    r = examine(corpus["empty_file"], exiftool, tmp_path)
    assert r.item.size == 0 and r.findings


def test_examine_truncated_no_crash(exiftool, corpus, tmp_path):
    r = examine(corpus["truncated_jpeg"], exiftool, tmp_path)
    assert r.findings


def test_audit_written(exiftool, corpus, tmp_path):
    log = AuditLog(tmp_path / "audit.log")
    r = examine(corpus["camera_jpeg"], exiftool, tmp_path, audit=log)
    acts = [e["action"] for e in log.entries()]
    assert acts == ["intake", "examined"]
    assert log.entries()[1]["sha256"] == r.item.hashes.sha256


def test_no_check_crashes_on_corpus(exiftool, corpus, tmp_path):
    """A check that raises is reported as 'Check could not complete' — that must never happen on normal files."""
    for key in ("camera_jpeg", "edited_jpeg", "stripped_jpeg", "png_file", "double_jpeg", "single_jpeg",
                "appended_jpeg", "gpsshift_jpeg", "unicode_jpeg"):
        r = examine(corpus[key], exiftool, tmp_path)
        bad = [f.title for f in r.findings if f.title.startswith("Check could not complete")]
        assert not bad, (key, bad)
