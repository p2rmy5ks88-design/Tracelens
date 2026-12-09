# SPDX-License-Identifier: GPL-3.0-or-later
"""Render GUI screenshots offscreen: python scripts/screenshots.py IMAGE OUTDIR [tab ...]"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

from tracelens.gui import theme  # noqa: E402
from tracelens.gui.main_window import MainWindow  # noqa: E402


def main():
    img, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    for mode in ("light", "dark"):
        theme.apply(app, mode)
        w = MainWindow()
        w.resize(1320, 860)
        w.show()
        app.processEvents()
        w.examine_page.result = None
        w.grab().save(str(out / f"empty_{mode}.png"))
        done = []
        w.examine_page.result_ready.connect(lambda r: done.append(r))
        w.examine_page.examine_path(img)
        while not done:
            app.processEvents()
        app.processEvents()
        for i in range(w.examine_page.tabs.count()):
            w.examine_page.tabs.setCurrentIndex(i)
            app.processEvents()
            name = w.examine_page.tabs.tabText(i).lower().replace(" ", "_")
            w.grab().save(str(out / f"examine_{name}_{mode}.png"))
        done2 = []
        w.examine_page.batch_view.finished.connect(lambda n: done2.append(n))
        w.examine_page.examine_paths([img.parent])
        while not done2:
            app.processEvents()
        app.processEvents()
        w.grab().save(str(out / f"batch_{mode}.png"))
        for name in ("Recover", "Cases", "Reports", "Settings"):
            if name in w.pages:
                w.show_page(name)
                app.processEvents()
                w.grab().save(str(out / f"{name.lower()}_{mode}.png"))
        w.shutdown()
        w.close()


if __name__ == "__main__":
    main()
