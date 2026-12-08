import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from tracelens.core.models import Status


@pytest.fixture
def window(qtbot, tmp_path):
    from tracelens.gui.main_window import MainWindow
    w = MainWindow(workdir=tmp_path)
    qtbot.addWidget(w)
    w.resize(1280, 820)
    yield w
    w.shutdown()


def _examine(qtbot, page, path):
    with qtbot.waitSignal(page.result_ready, timeout=30000):
        page.examine_path(Path(path))
    return page.result


def test_drop_file_shows_summary(qtbot, window, corpus):
    page = window.examine_page
    _examine(qtbot, page, corpus["camera_jpeg"])
    assert "iPhone 15 Pro" in page.summary.device_label.text()
    assert page.summary.sha_label.text().startswith("SHA-256")


def test_findings_sorted_by_severity(qtbot, window, corpus):
    page = window.examine_page
    _examine(qtbot, page, corpus["edited_jpeg"])
    sev = [row.finding.status.severity for row in page.overview_rows()]
    assert sev == sorted(sev, reverse=True)
    assert page.summary.attention_label.text().startswith("⚠")


def test_metadata_filter(qtbot, window, corpus):
    page = window.examine_page
    _examine(qtbot, page, corpus["camera_jpeg"])
    t = page.metadata_table
    t.set_filter("Make")
    n = t.visible_rows()
    assert n >= 1
    assert all("make" in " ".join(t.row_values(i)).lower() for i in range(n))


def test_export_pdf_menu(qtbot, window, corpus, tmp_path):
    page = window.examine_page
    _examine(qtbot, page, corpus["camera_jpeg"])
    out = tmp_path / "r.pdf"
    page.export_report(out, examiner="X", case_number="1")
    assert out.exists() and out.read_bytes()[:4] == b"%PDF"


def test_unreadable_file_does_not_crash(qtbot, window, corpus):
    page = window.examine_page
    r = _examine(qtbot, page, corpus["empty_file"])
    assert r.item.size == 0


def test_hex_view_shows_markers(qtbot, window, corpus):
    page = window.examine_page
    _examine(qtbot, page, corpus["camera_jpeg"])
    assert page.hex_view.toPlainText().startswith("00000000  FF D8 FF")
