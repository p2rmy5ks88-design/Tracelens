"""Regression tests for the 0.2 final review findings."""
import os
import sqlite3
import struct
import tracemalloc
import zipfile
from pathlib import Path
import pytest

from tracelens.extraction.container import open_container, copy_out
from tracelens.extraction.locate import find_libraries
from tracelens.extraction.photos_db import open_library
from tracelens.metadata.meta import Metadata
from tests.extraction.photos_fixture import make_photos_db

MAIN = "private/var/mobile/Media/PhotoData/Photos.sqlite"


def _folder(root: Path, names):
    db = root / MAIN
    db.parent.mkdir(parents=True)
    make_photos_db(db, [{"pk": i + 1, "file": n} for i, n in enumerate(names)])
    return root


# C1 — two sources in one case must not share copies
def test_two_folders_same_case_not_mixed(tmp_path):
    a = _folder(tmp_path / "A", ["A_1.JPG", "A_2.JPG"])
    b = _folder(tmp_path / "B", ["B_1.JPG"])
    case = tmp_path / "case"
    ca, cb = open_container(a, None), open_container(b, None)
    la = open_library(ca, find_libraries(ca)[0], case)
    lb = open_library(cb, find_libraries(cb)[0], case)
    assert [x.filename for x in lb.assets()] == ["B_1.JPG"]
    assert [x.filename for x in la.assets()] == ["A_1.JPG", "A_2.JPG"]
    assert la.copy != lb.copy


def test_copy_out_never_overwrites_different_content(tmp_path):
    z1, z2 = tmp_path / "1.zip", tmp_path / "2.zip"
    for z, data in ((z1, b"\xff\xd8one"), (z2, b"\xff\xd8two")):
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("DCIM/IMG_0001.JPG", data)
    c1, c2 = open_container(z1, tmp_path / "i"), open_container(z2, tmp_path / "i")
    m1, = c1.members()
    m2, = c2.members()
    x = copy_out(c1, m1, tmp_path / "out")
    y = copy_out(c2, m2, tmp_path / "out")
    assert x.local != y.local and x.local.read_bytes() == b"\xff\xd8one" and y.local.read_bytes() == b"\xff\xd8two"


# C2 — UFDR report.xml must be streamed
def test_ufdr_large_report_memory(tmp_path):
    p = tmp_path / "big.ufdr"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("report.xml", "w") as f:
            f.write(b'<?xml version="1.0"?><project xmlns="http://pa.cellebrite.com/report/2.0"><decodedData>')
            chat = (b'<model type="Chat"><field name="Body"><value>' + b"x" * 200 + b"</value></field></model>")
            for _ in range(60000):
                f.write(chat)
            f.write(b"</decodedData><taggedFiles>")
            for i in range(30000):
                f.write(f'<file fs="Dump" path="/private/var/mobile/Media/DCIM/100APPLE/IMG_{i:05d}.JPG" id="{i}">'
                        f'<metadata section="File"><item name="Local Path"><![CDATA[files\\Image\\{i:05d}.jpg]]></item>'
                        f'</metadata></file>'.encode())
            f.write(b"</taggedFiles></project>")
        z.writestr("files/Image/00007.jpg", b"\xff\xd8x")
    tracemalloc.start()
    c = open_container(p, tmp_path / "idx")
    found = c.find_suffix("DCIM/100APPLE/IMG_00007.JPG")
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(found) == 1 and peak < 64 * 1024 * 1024


# C3 — dangling symlinks in unpacked extractions
def test_dangling_symlink_folder(tmp_path):
    root = _folder(tmp_path / "ext", ["X.JPG"])
    os.symlink("/nonexistent/target", root / "private/var/mobile/broken")
    c = open_container(root, None)
    assert find_libraries(c)


# I2 — encrypted and corrupt ZIP entries
def _set_flag_bit0(path: Path):
    data = bytearray(path.read_bytes())
    for sig in (b"PK\x03\x04", b"PK\x01\x02"):
        i = data.find(sig)
        off = i + (6 if sig == b"PK\x03\x04" else 8)
        flags = struct.unpack_from("<H", data, off)[0] | 1
        struct.pack_into("<H", data, off, flags)
    path.write_bytes(bytes(data))


