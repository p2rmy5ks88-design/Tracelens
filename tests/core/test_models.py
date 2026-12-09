from datetime import datetime, timezone
from pathlib import Path
from tracelens.core.models import (Finding, Status, Strength, Hashes, EvidenceItem, ExamResult)


def _f(status):
    return Finding("x", "t", status, Strength.WEAK, "s")


def test_finding_roundtrip():
    f = Finding("device", "Title", Status.SUSPICIOUS, Strength.STRONG, "sum", "det", {"a": 1})
    assert Finding.from_dict(f.to_dict()) == f


def test_status_severity():
    assert Status.MANIPULATION_INDICATED.severity == 3
    assert Status.NO_DATA.severity == 0
    assert Status.CONSISTENT.severity == 0
    assert Status.NOTE.severity == 1
    assert Status.SUSPICIOUS.severity == 2


def test_attention_count():
    now = datetime.now(timezone.utc)
    item = EvidenceItem(Path("a.jpg"), 1, Hashes("m", "s1", "s2"), "jpeg", "jpg", now, now, now, now)
    r = ExamResult(item, {}, [_f(Status.SUSPICIOUS), _f(Status.SUSPICIOUS), _f(Status.CONSISTENT)], {}, {})
    assert r.attention_count == 2
