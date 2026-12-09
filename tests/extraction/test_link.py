from pathlib import Path
import pytest
from tracelens.extraction.container import open_container
from tracelens.extraction.locate import find_libraries
from tracelens.extraction.photos_db import open_library
from tracelens.extraction.link import link_library, link_by_name_size, link_manually
from .photos_fixture import make_photos_db

MEDIA = "private/var/mobile/Media/"


def _build(tmp_path, assets, files):
    root = tmp_path / "ext"
    db = root / MEDIA / "PhotoData/Photos.sqlite"
    db.parent.mkdir(parents=True)
    make_photos_db(db, assets)
    for k, v in files.items():
        p = root / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(v)
    c = open_container(root, None)
    ref = find_libraries(c)[0]
    return c, ref, open_library(c, ref, tmp_path / "case", ios="17.0")


def test_present_missing_orphan_and_related(tmp_path):
    files = {
        MEDIA + "DCIM/100APPLE/IMG_0001.HEIC": b"a" * 10,
        MEDIA + "DCIM/100APPLE/IMG_0001.MOV": b"live",          # Live Photo pair
        MEDIA + "DCIM/100APPLE/IMG_E0001.JPG": b"edited",       # edited export
        MEDIA + "PhotoData/Mutations/DCIM/100APPLE/IMG_0001/Adjustments/FullSizeRender.jpg": b"render",
        MEDIA + "DCIM/100APPLE/IMG_0009.JPG": b"orphan",
    }
    assets = [{"pk": 1, "file": "IMG_0001.HEIC"}, {"pk": 2, "file": "IMG_0002.HEIC"}]
    c, ref, lib = _build(tmp_path, assets, files)
    rep = link_library(c, lib, ref)
    by = {l.asset.filename: l for l in rep.links if l.asset}
    assert by["IMG_0001.HEIC"].status == "present" and by["IMG_0001.HEIC"].method == "device_path"
    rel = {Path(m.path).name for m in by["IMG_0001.HEIC"].related}
    assert rel == {"IMG_0001.MOV", "IMG_E0001.JPG", "FullSizeRender.jpg"}
    assert by["IMG_0002.HEIC"].status == "missing"
    assert [Path(m.path).name for m in rep.orphans] == ["IMG_0009.JPG"]
    assert rep.counts == {"present": 1, "missing": 1, "orphan": 1}


def test_name_size_unique(tmp_path):
    c, ref, lib = _build(tmp_path, [{"pk": 1, "file": "IMG_0001.HEIC", "orig_name": "IMG_0001.HEIC",
                                     "orig_size": 7}], {})
    f = tmp_path / "export" / "img_0001.heic"
    f.parent.mkdir()
    f.write_bytes(b"x" * 7)
    links, ambiguous = link_by_name_size(lib, [f])
    assert len(links) == 1 and links[0].method == "name_size" and not ambiguous


def test_name_size_ambiguous_and_size_mismatch(tmp_path):
    assets = [{"pk": 1, "file": "IMG_0001.HEIC", "dir": "DCIM/100APPLE", "orig_size": 7},
              {"pk": 2, "file": "IMG_0001.HEIC", "dir": "DCIM/101APPLE", "orig_size": 7},
              {"pk": 3, "file": "IMG_0005.HEIC", "orig_size": 99}]
    c, ref, lib = _build(tmp_path, assets, {})
    d = tmp_path / "export"
    d.mkdir()
    a = d / "IMG_0001.HEIC"
    a.write_bytes(b"x" * 7)
    b = d / "IMG_0005.HEIC"
    b.write_bytes(b"x" * 7)
    links, ambiguous = link_by_name_size(lib, [a, b])
    assert links == []
    assert [(p.name, sorted(x.pk for x in cands)) for p, cands in ambiguous] == [("IMG_0001.HEIC", [1, 2])]


def test_manual(tmp_path):
    c, ref, lib = _build(tmp_path, [{"pk": 1, "file": "IMG_0001.HEIC"}], {})
    l = link_manually(lib.asset_by_pk(1), tmp_path / "x.jpg")
    assert l.method == "examiner" and l.status == "present"


def test_link_large_library_fast(tmp_path):
    import time
    n = 20000
    assets = [{"pk": i + 1, "file": f"IMG_{i:05d}.HEIC", "dir": f"DCIM/{100 + i // 1000}APPLE"} for i in range(n)]
    files = {}
    for i in range(0, n, 2):
        files[f"{MEDIA}DCIM/{100 + i // 1000}APPLE/IMG_{i:05d}.HEIC"] = b"x"
        files[f"{MEDIA}PhotoData/Mutations/DCIM/{100 + i // 1000}APPLE/IMG_{i:05d}/Adjustments/FullSizeRender.jpg"] = b"r"
    c, ref, lib = _build(tmp_path, assets, files)
    t = time.time()
    rep = link_library(c, lib, ref)
    assert time.time() - t < 15
    assert rep.counts == {"present": n // 2, "missing": n // 2, "orphan": 0}
