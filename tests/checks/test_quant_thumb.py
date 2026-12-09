import json
import subprocess
import sys
from pathlib import Path
from tracelens.core.models import Status, Strength
from .helpers import run

ROOT = Path(__file__).resolve().parents[2]


def test_build_qtables_nonempty(tmp_path):
    out = tmp_path / "q.json"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_qtables.py"),
                    str(ROOT / "vendor/exiftool/lib/Image/ExifTool/JPEGDigest.pm"), str(out)], check=True)
    db = json.loads(out.read_text())
    assert len(db) > 1000
    assert db["ff0aa07a220cd8973a4b86f3ecd4325b"].startswith("Independent JPEG Group")


def test_quant_not_applicable_png(exiftool, corpus, tmp_path):
    (f,) = run("quantization", corpus["png_file"], exiftool, tmp_path)
    assert f.status == Status.NO_DATA and f.title == "Not applicable to PNG"


def test_quant_library_tables_with_camera_make(exiftool, corpus, tmp_path):
    fs = run("quantization", corpus["camera_jpeg"], exiftool, tmp_path)
    assert fs[0].status in (Status.SUSPICIOUS, Status.NOTE)
    assert fs[0].status == Status.SUSPICIOUS and "Independent JPEG Group" in fs[0].title
    assert fs[0].evidence["quality"] == 92


def test_quant_no_camera_claim_is_note(exiftool, corpus, tmp_path):
    fs = run("quantization", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.NOTE and fs[0].title.startswith("Compression tables match")


def test_thumbnail_match(exiftool, corpus, tmp_path):
    fs = run("thumbnail", corpus["camera_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.CONSISTENT and fs[0].strength == Strength.STRONG
    assert fs[0].evidence["ssim"] >= 0.80 and fs[0].evidence["changed_area"] < 0.01
    assert Path(fs[0].evidence["figure"]).exists()


def test_thumbnail_mismatch(exiftool, corpus, tmp_path):
    fs = run("thumbnail", corpus["edited_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.MANIPULATION_INDICATED
    assert fs[0].evidence["changed_area"] >= 0.05


def test_thumbnail_none_stripped(exiftool, corpus, tmp_path):
    fs = run("thumbnail", corpus["stripped_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.NO_DATA