def test_encrypted_entry_refused(tmp_path):
    p = tmp_path / "enc.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("DCIM/a.jpg", b"\xff\xd8" + b"y" * 100)
    _set_flag_bit0(p)
    c = open_container(p, tmp_path / "i")
    m, = c.members()
    with pytest.raises(IOError, match="encrypted"):
        copy_out(c, m, tmp_path / "o")


def test_crc_mismatch_detected(tmp_path):
    p = tmp_path / "crc.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_STORED) as z:
        z.writestr("DCIM/a.jpg", b"\xff\xd8" + b"z" * 100)
    data = bytearray(p.read_bytes())
    data[30 + len("DCIM/a.jpg") + 50] ^= 0xFF
    p.write_bytes(bytes(data))
    c = open_container(p, tmp_path / "i")
    m, = c.members()
    with pytest.raises(IOError, match="CRC"):
        copy_out(c, m, tmp_path / "o")


# I2b — a library that fails while linking is reported, others still listed
def test_link_failure_marks_damaged(tmp_path, monkeypatch):
    from tracelens.extraction import open_all
    import tracelens.extraction.link as L
    root = _folder(tmp_path / "ext", ["X.JPG"])
    monkeypatch.setattr(L, "link_library", lambda *a: (_ for _ in ()).throw(sqlite3.DatabaseError("malformed")))
    c = open_container(root, None)
    libs = open_all(c, tmp_path / "case", None, None)
    assert libs and libs[0][1].status == "damaged" and "malformed" in libs[0][1].message


# I3 — editing app column
def test_editor_bundle_from_additional_attributes(tmp_path):
    root = tmp_path / "ext"
    db = root / MAIN
    db.parent.mkdir(parents=True)
    make_photos_db(db, [{"pk": 1, "file": "A.JPG", "editor": "com.apple.mobileslideshow"}])
    cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(ZADDITIONALASSETATTRIBUTES)")}
    assert "ZEDITORBUNDLEID" in cols
    c = open_container(root, None)
    a, = open_library(c, find_libraries(c)[0], tmp_path / "case").assets()
    assert a.editor_bundle == "com.apple.mobileslideshow" and a.adjusted


# I4 — TAR names keep leading dots
def test_tar_keeps_dot_names(tmp_path):
    from tests.extraction.fixtures import make_tar
    p = make_tar(tmp_path / "x.tar", {".fseventsd/x": b"1", "./private/var/a": b"2"})
    names = sorted(m.path for m in open_container(p, tmp_path / "i").members())
    assert names == [".fseventsd/x", "private/var/a"]


# I5 — a slightly old GPS fix is not "date edited"
def test_gps_30s_old_is_stale_not_edited():
    from tracelens.analysis.time_explain import explain
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 14:03:41", "ExifIFD:OffsetTimeOriginal": "+01:00",
         "XMP-xmp:CreateDate": "2026:03:12 14:03:41", "Composite:GPSDateTime": "2026:03:12 13:03:11Z",
         "GPS:GPSTimeStamp": "13:03:11", "GPS:GPSHPositioningError": 5,
         "Composite:GPSLatitude": 59.33, "Composite:GPSLongitude": 18.07}
    keys = [h.key for h in explain(Metadata(m), [])]
    assert keys and keys[0] == "stale_gps" and "date_edited" not in keys


# I6 — a shifted near-duplicate is not "same framing with edits"
def test_shifted_frame_not_same_framing():
    from tracelens.compare.align import align
    from tests.compare.helpers import scene
    a = scene(301, 1600, 1200)
    b = a.crop((24, 18, 1600, 1200)).resize((1600, 1200))   # 1.5 % shift + rescale (burst-like)
    r = align(a, b)
    assert r is None or not (r.x == 0 and r.y == 0 and r.w == 1600)


# I7 — no indicators: do not claim which file is the copy
def test_copy_direction_undetermined(tmp_path, exiftool):
    from tracelens.compare.relate import compare_images
    from tests.compare.helpers import scene
    im = scene(302)
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    im.save(a, quality=90)
    im.save(b, quality=90, subsampling=0)
    c = compare_images(a, b, exiftool, tmp_path)
    s = " ".join(f.summary for f in c.findings)
    assert "could not be determined" in s and "appears to be" not in s


