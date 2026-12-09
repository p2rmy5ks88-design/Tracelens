import json
from tracelens.core.audit import AuditLog


def test_audit_append_only(tmp_path):
    p = tmp_path / "audit.log"
    log = AuditLog(p)
    log.write("intake", file="a.jpg")
    first = p.read_text().splitlines()[0]
    log.write("examined", file="a.jpg", findings=3)
    lines = p.read_text().splitlines()
    assert len(lines) == 2 and lines[0] == first
    e = json.loads(lines[1])
    assert e["action"] == "examined" and e["findings"] == 3 and "ts" in e and "tool_version" in e
    assert [x["action"] for x in log.entries()] == ["intake", "examined"]
