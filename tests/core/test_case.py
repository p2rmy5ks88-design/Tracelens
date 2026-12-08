import json
from tracelens.core.case import Case
from tracelens.examine import examine


def test_case_roundtrip(tmp_path, exiftool, corpus):
    c = Case.create(tmp_path / "case1", "2026-0042", "A. Examiner", "notes")
    r = examine(corpus["camera_jpeg"], exiftool, c.folder, audit=c.audit)
    c.add_result(r)
    c2 = Case.open(tmp_path / "case1")
    assert c2.case_number == "2026-0042" and c2.examiner == "A. Examiner"
    rs = c2.results()
    assert len(rs) == 1 and rs[0].item.hashes == r.item.hashes
    assert [f.to_dict() for f in rs[0].findings] == [f.to_dict() for f in r.findings]
    assert rs[0].metadata["IFD0:Make"] == "Apple"
    assert json.loads((tmp_path / "case1" / "case.json").read_text())["case_number"] == "2026-0042"
    assert any(e["action"] == "case_created" for e in c2.audit.entries())


def test_case_readd_replaces(tmp_path, exiftool, corpus):
    c = Case.create(tmp_path / "c", "1", "x")
    for _ in range(2):
        c.add_result(examine(corpus["camera_jpeg"], exiftool, c.folder))
    assert len(c.results()) == 1


def test_case_keeps_identical_copies_at_different_paths(tmp_path, exiftool, corpus):
    c = Case.create(tmp_path / "dup", "1", "x")
    c.add_result(examine(corpus["camera_jpeg"], exiftool, c.folder))
    c.add_result(examine(corpus["unicode_jpeg"], exiftool, c.folder))
    assert sorted(r.item.path.name for r in c.results()) == ["camera.jpg", "Ölandsresa å.jpg"]
