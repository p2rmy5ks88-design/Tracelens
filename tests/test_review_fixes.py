"""Regression tests for findings from the final independent review."""
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

from tracelens.core.models import Status
from tracelens.core.evidence import intake, hash_file
from tracelens.checks.base import CheckContext, run_checks
from tracelens.metadata.meta import Metadata
from tests.checks.helpers import run
from tests.carve.helpers import img_bytes


def fake_ctx(tmp_path, meta: dict, name="x.jpg", data=b"\xff\xd8\xff\xe0" + b"\x00" * 64):
    p = tmp_path / name
    p.write_bytes(data)
    return CheckContext(intake(p), Metadata(meta), None, tmp_path)


# ---- C1: C2PA must not claim manipulation for files without a manifest
@pytest.mark.parametrize("kind", ["empty", "bmp", "random", "truncated", "stub"])
def test_c2pa_no_manifest_is_no_data(kind, exiftool, corpus, tmp_path):
    p = tmp_path / f"{kind}.jpg"
    if kind == "empty":
        p.write_bytes(b"")
    elif kind == "bmp":
        p = tmp_path / "x.bmp"
        p.write_bytes(img_bytes("BMP"))
    elif kind == "random":
        p.write_bytes(os.urandom(5000))
    elif kind == "truncated":
        shutil.copy(corpus["truncated_jpeg"], p)
    else:
        p.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01")
    (f,) = run("c2pa", p, exiftool, tmp_path)
    assert f.status == Status.NO_DATA, f.summary


# ---- C2: a truncated file must not hide the intact file that follows it
def test_carve_truncated_then_intact(tmp_path, corpus):
    from tracelens.carve.scanner import carve
    from tracelens.carve.sources import RawSource
    a = corpus["camera_jpeg"].read_bytes()
    b = corpus["edited_jpeg"].read_bytes()
    part = a[: int(len(a) * 0.4)]
    blob = bytearray(os.urandom(4096)) + part
    blob += os.urandom((-len(blob)) % 512)
    b_off = len(blob)
    blob += b + os.urandom(2048)
    p = tmp_path / "d.img"
    p.write_bytes(bytes(blob))
    s = RawSource(p)
    found = carve(s, tmp_path / "o")
    s.close()
    import hashlib
    diag = [(f.offset, f.length, f.complete, f.sha256[:12]) for f in found]
    assert hashlib.sha256(b).hexdigest() in {f.sha256 for f in found}, (b_off, len(b), hashlib.sha256(b).hexdigest()[:12], diag)
    assert any(f.offset == b_off and f.complete for f in found), diag


# ---- C3: output folder on the source disk must be refused
def test_output_on_source_disk_refused(tmp_path, monkeypatch):
    from tracelens.carve import scanner, sources
    img = tmp_path / "d.img"
    img.write_bytes(b"\x00" * 4096)
    src = sources.RawSource(img)
    src.device = "/dev/sdz"
    monkeypatch.setattr(scanner, "source_disk", lambda s: "/dev/sdz")
    monkeypatch.setattr(scanner, "disk_for_path", lambda p: "/dev/sdz")
    with pytest.raises(ValueError, match="different drive"):
        scanner.carve(src, tmp_path / "out")
    src.close()


def test_disk_for_path_linux():
    from tracelens.carve.sources import disk_for_path
    if not Path("/sys/dev/block").exists():
        pytest.skip("no sysfs")
    d = disk_for_path(Path("/"))
    assert d is None or d.startswith("/dev/")


# Peak resident memory of the current process in MB, per platform (ru_maxrss is KB on Linux, bytes on macOS)
PEAK_MB_SNIPPET = """
import sys
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    c = PMC(); c.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    print(c.PeakWorkingSetSize // (1024 * 1024))
elif sys.platform.startswith("linux"):
    # VmHWM is this process's own peak; ru_maxrss would include the forking parent's peak (kept across exec)
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            print(int(line.split()[1]) // 1024)
else:
    import resource
    print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 * 1024))
"""


# ---- I1: large images stay within memory and are never "unreadable" because of Pillow's bomb limit
def test_large_image_memory(tmp_path):
    p = tmp_path / "big.jpg"
    code = ("from PIL import Image; import numpy as np; rng=np.random.default_rng(0);"
            "a=(rng.integers(0,255,(750,1000,3),dtype=np.uint8));"
            "Image.fromarray(a).resize((8000,6000)).save(r'%s', quality=90)" % p)
    subprocess.run([sys.executable, "-c", code], check=True)
    code = ("import sys; from pathlib import Path; from tracelens.metadata.exiftool import ExifTool;"
            "from tracelens.examine import examine\n"
            "with ExifTool() as et: r=examine(Path(r'%s'), et, Path(r'%s'))\n" % (p, tmp_path)) + PEAK_MB_SNIPPET
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert int(out.strip().splitlines()[-1]) < 512, out