# I8 — container items use the member's recorded time, not the examiner's copy time
def test_container_item_uses_member_time(tmp_path, exiftool, corpus):
    from tracelens.examine import examine
    origin = {"container": "x.zip", "container_key": "k", "member": "DCIM/a.jpg",
              "member_mtime": "2026-03-12T13:10:00+00:00"}
    p = tmp_path / "a.jpg"
    p.write_bytes(corpus["camera_jpeg"].read_bytes())
    r = examine(p, exiftool, tmp_path, origin=origin)
    text = " ".join(" ".join(f.evidence.get("support", [])) for f in r.finding("time_explain"))
    assert "File system modified" not in text


# I1 — reverify uses the recorded index folder and survives a bad deflate stream
def test_reverify_bad_deflate_returns_false(tmp_path, exiftool, corpus):
    from tracelens.examine import examine, reverify
    p = tmp_path / "d.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("DCIM/a.jpg", corpus["camera_jpeg"].read_bytes())
    c = open_container(p, tmp_path / "idx")
    m, = c.members()
    cm = copy_out(c, m, tmp_path / "o")
    r = examine(cm.local, exiftool, tmp_path, origin={"container": str(p), "container_key": "k", "member": m.path,
                                                      "index_dir": str(tmp_path / "idx")})
    data = bytearray(p.read_bytes())
    data[200:400] = os.urandom(200)
    p.write_bytes(bytes(data))
    assert reverify(r) is False


# I9 — a failing member does not stop a bulk run; failures are listed and audited; temp folder is unique
def test_bulk_run_continues_after_failure(tmp_path, exiftool, corpus, monkeypatch):
    from tracelens.extraction import bulk
    from tracelens.extraction.link import Link
    p = tmp_path / "e.zip"
    jpg = corpus["camera_jpeg"].read_bytes()
    with zipfile.ZipFile(p, "w") as z:
        for n in ("a", "b", "c"):
            z.writestr(f"DCIM/{n}.jpg", jpg)
    c = open_container(p, tmp_path / "idx")
    links = [Link(asset=None, member=m, status="present", method="device_path") for m in c.members()]
    real = bulk.copy_out
    seen_dirs = set()

    def flaky(c_, m, d, *a):
        seen_dirs.add(Path(d))
        if m.path.endswith("b.jpg"):
            raise IOError("CRC-32 mismatch")
        return real(c_, m, d, *a)
    monkeypatch.setattr(bulk, "copy_out", flaky)

    class Audit:
        rows = []
        def write(self, ev, **kw): self.rows.append((ev, kw))
    au = Audit()
    results, errors = bulk.examine_links(c, links, exiftool, tmp_path / "work", audit=au)
    assert len(results) == 2 and [e.member for e in errors] == ["DCIM/b.jpg"] and "CRC" in errors[0].error
    assert any(ev == "examine_failed" for ev, _ in au.rows)
    d, = seen_dirs
    assert d.name != "tmp_assets" and not d.exists()


# I12 — the extraction summary belongs to the extraction the results came from, and carries its hash
def test_summary_matches_results_extraction():
    from tracelens.report.sections import pick_summary
    sums = {"/x/A.zip": {"source": "/x/A.zip"}, "/x/B.zip": {"source": "/x/B.zip"}}
    class R:
        def __init__(self, c): self.item = type("I", (), {"origin": {"container": c} if c else None})()
    assert pick_summary(sums, [R("/x/A.zip"), R(None)])["source"] == "/x/A.zip"
    assert pick_summary(sums, [R("/x/A.zip"), R("/x/B.zip")]) is None


def test_zip_member_naive_time_does_not_break_explanations():
    from datetime import datetime
    from tracelens.analysis.time_explain import explain
    m = {"ExifIFD:DateTimeOriginal": "2026:03:12 14:03:41", "ExifIFD:OffsetTimeOriginal": "+01:00"}
    explain(Metadata(m), [], fs_times={"Modified (recorded in container)": datetime(2026, 3, 12, 15, 0)})
