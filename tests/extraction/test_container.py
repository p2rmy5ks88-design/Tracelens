import hashlib
import os
import tracemalloc
import zipfile
import pytest
from tracelens.core.audit import AuditLog
from tracelens.extraction.container import open_container, copy_out, Member
from .fixtures import FILES, make_zip, make_tar, make_folder, make_ufdr

KINDS = ["zip", "ufdr", "tar", "tgz", "folder"]


def build(kind, tmp_path):
    if kind == "zip":
        return make_zip(tmp_path / "x.zip")
    if kind == "ufdr":
        return make_ufdr(tmp_path / "x.ufdr")
    if kind == "tar":
        return make_tar(tmp_path / "x.tar")
    if kind == "tgz":
        return make_tar(tmp_path / "x.tar.gz", gz=True)
    return make_folder(tmp_path / "ext")


def _fingerprint(p):
    if p.is_dir():
        return sorted((str(x), x.stat().st_mtime_ns, hashlib.sha256(x.read_bytes()).hexdigest())
                      for x in p.rglob("*") if x.is_file())
    return (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)


@pytest.mark.parametrize("kind", KINDS)
def test_lists_and_reads_device_paths(kind, tmp_path):
    src = build(kind, tmp_path)
    before = _fingerprint(src)
    c = open_container(src, tmp_path / "idx")
    assert c.kind == kind
    found = {}
    for k, v in FILES.items():
        (m,) = c.find_suffix(k)
        assert m.path.endswith(k) and m.size == len(v)
        with c.open(m) as f:
            found[k] = f.read()
    assert found == FILES
    c.close()
    assert _fingerprint(src) == before


def test_ufdr_maps_local_path(tmp_path):
    c = open_container(make_ufdr(tmp_path / "r.ufdr"), None)
    paths = {m.path for m in c.members()}
    assert "private/var/mobile/Media/DCIM/100APPLE/IMG_0002.JPG" in paths
    assert not any(p.startswith("files/") for p in paths)


def test_tar_index_reused(tmp_path, monkeypatch):
    src = make_tar(tmp_path / "x.tar")
    open_container(src, tmp_path / "idx").close()
    import tracelens.extraction.tar_index as ti
    monkeypatch.setattr(ti, "build_index", lambda *a, **k: (_ for _ in ()).throw(AssertionError("rebuilt")))
    c = open_container(src, tmp_path / "idx")
    assert len(list(c.members())) == len(FILES)


def test_copy_out_sanitises_and_audits(tmp_path):
    files = {"private/var/mobile/Media/DCIM/a:b?|*.jpg": b"\xff\xd8\xff" + b"1" * 50,
             "private/var/mobile/" + "x" * 300 + "/long.jpg": b"\xff\xd8\xff" + b"2" * 50}
    src = make_zip(tmp_path / "odd.zip", files, prefix="")
    c = open_container(src, None)
    log = AuditLog(tmp_path / "audit.log")
    for m in c.members():
        cm = copy_out(c, m, tmp_path / "out", audit=log)
        assert cm.local.exists() and cm.hashes.sha256 == hashlib.sha256(files[m.path]).hexdigest()
        assert not any(ch in cm.local.name for ch in '<>:"|?*')
        assert len(str(cm.local.relative_to(tmp_path / "out"))) <= 240
    paths = [e["member"] for e in log.entries() if e["action"] == "copied_out"]
    assert sorted(paths) == sorted(files)


def test_cp437_member_name(tmp_path):
    p = tmp_path / "cp.zip"
    with zipfile.ZipFile(p, "w") as z:
        zi = zipfile.ZipInfo("DCIM/Bild_å.jpg")  # python writes utf-8 flag for non-ascii
        z.writestr(zi, b"x")
    c = open_container(p, None)
    assert [m.path for m in c.members()] == ["DCIM/Bild_å.jpg"]


def test_large_zip_listing_memory(tmp_path):
    p = tmp_path / "big.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_STORED) as z:
        for i in range(300_000):
            z.writestr(f"private/var/mobile/Media/DCIM/{i // 1000:03d}APPLE/IMG_{i:06d}.JPG", b"")
    tracemalloc.start()
    c = open_container(p, None)
    n = sum(1 for _ in c.members())
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert n == 300_000 and peak < 128 * 1024 * 1024


def test_origin_roundtrip_and_reverify(tmp_path, exiftool, corpus):
    from tracelens.examine import examine, reverify
    from tracelens.core.models import EvidenceItem
    files = {"private/var/mobile/Media/DCIM/100APPLE/IMG_0003.JPG": corpus["camera_jpeg"].read_bytes()}
    src = make_zip(tmp_path / "e.zip", files, prefix="")
    c = open_container(src, tmp_path / "idx")
    (m,) = c.members()
    cm = copy_out(c, m, tmp_path / "tmpcopy")
    origin = {"container": str(src), "container_key": "k", "member": m.path}
    r = examine(cm.local, exiftool, tmp_path, origin=origin)
    assert r.item.origin == origin
    assert EvidenceItem.from_dict(r.item.to_dict()).origin == origin
    cm.local.unlink()           # bulk mode deletes the temporary copy
    assert reverify(r) is True  # re-read from the container member
