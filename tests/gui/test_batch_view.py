import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest


@pytest.fixture
def window(qtbot, tmp_path):
    from tracelens.gui.main_window import MainWindow
    w = MainWindow(workdir=tmp_path / "s")
    qtbot.addWidget(w)
    yield w
    w.shutdown()


def _run(qtbot, window, paths):
    page = window.examine_page
    with qtbot.waitSignal(page.batch_view.finished, timeout=120000):
        page.examine_paths(paths)
    return page


def test_drop_folder_opens_batch(qtbot, window, corpus):
    page = _run(qtbot, window, [corpus["camera_jpeg"].parent])
    assert page.stack.currentWidget() is page.batch_page
    assert page.batch_view.model.rowCount() >= 10


def test_filter_attention_only(qtbot, window, corpus):
    page = _run(qtbot, window, [corpus["camera_jpeg"].parent])
    v = page.batch_view
    total = v.proxy.rowCount()
    v.attention_only.setChecked(True)
    assert 0 < v.proxy.rowCount() < total


def test_double_click_opens_detail_and_back(qtbot, window, corpus):
    page = _run(qtbot, window, [corpus["camera_jpeg"], corpus["edited_jpeg"]])
    v = page.batch_view
    with qtbot.waitSignal(page.result_ready, timeout=30000):
        v.open_row(1)
    assert page.stack.currentIndex() == 2 and not page.back_btn.isHidden()
    page.back_btn.click()
    assert page.stack.currentWidget() is page.batch_page and v.model.rowCount() == 2


def test_rows_saved_to_case_during_batch(qtbot, window, corpus, tmp_path):
    window.cases_page.create_case(tmp_path / "case", "7", "x")
    _run(qtbot, window, [corpus["camera_jpeg"], corpus["png_file"]])
    assert len(window.services.case.results()) == 2


def test_single_file_still_detail(qtbot, window, corpus):
    page = window.examine_page
    with qtbot.waitSignal(page.result_ready, timeout=30000):
        page.examine_paths([corpus["camera_jpeg"]])
    assert page.stack.currentIndex() == 2
