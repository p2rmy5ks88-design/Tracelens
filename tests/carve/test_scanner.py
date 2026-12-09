import csv
import hashlib
import os
import threading
import tracemalloc
import pytest
from tracelens.carve.scanner import carve
from tracelens.carve.sources import RawSource
from .helpers import img_bytes, heic_bytes


def _pad(b, align=512):
    return b + os.urandom((-len(b)) % align)


@pytest.fixture
def disk(tmp_path, corpus):
    files = [corpus["camera_jpeg"].read_bytes(), img_bytes("PNG"), img_bytes("GIF"),
             corpus["edited_jpeg"].read_bytes(), img_bytes("TIFF"), img_bytes("WEBP"), heic_bytes(),
             img_bytes("BMP")]
    blob = bytearray(os.urandom(4096))
    for f in files:
        blob += _pad(f)
        blob += os.urandom(512 * 3)
    p = tmp_path / "disk.img"
    p.write_bytes(bytes(blob))
    return p, {hashlib.sha256(f).hexdigest() for f in files}


def test_carve_synthetic_disk(disk, tmp_path):
    img, hashes = disk
    out = tmp_path / "out"
    src = RawSource(img)
    found = carve(src, out)
    src.close()
    assert {f.sha256 for f in found} >= hashes
    assert all(f.complete for f in found if f.sha256 in hashes)
    assert (out / "recovery.csv").exists()
    rows = list(csv.DictReader(open(out / "recovery.csv")))
    assert len(rows) == len(found)
    jpgs = [f for f in found if f.format == "jpeg"]
    assert len(jpgs) == 2 and all(f.decodes for f in jpgs)  # embedded thumbnails not carved separately


def test_carve_partial(tmp_path, corpus):
    data = corpus["camera_jpeg"].read_bytes()
    p = tmp_path / "d.img"
    p.write_bytes(b"\x00" * 512 + data[: len(data) // 2])
    src = RawSource(p)
    found = carve(src, tmp_path / "o")
    src.close()
    assert len(found) == 1 and not found[0].complete
    assert ".partial." in found[0].path.name


def test_cancel_stops(disk, tmp_path):
    img, _ = disk
    ev = threading.Event()
    ev.set()
    src = RawSource(img)
    assert carve(src, tmp_path / "c", cancel=ev) == []
    src.close()


def test_memory_bounded(tmp_path):
    p = tmp_path / "big.img"
    with open(p, "wb") as f:
        f.truncate(200 * 1024 * 1024)
    src = RawSource(p)
    tracemalloc.start()
    carve(src, tmp_path / "m")
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    src.close()
    assert peak < 64 * 1024 * 1024


def test_progress_called(disk, tmp_path):
    img, _ = disk
    calls = []
    src = RawSource(img)
    carve(src, tmp_path / "p", progress=lambda done, total, n: calls.append((done, total, n)))
    src.close()
    assert calls and calls[-1][0] == calls[-1][1]


def test_formats_filter(disk, tmp_path):
    img, _ = disk
    src = RawSource(img)
    found = carve(src, tmp_path / "f", formats=["png"])
    src.close()
    assert [f.format for f in found] == ["png"]
