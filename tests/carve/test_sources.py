import pytest
from tracelens.carve.sources import RawSource, open_source


def test_raw_source_reads(tmp_path):
    p = tmp_path / "disk.img"
    p.write_bytes(bytes(range(256)) * 8)
    s = open_source(str(p))
    assert isinstance(s, RawSource) and s.size == 2048
    assert s.read(10, 3) == bytes([10, 11, 12])
    assert s.read(2040, 100) == bytes(range(248, 256))
    s.close()


def test_ewf_missing_lib_message(tmp_path, monkeypatch):
    import sys
    p = tmp_path / "x.E01"
    p.write_bytes(b"EVF\x09\x0d\x0a\xff\x00")
    monkeypatch.setitem(sys.modules, "pyewf", None)
    with pytest.raises(ImportError, match="E01 support requires libewf-python"):
        open_source(str(p))
