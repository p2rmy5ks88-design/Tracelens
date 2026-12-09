# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI entry point."""
import sys

from PySide6.QtWidgets import QApplication

from . import theme
from ..imaging_formats import register as register_formats


def main() -> int:
    register_formats()
    app = QApplication(sys.argv)
    app.setApplicationName("TraceLens")
    app.setOrganizationName("TraceLens")
    from .main_window import MainWindow
    w = MainWindow()
    theme.apply(app, w.services.setting("theme", "system") or "system")
    w.resize(1320, 860)
    w.show()
    for arg in sys.argv[1:]:
        from pathlib import Path
        if Path(arg).is_file():
            w.examine_page.examine_path(Path(arg))
            break
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
