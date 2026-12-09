import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest


@pytest.fixture
def window(qtbot, tmp_path):
    from tracelens.gui.main_window import MainWindow
    w = MainWindow(workdir=tmp_path / "scratch")
    qtbot.addWidget(w)
    yield w
    w.shutdown()


def test_all_pages_present(window):
    assert list(window.pages) == ["Examine", "Compare", "Recover", "iPhone", "Cases", "Reports", "Settings"]


def test_recover_runs_on_raw_image(qtbot, window, corpus, tmp_path):
    img = tmp_path / "d.img"
    jpg = corpus["camera_jpeg"].read_bytes()
    pad = b"\x00" * ((-len(jpg)) % 512 + 1024)  # files start on sector boundaries, as on a real disk
    img.write_bytes(b"\x00" * 4096 + jpg + pad + corpus["png_file"].read_bytes() + b"\x00" * 512)
    page = window.recover_page
    page.set_source(str(img))
    page.set_output(tmp_path / "rec")
    with qtbot.waitSignal(page.finished, timeout=60000):
        page.start()
    assert len(page.found) == 2
    assert page.result_label.text().startswith("2 files recovered")


def test_output_folder_validation(window, tmp_path):
    page = window.recover_page
    page.set_source("")
    assert page.validate() == "Choose a disk image, evidence file or drive to scan."
    img = tmp_path / "x.img"
    img.write_bytes(b"\x00" * 1024)
    page.set_source(str(img))
    page.set_output(None)
    assert page.validate() == "Choose a folder for the recovered files."
    page.set_output(tmp_path / "out")
    page.set_formats([])
    assert page.validate() == "Choose at least one file type."


def test_case_create_and_list(qtbot, window, corpus, tmp_path):
    cp = window.cases_page
    cp.create_case(tmp_path / "case9", "2026-9", "Examiner Nine")
    assert window.services.case is not None
    with qtbot.waitSignal(window.examine_page.result_ready, timeout=30000):
        window.examine_page.examine_path(corpus["camera_jpeg"])
    cp.refresh()
    assert cp.table.rowCount() == 1
    assert "camera.jpg" in cp.table.item(0, 0).text()


def test_compare_dialog_rows(qtbot, window, corpus):
    from tracelens.gui.dialogs.compare import CompareDialog
    d = CompareDialog(window, window.services, corpus["camera_jpeg"], corpus["edited_jpeg"])
    qtbot.addWidget(d)
    tags = [d.table.item(i, 0).text() for i in range(d.table.rowCount())]
    assert "IFD0:Software" in tags


def test_settings_theme_and_map(window):
    sp = window.settings_page
    sp.online_map.setChecked(True)
    assert window.services.setting("online_map", False) is True
    sp.online_map.setChecked(False)
    assert window.services.setting("online_map", True) is False


def test_batch_folder_into_cases(qtbot, window, corpus):
    cp = window.cases_page
    with qtbot.waitSignal(cp.batch_done, timeout=120000):
        cp.examine_folder(corpus["camera_jpeg"].parent)
    names = {cp.table.item(i, 0).text() for i in range(cp.table.rowCount())}
    assert {"camera.jpg", "edited.jpg", "image.png"} <= names
