import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PIL import Image


@pytest.fixture
def window(qtbot, tmp_path):
    from tracelens.gui.main_window import MainWindow
    w = MainWindow(workdir=tmp_path / "s")
    qtbot.addWidget(w)
    yield w
    w.shutdown()


def test_compare_page_present(window):
    assert list(window.pages)[:3] == ["Examine", "Compare", "Recover"]


def test_compare_camera_vs_edited(qtbot, window, corpus):
    page = window.compare_page
    with qtbot.waitSignal(page.ready, timeout=120000):
        page.compare(corpus["camera_jpeg"], corpus["edited_jpeg"])
    assert [page.tabs.tabText(i) for i in range(page.tabs.count())] == ["Visual", "Differences", "Metadata", "Summary"]
    assert page.comparison.tier in ("same_picture", "derived")
    assert "appears to be" in page.summary_text()
    tags = [page.meta_table.item(i, 0).text() for i in range(page.meta_table.rowCount())]
    assert "IFD0:Software" in tags


def test_overlay_slider(qtbot, window, corpus):
    page = window.compare_page
    with qtbot.waitSignal(page.ready, timeout=120000):
        page.compare(corpus["camera_jpeg"], corpus["edited_jpeg"])
    page.viewer.set_mode("overlay")
    page.viewer.opacity.setValue(30)
    assert page.viewer.canvas.alpha == pytest.approx(0.3)


def test_find_source(qtbot, window, corpus, tmp_path):
    suspect = tmp_path / "crop.jpg"
    Image.open(corpus["camera_jpeg"]).crop((100, 100, 1000, 800)).save(suspect, quality=70)
    page = window.compare_page
    from tests.compare.helpers import scene
    others = []
    for i in (31, 32):
        o = tmp_path / f"other{i}.jpg"
        scene(i).save(o, quality=85)
        others.append(o)
    pool = [others[0], corpus["camera_jpeg"], others[1]]
    with qtbot.waitSignal(page.sources_ready, timeout=120000):
        page.find_source(suspect, pool)
    assert page.source_list.item(0).data(256) == str(corpus["camera_jpeg"])
