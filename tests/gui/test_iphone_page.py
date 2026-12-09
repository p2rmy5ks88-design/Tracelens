import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib
import pytest
from tests.extraction.iphone_fixture import build_extraction


@pytest.fixture
def window(qtbot, tmp_path):
    from tracelens.gui.main_window import MainWindow
    w = MainWindow(workdir=tmp_path / "s")
    qtbot.addWidget(w)
    yield w
    w.shutdown()


def _open(qtbot, window, path):
    page = window.iphone_page
    with qtbot.waitSignal(page.opened, timeout=60000):
        page.open_source(path)
    return page


def test_iphone_page_in_sidebar(window):
    assert "iPhone" in window.pages and list(window.pages).index("iPhone") == list(window.pages).index("Recover") + 1


def test_open_lists_libraries_and_counts(qtbot, window, corpus, tmp_path):
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    page = _open(qtbot, window, z)
    kinds = [page.library_combo.itemData(i).kind for i in range(page.library_combo.count())]
    assert kinds == ["main", "syndication"]
    assert page.model.total == 3 and page.model.rowCount() == 3
    assert "iOS 17.5.1" in page.status.text()
    assert page.link_report.counts == {"present": 1, "missing": 2, "orphan": 1}


def test_examine_selected_sets_origin(qtbot, window, corpus, tmp_path):
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    page = _open(qtbot, window, z)
    with qtbot.waitSignal(window.examine_page.result_ready, timeout=60000):
        page.examine_rows([0])
    r = window.examine_page.result
    assert r.item.origin["member"].endswith("DCIM/100APPLE/IMG_0001.JPG")
    assert r.finding("photos_db")


def test_bulk_examine_no_temp_left_and_container_unchanged(qtbot, window, corpus, tmp_path):
    from tracelens.examine import reverify
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    before = hashlib.sha256(z.read_bytes()).hexdigest()
    page = _open(qtbot, window, z)
    with qtbot.waitSignal(page.bulk_done, timeout=120000) as blocker:
        page.examine_all_present()
    results = blocker.args[0]
    assert len(results) == 1 and reverify(results[0])
    assert not any(page.temp_dir.iterdir()) if page.temp_dir.exists() else True
    assert hashlib.sha256(z.read_bytes()).hexdigest() == before


def test_asset_model_pages_lazily(qtbot, tmp_path):
    import resource
    from tracelens.gui.models.asset_model import AssetModel
    from tracelens.extraction.container import open_container
    from tracelens.extraction.locate import find_libraries
    from tracelens.extraction.photos_db import open_library
    from tests.extraction.photos_fixture import make_photos_db
    root = tmp_path / "ext"
    db = root / "private/var/mobile/Media/PhotoData/Photos.sqlite"
    db.parent.mkdir(parents=True)
    make_photos_db(db, [{"pk": i + 1, "file": f"IMG_{i:05d}.HEIC"} for i in range(50000)])
    c = open_container(root, None)
    lib = open_library(c, find_libraries(c)[0], tmp_path / "case", ios="17.0")
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    m = AssetModel()
    m.set_library(lib, {})
    assert m.total == 50000 and m.rowCount() == 500
    while m.canFetchMore():
        m.fetchMore()
    assert m.rowCount() == 50000
    assert (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024 < 150


def test_gui_report_includes_iphone_section(qtbot, window, corpus, tmp_path):
    from docx import Document
    from tracelens.gui.report_export import write_report
    from tracelens.report.model import ReportOptions
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    page = _open(qtbot, window, z)
    with qtbot.waitSignal(page.bulk_done, timeout=120000) as b:
        page.examine_all_present()
    out = write_report(b.args[0], tmp_path / "r.docx", ReportOptions(), None,
                       iphone=window.services.extraction_summaries[str(z)])
    text = "\n".join(p.text for p in Document(str(out)).paragraphs)
    assert "iPhone extraction" in text


def test_find_source_among_library(qtbot, window, corpus, tmp_path):
    from PIL import Image
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    page = _open(qtbot, window, z)
    suspect = tmp_path / "posted.jpg"
    Image.open(corpus["camera_jpeg"]).crop((100, 100, 1000, 800)).save(suspect, quality=70)
    with qtbot.waitSignal(window.compare_page.sources_ready, timeout=120000) as b:
        page.find_source_in_library(suspect)
    best = b.args[0][0]
    assert best.alignment is not None and best.path.name == "IMG_0001.JPG"
    assert window.compare_page.source_list.count() >= 1


def test_compare_asset_with_file(qtbot, window, corpus, tmp_path):
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    page = _open(qtbot, window, z)
    with qtbot.waitSignal(window.compare_page.ready, timeout=120000):
        page.compare_row_with(0, corpus["edited_jpeg"])
    assert window.compare_page.comparison.tier in ("same_picture", "derived")