def test_bomb_limit_not_unreadable(exiftool, corpus, tmp_path, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    for check in ("thumbnail", "ela", "double_jpeg"):
        fs = run(check, corpus["camera_jpeg"], exiftool, tmp_path)
        assert all("unreadable" not in f.title.lower() and "could not complete" not in f.title.lower()
                   for f in fs), (check, [f.title for f in fs])


# ---- I2: letter-boxed thumbnails of the same picture are consistent
@pytest.mark.parametrize("top,bottom", [(6, 6), (2, 11), (10, 3)])
def test_letterboxed_thumbnail_consistent(top, bottom, exiftool, tmp_path):
    from tests.conftest import make_scene
    scene = make_scene(1500, 1000)
    p = tmp_path / "canon.jpg"
    scene.save(p, quality=92)
    th = scene.copy()
    th.thumbnail((160, 107))
    canvas = Image.new("RGB", (160, 120), (0, 0, 0))
    canvas.paste(th.resize((160, 120 - top - bottom)), (0, top))
    tp = tmp_path / "t.jpg"
    canvas.save(tp, quality=85)
    exiftool.write_for_tests(p, ["-IFD0:Make=Canon", f"-ThumbnailImage<={tp}"])
    (f,) = run("thumbnail", p, exiftool, tmp_path)
    assert f.status == Status.CONSISTENT, (f.summary, f.evidence)


# ---- I3: declared phone trailers are notes, not suspicious
def test_motion_photo_trailer_is_note(exiftool, corpus, tmp_path):
    p = tmp_path / "pixel.jpg"
    shutil.copy(corpus["camera_jpeg"], p)
    exiftool.write_for_tests(p, ["-XMP-GCamera:MotionPhoto=1", "-XMP-GCamera:MotionPhotoVersion=1"])
    p.write_bytes(p.read_bytes() + b"\x00\x00\x00\x18ftypmp42" + os.urandom(3000))
    fs = run("structure", p, exiftool, tmp_path)
    assert all(f.status.severity < 2 for f in fs), [f.title for f in fs]
    assert any("motion photo" in f.title.lower() for f in fs)


def test_samsung_trailer_is_note(exiftool, corpus, tmp_path):
    p = tmp_path / "samsung.jpg"
    p.write_bytes(corpus["camera_jpeg"].read_bytes() + os.urandom(600) + b"SEFH" + b"\x00" * 20 + b"SEFT")
    fs = run("structure", p, exiftool, tmp_path)
    assert all(f.status.severity < 2 for f in fs), [f.title for f in fs]


# ---- I4: compression fingerprint wording and maker aliases
def test_quant_exact_lookup_and_alias():
    from tracelens.checks.quantization import assess, lookup, qtable_db
    db = qtable_db()
    k = next(k for k, v in db.items() if ":" in k)
    assert lookup(k.split(":")[0]) in (None, db.get(k.split(":")[0]))  # no prefix guessing
    st, title = assess("Pentax K-5, Quality Best", "RICOH IMAGING COMPANY, LTD.")
    assert st == Status.CONSISTENT
    st, title = assess("Pentax K10D, Quality Better", "Canon")
    assert st == Status.SUSPICIOUS and "not a camera" not in title and "software" not in title.lower()
    st, title = assess("Adobe Photoshop, Quality 10", "Canon")
    assert st == Status.SUSPICIOUS and "not a camera" in title


# ---- I5: undecodable maker notes count as present
def test_maker_unknown_counts(tmp_path):
    ctx = fake_ctx(tmp_path, {"IFD0:Make": "Xiaomi", "IFD0:Model": "23013PC75G", "MakerUnknown:Unknown0x0001": 1})
    fs = run_checks(ctx, ["device"])
    assert not any("Maker notes missing" in f.title for f in fs)


# ---- I6: QuickTime dates are UTC
def test_quicktime_dates_are_utc(tmp_path):
    ctx = fake_ctx(tmp_path, {"QuickTime:CreateDate": "2024:01:01 10:00:00",
                              "QuickTime:ModifyDate": "2024:01:01 10:00:00"}, name="v.mov",
                   data=b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64)
    fs = run_checks(ctx, ["timestamps"])
    assert "2024-01-01T10:00:00+00:00" in fs[0].summary


# ---- I7: one bad file does not abort a batch
def test_cli_batch_continues(monkeypatch, corpus, tmp_path):
    import tracelens.batch as ex  # the CLI batch runs through tracelens.batch since 0.2
    from tracelens import cli
    real = ex.examine

    def flaky(path, *a, **k):
        if Path(path).name == "edited.jpg":
            raise PermissionError("locked")
        return real(path, *a, **k)
    monkeypatch.setattr(ex, "examine", flaky)
    out = tmp_path / "b.csv"
    assert cli.main(["batch", str(corpus["camera_jpeg"].parent), "--csv", str(out)]) == 0
    text = out.read_text()
    assert "camera.jpg" in text and "edited.jpg" in text and "ERROR" in text


# ---- I8: ExifTool restarts after its process dies
def test_exiftool_restarts(corpus):
    from tracelens.metadata.exiftool import ExifTool
    et = ExifTool().start()
    et._proc.kill()
    et._proc.wait()
    assert et.read(corpus["camera_jpeg"])["IFD0:Make"] == "Apple"
    et.stop()


# ---- I9: shutting down cancels running tasks
def test_shutdown_cancels_tasks(qtbot, tmp_path):
    from tracelens.gui.services import Services
    from tracelens.gui.workers import Task
    s = Services(tmp_path)
    s.start()

    def job(progress, cancel):
        while not cancel.is_set():
            time.sleep(0.01)
        return "stopped"
    t = Task(job, with_progress=True)
    s.run(t)
    time.sleep(0.1)
    t0 = time.monotonic()
    s.shutdown()
    assert time.monotonic() - t0 < 3 and t.cancel.is_set()


# ---- I11: source hash and Olympus/Panasonic/Fuji RAW carving
def test_carve_hashes_source(tmp_path, corpus):
    from tracelens.carve.scanner import carve
    from tracelens.carve.sources import RawSource
    p = tmp_path / "d.img"
    p.write_bytes(b"\x00" * 4096 + corpus["camera_jpeg"].read_bytes() + b"\x00" * 9_000_000)
    s = RawSource(p)
    carve(s, tmp_path / "o", hash_source=True)
    s.close()
    assert hash_file(p).sha256 in (tmp_path / "o" / "source_hashes.txt").read_text()


@pytest.mark.parametrize("magic,ext", [(b"IIRO", "orf"), (b"IIU\x00", "rw2")])
def test_carve_tiff_variants(magic, ext):
    from tracelens.carve.formats import FORMATS
    from tests.carve.helpers import MemorySource
    t = bytearray(img_bytes("TIFF"))
    t[:4] = magic
    data = os.urandom(512) + bytes(t) + os.urandom(512)
    r = FORMATS["tiff"].find_end(MemorySource(data), 512, FORMATS["tiff"].max_size)
    assert r.length == len(t) and r.ext == ext


def test_carve_raf():
    from tracelens.carve.formats import FORMATS
    from tests.carve.helpers import MemorySource
    hdr = bytearray(b"FUJIFILMCCD-RAW 0201FF383501" + b"\x00" * 228)
    jpg = img_bytes("JPEG")
    cfa = os.urandom(5000)
    j_off, c_off = 256, 256 + len(jpg)
    struct.pack_into(">II", hdr, 84, j_off, len(jpg))
    struct.pack_into(">II", hdr, 92, c_off, 100)
    struct.pack_into(">II", hdr, 100, c_off + 100, len(cfa) - 100)
    raf = bytes(hdr[:256]) + jpg + cfa
    data = raf + os.urandom(700)
    r = FORMATS["raf"].find_end(MemorySource(data), 0, FORMATS["raf"].max_size)
    assert r.length == len(raf) and r.complete


def test_recover_page_refuses_same_drive(qtbot, tmp_path, monkeypatch):
    from tracelens.gui.main_window import MainWindow
    from tracelens.gui.pages import recover
    w = MainWindow(workdir=tmp_path / "s")
    qtbot.addWidget(w)
    page = w.recover_page
    img = tmp_path / "x.img"
    img.write_bytes(b"\x00" * 1024)
    page.set_source(str(img))
    page.set_output(tmp_path / "out")
    monkeypatch.setattr(recover, "output_conflict", lambda src, out: "Choose an output folder on a different drive.")
    assert page.validate() == "Choose an output folder on a different drive."
    w.shutdown()
