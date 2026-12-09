import subprocess
import sys
import pytest
from docx import Document
from pypdf import PdfReader
from tracelens.compare.relate import compare_images
from tracelens.examine import examine
from tracelens.report.model import ReportOptions, build_report_model
from tracelens.report.pdf import write_pdf
from tracelens.report.docx import write_docx


def _pdf(p):
    return "\n".join(pg.extract_text() for pg in PdfReader(str(p)).pages)


def _docx(p):
    d = Document(str(p))
    parts = [x.text for x in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts += [c.text for c in row.cells]
    return "\n".join(parts)


@pytest.fixture(scope="module")
def model(exiftool, corpus, tmp_path_factory):
    wd = tmp_path_factory.mktemp("v02")
    rs = [examine(corpus[k], exiftool, wd) for k in ("camera_jpeg", "edited_jpeg", "png_file")]
    m = build_report_model(rs, ReportOptions(case_number="C-1"), None)
    m.comparisons = [compare_images(corpus["camera_jpeg"], corpus["edited_jpeg"], exiftool, wd)]
    return m


@pytest.mark.parametrize("writer,reader", [(write_pdf, _pdf), (write_docx, _docx)])
def test_comparison_and_batch_sections(model, writer, reader, tmp_path):
    out = writer(model, tmp_path / ("r.pdf" if writer is write_pdf else "r.docx"))
    t = reader(out).replace("\n", " ")
    assert "Comparison" in t and "appears to be" in t and "changed" in t
    assert "Batch summary" in t
    for name in ("camera.jpg", "edited.jpg", "image.png"):
        assert name in t
    assert "Perceptual hash" in t and "Alignment" in t
    low = t.lower()
    assert "fake" not in low and "authentic" not in low


def test_cli_compare_report(corpus, tmp_path):
    out = tmp_path / "c.pdf"
    r = subprocess.run([sys.executable, "-m", "tracelens.cli", "compare", str(corpus["camera_jpeg"]),
                        str(corpus["edited_jpeg"]), "--report", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert out.read_bytes()[:4] == b"%PDF" and "appears to be" in r.stdout


def test_cli_find_source(corpus, tmp_path):
    from PIL import Image
    s = tmp_path / "s.jpg"
    Image.open(corpus["camera_jpeg"]).crop((50, 50, 1000, 800)).save(s, quality=70)
    pool = tmp_path / "pool"
    pool.mkdir()
    from tests.compare.helpers import scene
    for i in range(5):
        scene(90 + i).save(pool / f"o{i}.jpg", quality=80)
    import shutil
    shutil.copy(corpus["camera_jpeg"], pool / "camera.jpg")
    r = subprocess.run([sys.executable, "-m", "tracelens.cli", "find-source", str(s), str(pool)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[1].split()[1] == "camera.jpg"


@pytest.mark.parametrize("ext", ["docx", "pdf"])
def test_iphone_report(corpus, tmp_path, ext):
    from tests.extraction.iphone_fixture import build_extraction
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes(), created=795013391.0 - 3 * 3600, adjusted=True)
    out = tmp_path / f"ip.{ext}"
    r = subprocess.run([sys.executable, "-m", "tracelens.cli", "iphone", str(z), "--examine-all", "--report", str(out),
                        "--case", str(tmp_path / "case")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    t = (_docx(out) if ext == "docx" else _pdf(out)).replace("\n", " ")
    for s in ("iPhone extraction", "17.5.1", "Photo library", "Syndication", "Not in this extraction",
              "Possible explanation", "Origin", "device_path", "Capture date differs from the Photos database"):
        assert s in t, s
    assert "iLEAPP" in t and "unrecognised value" in t
    low = t.lower()
    assert "fake" not in low and "authentic" not in low
